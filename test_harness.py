import json
import pytest
from fastapi.testclient import TestClient
import main
from harness import guardrails, registry, context, executor
from models import gateway
from memory.checkpoint import Store

VIDEO = main.BASE/"demo.mp4"


@pytest.fixture(autouse=True)
def isolated(monkeypatch,tmp_path):
    monkeypatch.setattr(main,"store",Store(tmp_path))
    monkeypatch.setattr(main,"DB",None)
    monkeypatch.setattr(main,"graph",main.build(None))
    monkeypatch.setenv("OMNI_OFFLINE","1")


def test_restart(tmp_path, monkeypatch):
    stream = main.run(VIDEO,"同时","a")
    task = next(stream)["task_id"]
    assert next(stream)["tool"]=="black"
    stream.close()
    monkeypatch.setattr(main,"store",Store(tmp_path))
    assert list(main.run(VIDEO,"同时","b",task))[-1]["type"]=="error"
    assert list(main.run(VIDEO,"静音","a",task))[-1]["type"]=="error"
    rows = list(main.run(VIDEO,"同时","a",task))
    assert [r["tool"] for r in rows if r["type"]=="tool"]==["silence","overlap"]
    assert rows[-1]["results"]["black"]==[[2,4]]


def test_history():
    list(main.run(VIDEO,"静音","a"))
    a = list(main.run(VIDEO,"刚才其中最长的一段","a"))
    assert set(a[-1]["results"])=={"silence","longest"}
    assert a[-1]["results"]["longest"]==a[-1]["results"]["silence"]
    assert "black" in list(main.run(VIDEO,"刚才其中最长的一段","b"))[-1]["results"]


def test_retry(monkeypatch):
    original = executor.invoke
    calls = []
    def flaky(s,cache):
        if not calls:
            calls.append(1)
            raise TimeoutError()
        return original(s,cache)
    monkeypatch.setattr(executor,"invoke",flaky)
    rows = list(main.run(VIDEO,"黑屏"))
    assert rows[1]["type"]=="retry" and rows[-1]["metrics"]["retries"]==1
    assert rows[-1]["type"]=="final"


def test_fake_model(monkeypatch):
    monkeypatch.setattr(gateway,"enabled",lambda:True)
    def fake(ctx,tools):
        name = "silence" if not json.loads(ctx)["evidence"] else tools[0]["function"]["name"]
        return {"usage":{"total_tokens":7},"choices":[{"message":{"tool_calls":[
            {"function":{"name":name,"arguments":"{}"}}]}}]}
    monkeypatch.setattr(gateway,"request",fake)
    rows = list(main.run(VIDEO,"同时"))
    assert rows[0]["tool"]=="silence"
    assert rows[-1]["tokens"]==21


def test_invalid_model(monkeypatch):
    monkeypatch.setattr(gateway,"enabled",lambda:True)
    monkeypatch.setattr(gateway,"request",lambda *_:{"choices":[]})
    rows = list(main.run(VIDEO,"黑屏"))
    assert rows[2]["mode"]=="fallback"
    assert rows[-1]["metrics"]["retries"]==2


def test_schema():
    state = {"results":{},"targets":["black"]}
    for name,args in [("bad",{}),("overlap",{}),("black",{"path":"x"})]:
        with pytest.raises(ValueError):
            guardrails.check(state,name,args)
    with pytest.raises(ValueError):
        registry.intervals([[4,1]])


def test_context():
    s = dict(question="黑屏",targets=["black"],results={"black":[[1,2]]*100},
             feedback="",history=["x"*1000])
    assert len(context.build(s,300).encode())<=300


def test_replay():
    rows=list(main.run(VIDEO,"黑屏"))
    c=TestClient(main.app)
    assert c.get("/traces/"+rows[0]["trace_id"]).json()==rows
    assert c.get("/traces/history_x").status_code==404


def test_budget(monkeypatch):
    monkeypatch.setattr(guardrails,"MAX_STEPS",1)
    assert list(main.run(VIDEO,"同时"))[-1]["error"]=="BudgetExceeded"
