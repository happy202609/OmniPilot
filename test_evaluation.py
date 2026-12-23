from copy import deepcopy
import httpx
import pytest

from evaluation.dataset import load
from evaluation.judge import judge
from evaluation.regression import compare
from evaluation.scorer import evidence
from evaluation.trajectory import inspect
from evaluation.report import summary
from evaluation.runner import evaluate


def test_suite():
    cases = load()
    assert len(cases) >= 30 and len({c["category"] for c in cases}) == 7


def test_wrong_tool_argument_and_order():
    case = {"tools":["read_text","search"],"keyword":"KV"}
    rows = [dict(type="decision",tool=t,allowed=[t],args=a) for t,a in
            [("read_text",{}),("search",{"term":"KV"})]]
    rows = [rows[0],dict(type="tool",tool="read_text"),rows[1],dict(type="tool",tool="search"),dict(type="final")]
    assert inspect(case,rows)["trajectory"]
    rows[2]["args"]["term"] = "wrong"
    assert not inspect(case,rows)["arguments"]
    rows[0],rows[2] = rows[2],rows[0]
    assert not inspect(case,rows)["order"]
    rows.insert(0,rows[0])
    assert not inspect(case,rows)["selection"]


def test_time_and_text_mismatch():
    assert not evidence({"tools":["black"]},{"results":{"black":[[2,4.2]]},"evidence":["black"]})
    assert not evidence(dict(input="text",keyword="KV",refs=["KV Cache"]),
                        dict(evidence=dict(term="KV",references=["K"],hits=[])))


def test_comparison():
    old = dict(suite="a",cases=[dict(id=k,status="pass") for k in "xy"])
    new = deepcopy(old)
    new["cases"][0]["status"]="fail"
    new["cases"][1]["status"]="skip"
    assert compare(old,new)==dict(regressed=["x"],lost_coverage=["y"],fixed=[])
    with pytest.raises(ValueError):
        compare(old,dict(new,suite="b"))


def test_skip_and_request_failure(monkeypatch,tmp_path):
    monkeypatch.setenv("WHISPER_MODEL",str(tmp_path))
    cases = load()
    skipped = evaluate(None,next(c for c in cases if c.get("input")=="speech"))
    failed = evaluate(None,next(c for c in cases if c["category"]=="text"))
    s = summary([skipped,failed])
    assert s["skipped"]==1 and s["task_success"]=="0/1"
    assert failed["failures"]==["request.AttributeError"]


def test_judge_contract(monkeypatch):
    for k in ["MODEL_NAME","MODEL_KEY","CHAT_URL"]:
        monkeypatch.setenv(k,"dummy")
    def reply(*args,**kwargs):
        return httpx.Response(200,request=httpx.Request("POST","https://example.invalid"),
            json={"choices":[{"message":{"content":content}}]})
    monkeypatch.setattr(httpx,"post",reply)
    content = '{"grounded":false,"reason":"missing"}'
    result = dict(answer="a",evidence={})
    assert judge("q",result)["grounded"] is False
    content = '{"grounded":"false","reason":"bad"}'
    with pytest.raises(ValueError):
        judge("q",result)
