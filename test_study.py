import json
import os
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

import main
from models import gateway
import study_tools as st

client = TestClient(main.app)
video = ("demo.mp4",Path("demo.mp4").read_bytes())
srt = ("sample.srt",Path("demo.srt").read_bytes())


def run(files,question="截图剪辑",keyword="黑屏",online=False):
    req = client.post("/study",files=files,data=dict(question=question, keyword=keyword,online=online))
    assert req.status_code==200,req.text
    rows = [json.loads(x[6:]) for x in req.text.splitlines() if x.startswith("data: ")]
    assert rows[-1]["type"]=="final",rows[-1]
    return rows


def test_clip():
    rows = run({"media":video,"captions":srt})
    end = rows[-1]
    assert end["evidence"]["hits"][0][:2]==[2,4]
    assert client.get(end["files"]["frame.jpg"]).content.startswith(b"\xff\xd8")
    assert client.get(end["files"]["clip.mp4"]).content[4:8]==b"ftyp"
    assert "黑屏测试" in client.get(end["files"]["notes.md"]).content.decode()
    assert client.get("/traces/"+end["trace_id"]).json()==rows


def test_no_match():
    r = run({"media":video,"captions":srt},keyword="unknown")[-1]
    assert not r["evidence"]["hits"] and list(r["files"])==["notes.md"]


def test_text():
    r = run({"document":("doc.txt",b"Intro\nKV Cache")},keyword="KV Cache")[-1]
    assert r["evidence"]["references"]==["KV Cache"]


def test_reject():
    assert client.post("/study",files={"captions":("doc.srt",b"bad")},data={"question":"x"}).status_code==400
    assert client.get("/artifacts/"+32*"a"+"/.env").status_code==404


def test_cloud_simulated(monkeypatch):
    monkeypatch.setattr(gateway,"enabled",lambda:True)
    monkeypatch.setenv("MODEL_KEY","test")
    monkeypatch.delenv("VISION_URL",raising=False)
    monkeypatch.setenv("CHAT_URL","https://example.invalid")
    def fake(payload,tools):
        name = tools[0]["function"]["name"]
        args = {"search":{"term":"黑屏"},"frame":{"index":0},"finish":{"answer":"模拟回答"}}.get(name,{})
        return {"choices":[{"message":{"tool_calls":[{"function":{"name":name,"arguments":json.dumps(args)}}]}}]}
    monkeypatch.setattr(gateway,"study_request",fake)
    import types
    def response(*args,**kw):
        import httpx
        assert kw["json"]["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/jpeg")
        return httpx.Response(200,request=httpx.Request("POST","https://example.invalid"),
                    json={"choices":[{"message":{"content":"模拟视觉"}}],"usage":{"total_tokens":11}})
    monkeypatch.setattr(st,"httpx",types.SimpleNamespace(post=response))
    r = run({"media":video,"captions":srt},question="请截图",online=True)[-1]
    assert r["vision"]=="模拟视觉" and r["metrics"]["tokens"]==11


@pytest.mark.skipif(not os.getenv("TEST_ASR"),reason="requires local Whisper weights")
def test_whisper():
    r = run({"media":("speech.wav",Path("speech.wav").read_bytes())},keyword="machine learning")[-1]
    assert r["evidence"]["hits"]

