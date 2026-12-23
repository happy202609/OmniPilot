"""Immutable local editing snapshots. Only published snapshots can be resumed."""
import json
import re
import shutil
from copy import deepcopy
from pathlib import Path

import study_tools as tools


class InvalidRevision(ValueError):
    pass


def directory(key):
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise InvalidRevision
    return tools.OUTPUT / key


def load(key):
    root = directory(key)
    if not (root/"published").exists():
        raise InvalidRevision
    return json.loads((root/"edit.json").read_text(encoding="utf8"))


def publish(s):
    r = s["results"]
    if "validate_artifact" not in r or not s.get("keep_project"):
        return None
    root = tools.folder(s)
    plan = current(s)
    if not s.get("parent"):
        shutil.copyfile(s["path"],root/"source.mp4")
        (root/"rows.json").write_text(json.dumps(r["transcribe"]["rows"]), encoding="utf8")
    (root/"published").touch()
    return dict(id=s["task_id"], version=plan["version"], parent=plan.get("parent"),
                reused=r["render_clips"]["reused"], repaired=r["validate_artifact"]["repaired"])


def resume(key):
    base = load(key)
    root = directory(base["project_id"])
    rows = json.loads((root/"rows.json").read_text(encoding="utf8"))
    return dict(parent=key, keep_project=True, online=False, video=True, digest=base["source"],
                path=str(root/"source.mp4"), results=dict(transcribe=dict(rows=rows,source="Project")))


def current(s):
    r = s["results"]
    return (r.get("revise_plan") or r["generate_edit_plan"])["plan"]


def number(value):
    return int(value) if value.isdigit() else "零一二三四五六七八九十".index(value.replace("两","二"))


@tools.register("根据上一版本修改剪辑参数或恢复历史版本")
def revise_plan(s):
    q = s["question"].strip()
    parent = s["parent"]
    base = load(parent)
    origin = parent
    if re.search("恢复|回滚|撤销|还原",q):
        origin = base.get("parent")
        if not origin:
            raise InvalidRevision
        plan = load(origin)
        if re.search("保留.*标题",q):
            for c,latest in zip(plan["clips"],base["clips"]):
                c["title"] = latest["title"]
    else:
        plan = deepcopy(base)
        match = re.search(r"第\s*([一二两三四五六七八九十]|\d+)",q)
        if not match and re.search(r"(?:最后|倒数第?)\s*[一1]?\s*(?:段|个|条)|末段",q):
            n = len(plan["clips"])
        elif match:
            n = number(match[1])
        elif len(plan["clips"]) > 1:
            raise InvalidRevision
        else:
            n = 1
        if not 1 <= n <= len(plan["clips"]):
            raise InvalidRevision
        c = plan["clips"][n-1]
        title = re.search(r"标题\s*(?:修改为|改成|改为|换成|设为|[:：])\s*(.+)",q)
        if title:
            value = title[1].strip(' 「」“”"')
            if not 1 <= len(value) <= 80:
                raise InvalidRevision
            c["title"] = value
            q = q[:title.start()]
        trim = re.search(r"(?:删掉|删除|去掉|剪掉|删|裁掉)?\s*(前|开头|最后|末尾|后|缩短)\s*(\d+(?:\.\d+)?|[一二两三四五六七八九十])秒",q)
        if trim:
            sec = float(trim[2]) if trim[2][0].isdigit() else number(trim[2])
            if trim[1] in ("前","开头"):
                c["start"] = round(c["start"]+sec,3)
            else:
                c["end"] = round(c["end"]-sec,3)
            if c["end"]-c["start"] < .5:
                raise InvalidRevision
        if re.search("竖屏|9[:：]16",q):
            c["ratio"] = "9:16"
        elif re.search("横屏|16[:：]9",q):
            c["ratio"] = "16:9"
        if "字幕" in q:
            c["subtitles"] = not bool(re.search("去掉|取消|删除|不要|关闭",q))
        if plan == base:
            raise InvalidRevision
    plan.update(parent=parent, version=base["version"]+1, reuse_from=origin)
    (tools.folder(s)/"edit.json").write_text(json.dumps(plan,ensure_ascii=False,indent=2),encoding="utf8")
    return dict(plan=plan,file="edit.json")


def spec(plan,c):
    return {k:c.get(k,plan["spec"][k]) for k in ("ratio","subtitles")}


def reuse(s,plan,clip):
    key = plan.get("reuse_from")
    if not key:
        return False
    old = load(key)
    prev = next(x for x in old["clips"] if x["id"] == clip["id"])
    if (spec(old,prev) != spec(plan,clip)
            or any(prev[k] != clip[k] for k in ("start","end"))):
        return False
    names = [clip["id"]+".mp4"]
    if spec(plan,clip)["subtitles"]:
        names.append(clip["id"]+".srt")
    if not all((directory(key)/name).is_file() for name in names):
        return False
    for name in names:
        shutil.copyfile(directory(key)/name,tools.folder(s)/name)
    return True
