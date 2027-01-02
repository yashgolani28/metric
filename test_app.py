from fastapi.testclient import TestClient
from app import app,token_f1
c=TestClient(app)
def test_f1():
 assert token_f1("red blue","red")==2/3
def test_evaluate():
 case={"id":"1","reference":"blue","expected_citations":["d1"],"latency_budget_ms":100}
 res={"case_id":"1","candidate":"a","answer":"Blue!","citations":["d1"],"latency_ms":50}
 r=c.post("/evaluate",json={"cases":[case],"responses":[res]}).json()
 assert r["candidates"]["a"]["scores"]=={"exact_match":1,"token_f1":1,"citation_recall":1,"within_budget":1}
 assert c.post("/evaluate",json={"cases":[case],"responses":[res,res]}).status_code==422

def test_paired_comparison():
 cases=[{"id":str(i),"reference":"blue","latency_budget_ms":100} for i in range(3)]
 def response(case,candidate,answer,latency=50):
  return {"case_id":case,"candidate":candidate,"answer":answer,"latency_ms":latency}
 data={"cases":cases,"responses":[response("0","base","blue"),response("0","new","red",150),response("1","new","blue")],"baseline":"base","challenger":"new"}
 r=c.post("/compare",json=data).json()
 assert r["shared_cases"]==["0"] and r["challenger_only"]==["1"]
 assert r["unanswered_by_both"]==["2"]
 assert r["metrics"]["token_f1"]["mean_delta"]==-1
 assert r["metrics"]["within_budget"]["regressions"]==["0"]
 assert r["metrics"]["citation_recall"]["mean_delta"] is None
 data["responses"]=[response("0","base","blue"),response("1","new","blue")]
 r=c.post("/compare",json=data).json()
 assert r["metrics"]["exact_match"]["mean_delta"] is None

def test_dashboard_serves_workbench():
 r=c.get("/")
 assert r.status_code==200 and "text/html" in r.headers["content-type"]
 assert "Run evaluation" in r.text and 'request("/compare",payload)' in r.text
 assert r.headers["cache-control"]=="no-store"

def test_release_gate_coverage_and_regression():
 cases=[{"id":"a","reference":"yes","latency_budget_ms":100},{"id":"b","reference":"yes","latency_budget_ms":100}]
 def response(case,candidate,answer="yes"):
  return {"case_id":case,"candidate":candidate,"answer":answer,"latency_ms":50}
 data={"cases":cases,"baseline":"base","challenger":"new","responses":[response("a","base"),response("b","base"),response("a","new")]}
 r=c.post("/gate",json=data).json()
 assert not r["passed"] and not r["checks"][0]["passed"]
 data["responses"].append(response("b","new","no"))
 r=c.post("/gate",json=data).json()
 assert not r["passed"] and not next(x for x in r["checks"] if x["name"]=="token_f1")["passed"]
 data["responses"][-1]=response("b","new")
 assert c.post("/gate",json=data).json()["passed"]
 data["max_citation_recall_drop"]=0
 assert not c.post("/gate",json=data).json()["passed"]

def test_gate_cli(tmp_path):
 import json,subprocess,sys
 from pathlib import Path
 fixture=tmp_path/"gate.json"
 data={"cases":[{"id":"a","reference":"yes","latency_budget_ms":100}],"baseline":"base","challenger":"new","responses":[{"case_id":"a","candidate":x,"answer":"yes","latency_ms":50} for x in ("base","new")]}
 script=Path(__file__).with_name("gate_cli.py")
 for answer,code in (("yes",0),("no",1)):
  data["responses"][1]["answer"]=answer
  fixture.write_text(json.dumps(data))
  r=subprocess.run([sys.executable,str(script),str(fixture)],capture_output=True,text=True)
  assert r.returncode==code and json.loads(r.stdout)["passed"]==(code==0)
 fixture.write_text("{}")
 r=subprocess.run([sys.executable,str(script),str(fixture)],capture_output=True,text=True)
 assert r.returncode==2 and not r.stdout

def test_latency_distribution_and_finite_validation():
 cases=[{"id":str(i),"reference":"yes","latency_budget_ms":100} for i in range(20)]
 responses=[{"case_id":str(i),"candidate":"a","answer":"yes","latency_ms":i+1} for i in range(20)]
 data={"cases":cases,"responses":responses}
 r=c.post("/evaluate",json=data).json()["candidates"]["a"]
 assert r["latency_ms"]=={"samples":20,"p50":10,"p95":19,"max":20}
 responses[0]["latency_ms"]="Infinity"
 assert c.post("/evaluate",json=data).status_code==422

def test_rubric_scoring_coverage_and_validation():
 data={"judge":"human-review","criteria":[{"id":"accuracy","weight":3},{"id":"clarity","weight":1}],"case_ids":["a","b"],"ratings":[{"case_id":"a","candidate":"model","scores":{"accuracy":1,"clarity":0}}]}
 r=c.post("/evaluate/rubric",json=data).json()
 assert r["method"]=="supplied_rubric_scores"
 model=r["candidates"]["model"]
 assert model["mean_score"]==.75 and model["coverage"]==.5
 assert model["criteria"]=={"accuracy":1,"clarity":0}
 row=data["ratings"][0]
 for invalid in ({"accuracy":1},{"accuracy":"NaN","clarity":0},{"accuracy":1.1,"clarity":0}):
  assert c.post("/evaluate/rubric",json={**data,"ratings":[{**row,"scores":invalid}]}).status_code==422
 assert c.post("/evaluate/rubric",json={**data,"ratings":[row,row]}).status_code==422

def test_cost_gate_requires_complete_paired_observations():
 data={"cases":[{"id":"x","reference":"yes","latency_budget_ms":100}],"responses":[{"case_id":"x","candidate":x,"answer":"yes","latency_ms":50,"cost_usd":cost} for x,cost in (("base",.01),("new",.03))],"baseline":"base","challenger":"new","max_mean_cost_increase_usd":.01}
 r=c.post("/gate",json=data).json()
 assert not r["passed"] and not r["checks"][-1]["passed"]
 data["max_mean_cost_increase_usd"]=.02
 assert c.post("/gate",json=data).json()["passed"]
 data["responses"][1].pop("cost_usd")
 assert not c.post("/gate",json=data).json()["passed"]

def test_paired_rubric_comparison_does_not_reward_missing_cases():
 data={"judge":"reviewer","criteria":[{"id":"accuracy","weight":1}],"case_ids":["a","b"],"baseline":"base","challenger":"new","ratings":[{"case_id":"a","candidate":"base","scores":{"accuracy":1}},{"case_id":"b","candidate":"base","scores":{"accuracy":0}},{"case_id":"a","candidate":"new","scores":{"accuracy":.5}}]}
 r=c.post("/compare/rubric",json=data).json()
 assert r["paired_coverage"]==.5 and r["mean_delta"]==-.5 and r["regressions"]==["a"]
 assert r["baseline_only"]==["b"]
 data["ratings"][-1]["case_id"]="b"
 assert c.post("/compare/rubric",json=data).json()["mean_delta"]==.5
 data["challenger"]="base"
 assert c.post("/compare/rubric",json=data).status_code==422

def test_judge_agreement_reports_overlap_and_disagreement():
    import app as module
    def rating(case,score): return {"case_id":case,"candidate":"model","scores":{"quality":score}}
    result=module.judge_agreement(module.JudgeAgreement(criteria=[{"id":"quality","weight":1}],case_ids=["a","b","c"],
        judge="human",ratings=[rating("a",1),rating("b",.5)],second_judge="model",second_ratings=[rating("a",.5),rating("c",1)]))
    assert result["paired_ratings"]==1 and result["first_only"]==result["second_only"]==1
    assert result["criteria"]["quality"]=={"mean_absolute_difference":.5,"exact_agreement":0}

