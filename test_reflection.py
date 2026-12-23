import json
import pytest
from harness import reflection,study
from evaluation.trajectory import inspect
from evaluation.failure_analysis import diagnose


def state():
    return dict(action="frame",question="第二次截图",term="x",results={"search":{"hits":[[0,1,"a"],[1,2,"b"]]}},
                steps=0,tokens=0,retries=0,feedback="",reflect=True,online=False,video=True,
                text="",image="",path="",subtitle="",args={"index":0})


def test_reflection(monkeypatch):
    s=state()
    from dataclasses import replace
    monkeypatch.setitem(study.TOOLS,"frame",replace(study.TOOLS["frame"],fn=lambda s,index:dict(index=index)))
    update=study.execute(s)
    assert update["event"]["type"]=="reflection" and update["args"]=={"index":1}
    s.update(update)
    assert study.execute(s)["results"]["frame"]["index"]==1
    s["steps"]=study.guardrails.MAX_STEPS
    assert study.execute(s)["event"]["error"]=="BudgetExceeded"


def test_impossible():
    with pytest.raises(IndexError):
        reflection.review(dict(state(),question="第九次"),{"index":0})


def test_context():
    s=state()
    s["results"]={"read_text":{"text":"noise\n"*900+"x target"},"a":{},"b":{}}
    def get(strategy):
        return json.loads(reflection.payload(dict(s,strategy=strategy),study.compact)[0])["evidence"]
    assert "read_text" not in get("window")
    assert get("full")["read_text"]["text"].endswith("x target")
    assert get("summary")["read_text"]["sample"]==["x target"]


def test_mock_online(monkeypatch):
    s=dict(state(),online=True,strategy="summary")
    def mock(payload,tools):
        assert "search" in json.loads(payload)["evidence"]
        return {"choices":[{"message":{"tool_calls":[{"function":{"name":"frame","arguments":'{"index":1}'}}]}}]}
    monkeypatch.setattr(study.gateway,"study_request",mock)
    assert study.decide(s)["args"]=={"index":1}


def test_fake_correction():
    rows=[dict(type="decision",tool="search",allowed=["search"],args={"term":"bad"}),
          dict(type="reflection",tool="search",before={},after={"term":"x"}),
          dict(type="tool",tool="search",args={"term":"x"}),dict(type="final")]
    assert not inspect(dict(tools=["search"],keyword="x"),rows)["trajectory"]
    assert diagnose(dict(spec={},status="fail",events=rows,failures=["arguments"]))=="parameters"

