import io
import json
from pathlib import Path

import av
import pytest
from fastapi.testclient import TestClient

import creation
import main
import study_tools
from models import gateway

client = TestClient(main.app)


def run(q, online=False):
    files = {key:(name,Path(name).read_bytes()) for key,name in
             [("media","demo.mp4"), ("captions","demo.srt")]}
    response = client.post("/study", files=files, data=dict(question=q, online=online))
    assert response.status_code == 200
    return [json.loads(x[6:]) for x in response.text.splitlines() if x.startswith("data: ")]


def test_creation_e2e():
    events = run("剪出三个精彩片段，每段2秒，加中文字幕，改为9:16竖屏")
    end = events[-1]
    assert end["type"] == "final", end
    assert [e["tool"] for e in events if e["type"]=="tool"] == list(creation.FLOW)
    files = end["files"]
    plan = client.get(files["edit.json"]).json()
    assert len(plan["clips"]) == 3
    for i, clip in enumerate(plan["clips"]):
        assert clip["start"] == i*2
        base = clip["id"]
        rows = study_tools.subtitle(client.get(files[base+".srt"]).content.decode())
        assert rows[0][:2] == [0,2]
        with av.open(io.BytesIO(client.get(files[base+".mp4"]).content)) as v:
            frames = list(v.decode(video=0))
            assert len(frames) == 50
            assert (frames[0].width,frames[0].height) == (360,640)
            assert v.streams.audio
    assert client.get("/traces/"+end["trace_id"]).json() == events


@pytest.mark.parametrize("q,error", [("剪出6个片段","InvalidClipRequest"),
    ("剪出两段，每段5秒","InsufficientFootage"), ("剪出两个「黑屏」片段","InsufficientFootage")])
def test_decline(q,error):
    events = run(q)
    assert events[-1]["error"] == error
    assert not any(e.get("tool")=="render_clips" for e in events)


def test_model_replan(monkeypatch):
    monkeypatch.setattr(gateway,"enabled",lambda:True)
    ids = iter([[0,0],[0,2]])
    def request(payload, tools):
        assert len(tools)==1
        f = dict(name="generate_edit_plan",arguments=json.dumps(dict(indices=next(ids),titles=["A","B"])))
        return dict(choices=[dict(message=dict(tool_calls=[dict(function=f)]))])
    monkeypatch.setattr(gateway,"study_request",request)
    events = run("剪两个横屏视频",True)
    assert any(e["type"]=="retry" for e in events)
    assert events[-1]["type"]=="final", events[-1]
    assert not any(k.endswith(".srt") for k in events[-1]["files"])


def test_retry_one(monkeypatch):
    original = creation.inspect
    calls = []
    def fail_once(root,clip,spec):
        calls.append(clip["id"])
        if len(calls)==1:
            raise creation.ArtifactMismatch
        return original(root,clip,spec)
    monkeypatch.setattr(creation,"inspect",fail_once)
    events = run("剪两段视频")
    assert events[-1]["type"]=="final"
    assert calls == ["clip_01","clip_01","clip_02"]


def test_one_long_cue():
    state = dict(question="把一个视频剪成三段，每段2秒", path="demo.mp4",
                 results={"transcribe":{"rows":[[0, 9, "hello"]]}})
    data = creation.find_highlights(state)
    assert [c["start"] for c in data["candidates"]] == [0, 2, 4]
    assert data["spec"]["count"] == 3


def test_chronological_and_contiguous():
    state = dict(question="剪三个片段，每段2秒", path="demo.mp4",
                 results={"transcribe":{"rows":[[0,3,"A"],[3,6,"B"]]}})
    assert [(c["start"],c["end"]) for c in creation.find_highlights(state)["candidates"]] == [(0,2),(2,4),(4,6)]
    state["question"]="剪出前两段"
    state["results"]["transcribe"]["rows"]=[[0,1,"A"],[1,2,"B"],[2,3,"larger text"]]
    assert [c["start"] for c in creation.find_highlights(state)["candidates"]]==[0,1]
