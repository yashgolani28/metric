import re
from collections import Counter
import math
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
app=FastAPI(title="Metric",version="0.1.0")
class Case(BaseModel):
    id:str
    reference:str
    expected_citations:list[str]=Field(default_factory=list)
    latency_budget_ms:float=Field(gt=0,allow_inf_nan=False)
class Response(BaseModel):
    case_id:str
    candidate:str
    answer:str
    citations:list[str]=Field(default_factory=list)
    latency_ms:float=Field(ge=0,allow_inf_nan=False)
    cost_usd:float | None=Field(default=None,ge=0,le=1_000_000,allow_inf_nan=False)
class Evaluation(BaseModel):
    cases:list[Case]=Field(min_length=1,max_length=1000)
    responses:list[Response]=Field(min_length=1,max_length=10000)
def tokens(s): return re.findall(r"\w+",s.casefold())
def token_f1(a,b):
    x,y=tokens(a),tokens(b)
    if not x or not y: return float(x==y)
    overlap=sum((Counter(x)&Counter(y)).values())
    return 2*overlap/(len(x)+len(y))
@app.post("/evaluate")
def evaluate(e:Evaluation):
    cases={c.id:c for c in e.cases}
    if len(cases)!=len(e.cases): raise HTTPException(422,"Duplicate case IDs")
    grouped={}
    latencies={}
    seen=set()
    for r in e.responses:
        if r.case_id not in cases: raise HTTPException(422,"Unknown case ID")
        key=(r.candidate,r.case_id)
        if key in seen: raise HTTPException(422,"Duplicate candidate/case")
        seen.add(key)
        c=cases[r.case_id];expected=set(c.expected_citations)
        row={"case_id":c.id,"exact_match":float(tokens(c.reference)==tokens(r.answer)),"token_f1":token_f1(c.reference,r.answer),"citation_recall":len(expected&set(r.citations))/len(expected) if expected else None,"within_budget":float(r.latency_ms<=c.latency_budget_ms)}
        grouped.setdefault(r.candidate,[]).append(row)
        latencies.setdefault(r.candidate,[]).append(r.latency_ms)
    result={}
    for name,rows in grouped.items():
        means={}
        for k in ("exact_match","token_f1","citation_recall","within_budget"):
            vals=[r[k] for r in rows if r[k] is not None]
            means[k]=sum(vals)/len(vals) if vals else None
        samples=sorted(latencies[name])
        p=lambda q:samples[max(0,math.ceil(q*len(samples))-1)]
        result[name]={"scores":means,"coverage":len(rows)/len(cases),"cases":rows,
                      "latency_ms":{"samples":len(samples),"p50":p(.5),"p95":p(.95),"max":samples[-1]}}
    return {"candidates":result}

class Comparison(Evaluation):
    baseline: str
    challenger: str

@app.post("/compare")
def compare(e: Comparison):
    if e.baseline == e.challenger:
        raise HTTPException(422,"Choose distinct candidates")
    results=evaluate(e)["candidates"]
    if e.baseline not in results or e.challenger not in results:
        raise HTTPException(422,"Both candidates must have responses")
    base={r["case_id"]:r for r in results[e.baseline]["cases"]}
    challenger={r["case_id"]:r for r in results[e.challenger]["cases"]}
    shared=sorted(base.keys() & challenger.keys())
    metrics={}
    for metric in ("exact_match","token_f1","citation_recall","within_budget"):
        pairs=[(i,base[i][metric],challenger[i][metric]) for i in shared
               if base[i][metric] is not None and challenger[i][metric] is not None]
        metrics[metric]={"paired_cases":len(pairs),
                         "mean_delta":sum(b-a for _,a,b in pairs)/len(pairs) if pairs else None,
                         "regressions":[i for i,a,b in pairs if b<a],
                         "improvements":[i for i,a,b in pairs if b>a]}
    return {"baseline":e.baseline,"challenger":e.challenger,
            "shared_cases":shared,"baseline_only":sorted(base.keys()-challenger.keys()),
            "challenger_only":sorted(challenger.keys()-base.keys()),
            "unanswered_by_both":sorted({c.id for c in e.cases}-base.keys()-challenger.keys()),
            "metrics":metrics}

@app.get("/", include_in_schema=False)
def dashboard():
    from pathlib import Path
    from fastapi.responses import HTMLResponse
    return HTMLResponse(
        (Path(__file__).parent / "dashboard.html").read_text(encoding="utf-8"),
        headers={"Cache-Control":"no-store"}
    )

class MetricGate(Comparison):
    min_paired_coverage: float=Field(default=1,ge=0,le=1)
    max_f1_drop: float=Field(default=0.05,ge=0,le=1)
    max_latency_budget_drop: float=Field(default=0,ge=0,le=1)
    max_citation_recall_drop: float | None=Field(default=None,ge=0,le=1)
    max_mean_cost_increase_usd: float | None=Field(default=None,ge=0,le=1_000_000,allow_inf_nan=False)

@app.post("/gate")
def release_gate(e:MetricGate):
    result=compare(e)
    coverage=len(result["shared_cases"])/len(e.cases)
    checks=[{"name":"paired_coverage","actual":coverage,"minimum":e.min_paired_coverage,
             "passed":coverage>=e.min_paired_coverage and bool(result["shared_cases"])}]
    policies={"token_f1":e.max_f1_drop,"within_budget":e.max_latency_budget_drop}
    if e.max_citation_recall_drop is not None:
        policies["citation_recall"]=e.max_citation_recall_drop
    for name,drop in policies.items():
        delta=result["metrics"][name]["mean_delta"]
        checks.append({"name":name,"actual":delta,"minimum":-drop,
                       "passed":delta is not None and delta>=-drop-1e-12})
    if e.max_mean_cost_increase_usd is not None:
        costs={(r.candidate,r.case_id):r.cost_usd for r in e.responses}
        paired=[(costs[(e.baseline,i)],costs[(e.challenger,i)]) for i in result["shared_cases"]]
        delta=sum(b-a for a,b in paired)/len(paired) if paired and all(a is not None and b is not None for a,b in paired) else None
        checks.append({"name":"mean_cost_increase_usd","actual":delta,"maximum":e.max_mean_cost_increase_usd,
                       "passed":delta is not None and delta<=e.max_mean_cost_increase_usd+1e-12})
    return {"passed":all(c["passed"] for c in checks),"checks":checks,"comparison":result}

class Criterion(BaseModel):
    id: str=Field(min_length=1,max_length=100)
    weight: float=Field(gt=0,le=100,allow_inf_nan=False)

class JudgeRating(BaseModel):
    case_id: str=Field(min_length=1,max_length=100)
    candidate: str=Field(min_length=1,max_length=100)
    scores: dict[str,float]=Field(min_length=1,max_length=50)

class RubricEvaluation(BaseModel):
    criteria: list[Criterion]=Field(min_length=1,max_length=50)
    case_ids: list[str]=Field(min_length=1,max_length=1000)
    judge: str=Field(min_length=1,max_length=100)
    ratings: list[JudgeRating]=Field(min_length=1,max_length=10000)

@app.post("/evaluate/rubric")
def evaluate_rubric(e:RubricEvaluation):
    """Aggregate externally supplied model or human judgments; no model calls."""
    weights={x.id:x.weight for x in e.criteria}
    case_ids=set(e.case_ids)
    if len(weights)!=len(e.criteria) or len(case_ids)!=len(e.case_ids):
        raise HTTPException(422,"Duplicate criterion or case ID")
    seen=set()
    groups={}
    for rating in e.ratings:
        key=(rating.candidate,rating.case_id)
        if key in seen or rating.case_id not in case_ids:
            raise HTTPException(422,"Duplicate rating or unknown case")
        if set(rating.scores)!=set(weights) or any(not math.isfinite(v) or not 0<=v<=1 for v in rating.scores.values()):
            raise HTTPException(422,"Every criterion requires a finite score from zero to one")
        seen.add(key)
        weighted=sum(rating.scores[k]*w for k,w in weights.items())/sum(weights.values())
        groups.setdefault(rating.candidate,[]).append({"case_id":rating.case_id,"weighted_score":weighted,"scores":rating.scores})
    return {"judge":e.judge,"method":"supplied_rubric_scores","candidates":{
        name:{"coverage":len(rows)/len(case_ids),"mean_score":sum(r["weighted_score"] for r in rows)/len(rows),
              "criteria":{k:sum(r["scores"][k] for r in rows)/len(rows) for k in weights},"cases":rows}
        for name,rows in groups.items()}}


class RubricComparison(RubricEvaluation):
    baseline: str=Field(min_length=1,max_length=100)
    challenger: str=Field(min_length=1,max_length=100)

@app.post("/compare/rubric")
def compare_rubric(e:RubricComparison):
    results=evaluate_rubric(e)
    candidates=results["candidates"]
    if e.baseline==e.challenger or e.baseline not in candidates or e.challenger not in candidates:
        raise HTTPException(422,"Choose two rated candidates")
    base={r["case_id"]:r for r in candidates[e.baseline]["cases"]}
    new={r["case_id"]:r for r in candidates[e.challenger]["cases"]}
    shared=sorted(base.keys()&new.keys())
    rows=[{"case_id":i,"weighted_delta":new[i]["weighted_score"]-base[i]["weighted_score"],
           "criterion_deltas":{k:new[i]["scores"][k]-base[i]["scores"][k] for k in base[i]["scores"]}} for i in shared]
    return {"judge":e.judge,"baseline":e.baseline,"challenger":e.challenger,
            "paired_coverage":len(shared)/len(e.case_ids),"baseline_only":sorted(base.keys()-new.keys()),
            "challenger_only":sorted(new.keys()-base.keys()),"cases":rows,
            "mean_delta":sum(r["weighted_delta"] for r in rows)/len(rows) if rows else None,
            "regressions":[r["case_id"] for r in rows if r["weighted_delta"]<0]}


class JudgeAgreement(RubricEvaluation):
    second_judge: str=Field(min_length=1,max_length=100)
    second_ratings: list[JudgeRating]=Field(min_length=1,max_length=10000)

@app.post("/evaluate/judge-agreement")
def judge_agreement(e:JudgeAgreement):
    """Compare independent supplied ratings on identical candidate/case pairs."""
    if e.judge==e.second_judge:
        raise HTTPException(422,"Choose distinct judges")
    first=evaluate_rubric(e)
    second=evaluate_rubric(RubricEvaluation(criteria=e.criteria,case_ids=e.case_ids,
        judge=e.second_judge,ratings=e.second_ratings))
    def index(result):
        return {(name,row["case_id"]):row for name,candidate in result["candidates"].items() for row in candidate["cases"]}
    a,b=index(first),index(second)
    shared=sorted(a.keys()&b.keys())
    def stats(values):
        return {"mean_absolute_difference":sum(abs(v) for v in values)/len(values) if values else None,
                "exact_agreement":sum(v==0 for v in values)/len(values) if values else None}
    return {"judges":[e.judge,e.second_judge],"paired_ratings":len(shared),
            "first_only":len(a.keys()-b.keys()),"second_only":len(b.keys()-a.keys()),
            "weighted":stats([b[k]["weighted_score"]-a[k]["weighted_score"] for k in shared]),
            "criteria":{c.id:stats([b[k]["scores"][c.id]-a[k]["scores"][c.id] for k in shared]) for c in e.criteria}}

