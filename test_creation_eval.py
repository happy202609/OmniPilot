import json
from collections import Counter
import pytest
import dashboard
from evaluation.creation import DATA, iou, run_case, summary
from test_creation import client


def dataset():
    return [json.loads(x) for x in DATA.read_text(encoding="utf8").splitlines()]


def test_creation_data():
    cases=dataset()
    assert len({c["id"] for c in cases})==50
    assert sorted(Counter(c["group"] for c in cases).values())==[5,5,6,6,8,10,10]
    assert iou(0,2,1,3)==pytest.approx(1/3)
    assert iou(0,1,1,2)==0


def test_pass_power():
    rows=[dict(id=k,group="多轮",passed=ok,turns=[dict(checks={},failed=[])])
          for k,ok in [("a",True),("b",False),("a",True),("b",True)]]
    assert summary(rows,2)["pass^2"]=="1/2"
    assert summary(rows,2)["任务通过"]=="3/4"
    assert summary(rows[:2],2)["pass^2"]=="0/2"


def test_wrong_gold_fails(tmp_path,monkeypatch):
    import study_tools
    monkeypatch.setattr(study_tools,"OUTPUT",tmp_path)
    c=dataset()[6]
    c["turns"][0]["g"]=[[0,2,"竖屏",1]]
    r=run_case(client,c,1)
    assert not r["passed"]
    assert {"clip_01.location","clip_01.visual","clip_01.dimensions","clip_01.subtitles"} <= set(r["turns"][0]["failed"])


def test_creation_page(tmp_path,monkeypatch):
    monkeypatch.setattr(dashboard,"REPORTS",tmp_path)
    assert client.get("/dashboard/creation").status_code==200
    assert client.get("/api/creation-report").status_code==404
    out=tmp_path/"creation"
    out.mkdir()
    (out/"creation.json").write_text("{}")
    assert client.get("/api/creation-report").json()=={}
