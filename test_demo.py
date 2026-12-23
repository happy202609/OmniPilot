import os
os.environ["OMNI_OFFLINE"] = "1"
import json, os
from fastapi.testclient import TestClient
import main

client = TestClient(main.app)
video = main.BASE/"demo.mp4"


def test_stream():
    r = client.post("/run",files={"video":("test.mp4",video.read_bytes())})
    assert r.headers["content-type"].startswith("text/event-stream")
    rows = [json.loads(x[6:]) for x in r.text.splitlines() if x.startswith("data: ")]
    assert [e["type"] for e in rows]==["decision","tool"]*3+["final"]
    assert len({e["trace_id"] for e in rows})==1
    assert rows[-1]["results"]["black"]==[[2,4]]
    if main.DB:
        assert rows[-1]["postgres"]=="saved"


def test_invalid():
    assert client.post("/run",files={"video":("x",b"invalid")}).status_code==400


def test_block(monkeypatch):
    from harness import guardrails
    monkeypatch.setattr(guardrails,"allowed",lambda s:[])
    assert list(main.run(video,"黑屏"))[0]["type"]=="error"


def test_cache():
    a = list(main.run(video,"静音"))
    b = list(main.run(video,"静音"))
    assert a[-1]["results"]==b[-1]["results"]
    assert b[1]["cache"]==("hit" if main.cache is not None else "disabled")

