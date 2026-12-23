import json
from pathlib import Path

import creation
import study_tools
from test_creation import client


def send(q, parent=None):
    data = dict(question=q,keep_project=True)
    files = {}
    if parent:
        data["parent"] = parent
    else:
        files = {k:(n, Path(n).read_bytes()) for k,n in
                 [("media","demo.mp4"),("captions","demo.srt")]}
    resp = client.post("/study", data=data, files=files)
    assert resp.status_code == 200,resp.text
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")][-1]


def test_project(monkeypatch,tmp_path):
    monkeypatch.setattr(study_tools,"OUTPUT",tmp_path)
    calls = []
    render = creation.render
    def watch(s,c,*args,**kw):
        calls.append(c["id"])
        return render(s,c,*args,**kw)
    monkeypatch.setattr(creation,"render",watch)
    first = send("剪三段视频，每段2秒")
    assert first.get("project"),first
    key = first["project"]["id"]
    calls.clear()
    assert client.get(f"/artifacts/{key}/source.mp4").status_code == 404
    assert send("恢复上一版",key)["error"]=="InvalidRevision"
    assert send("第二段删掉前五秒",key)["error"]=="InvalidRevision"
    second = send("第二段删掉前1秒，改成竖屏，加字幕",key)
    assert second["type"]=="final",second
    assert calls==["clip_02"]
    assert second["project"]["reused"]==["clip_01","clip_03"]
    assert "clip_02.srt" in second["files"]
    calls.clear()
    third = send("第二段标题改为「测试标题」",second["project"]["id"])
    assert "测试标题" in third["answer"]
    undo = send("恢复上一版",third["project"]["id"])
    assert "测试标题" not in undo["answer"]
    assert undo["project"]["version"]==4
    back = send("恢复上一版",second["project"]["id"])
    assert "clip_02.srt" not in back["files"]
    assert client.get(back["files"]["clip_02.mp4"]).content == client.get(first["files"]["clip_02.mp4"]).content
    assert not calls


def test_missing_project():
    assert client.post("/study",data=dict(question="恢复上一版",parent="../x")).status_code == 404
