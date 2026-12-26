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
