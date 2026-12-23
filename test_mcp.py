"""Real stdio subprocess tests. No API key or live Redis required."""
import json
from pathlib import Path
import jsonschema
import pytest

import main
import study_tools
from harness.graph import build
from mcp_tools.client import TOOLS, VideoClient, VideoToolError
from test_creation import run, client


@pytest.fixture(autouse=True)
def isolated(monkeypatch,tmp_path):
    monkeypatch.setenv("OMNI_VIDEO_BACKEND","mcp")
    monkeypatch.setenv("OMNI_OFFLINE","1")
    monkeypatch.setattr(study_tools,"OUTPUT",tmp_path)


def calls(events):
    return [c for e in events for c in e.get("mcp",[])]


def test_discovery_and_errors(tmp_path):
    server=VideoClient(dict(task_id="0"*32,path="demo.mp4"),tmp_path)
    try:
        assert set(server.discover())==TOOLS
        with pytest.raises(VideoToolError):
            server.call("unknown")
        with pytest.raises(jsonschema.ValidationError):
            server.call("clip_video",start=0,end=2,path="other.mp4")
        with pytest.raises(VideoToolError):
            server.call("clip_video",start=3,end=2)
        assert server.call("inspect_video",kind="black")=={"intervals":[[2,4]]}
    finally:
        server.close()


def test_quality_mcp(monkeypatch):
    monkeypatch.setattr(main,"graph",build(None))
    events=list(main.run(Path("demo.mp4"),"黑屏和静音"))
    assert events[-1]["results"]["black"]==[[2,4]]
    assert [c["name"] for c in calls(events)]==["inspect_video"]*2
    assert [c["cold"] for c in calls(events)]==[True,False]


def test_single_clip():
    events=run("截图剪辑「黑屏」")
    assert {c["name"] for c in calls(events)}=={"extract_frames","clip_video"}
    assert all(c["ok"] for c in calls(events))
    assert client.get("/traces/"+events[-1]["trace_id"]).json()==events


@pytest.mark.parametrize("suffix,tool",[("，加字幕","add_subtitles"),("","render_clip")])
def test_render_parity(monkeypatch,suffix,tool):
    q="剪两段视频，竖屏"+suffix
    remote=run(q)
    assert [c["name"] for c in calls(remote)]==[tool,tool]
    assert [c["cold"] for c in calls(remote)]==[True,False]
    monkeypatch.setenv("OMNI_VIDEO_BACKEND","local")
    local=run(q)
    assert not calls(local)
    for name,url in local[-1]["files"].items():
        if name.endswith((".mp4",".srt")):
            a=client.get(url)
            b=client.get(remote[-1]["files"][name])
            assert a.status_code==b.status_code==200 and a.content==b.content
