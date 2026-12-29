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
