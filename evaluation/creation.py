"""Offline black-box editing benchmark with white-box render accounting."""
import argparse
import hashlib
import io
import json
import os
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from time import perf_counter
from unittest.mock import patch

import av
from fastapi.testclient import TestClient

import creation
import study_tools

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/"benchmarks/creation.jsonl"
SIZE = {"原":(320,240),"横屏":(640,360),"16:9":(640,360),"竖屏":(360,640),"9:16":(360,640)}


def iou(a,b,x,y):
    return max(0,min(b,y)-max(a,x))/(max(b,y)-min(a,x))


def measure(raw, gold, sub):
    """Check decoded frame timestamps and center color against the blue/black fixture."""
    a,b = gold[:2]
    size = SIZE[gold[2] if len(gold)>2 else "原"]
    burn = len(gold)>3 and bool(gold[3])
    with av.open(io.BytesIO(raw)) as video:
        count, correct, white = 0,0,False
        for frame in video.decode(video=0):
            count += 1
            if count % 5 == 1:
                rgb = frame.to_ndarray(format="rgb24")
                center = rgb[frame.height//2,frame.width//2]
                correct += bool(center[2]<40 if 2<=round(a+frame.time,3)<4 else center[2]>180)
                white |= bool((rgb.min(axis=2)>170).any())
        if not count:
            raise ValueError("empty video")
        actual = frame.time + .04
        dims = (frame.width,frame.height)
    with av.open(io.BytesIO(raw)) as audio:
        audio_ok = next(audio.decode(audio=0),None) is not None
    expected = [[round(max(x,a)-a,3),round(min(y,b)-a,3),t] for x,y,t in
                study_tools.subtitle((ROOT/"demo.srt").read_text(encoding="utf8")) if x<b and y>a]
    rows = study_tools.subtitle(sub.decode()) if sub else []
    return dict(duration=abs(actual-(b-a))<.08 and abs(count-25*(b-a))<=1,
                dimensions=dims==size, audio=audio_ok, visual=correct==(count+4)//5,
                subtitles=rows==(expected if burn else []) and white==burn)


def fetch(client,url):
    r=client.get(url)
    r.raise_for_status()
    return r.content


def evaluate_turn(client, step, history, row):
    calls = row["renders"] = []
    original = creation.render

    def observe(s,clip,*args,**kwargs):
        original(s,clip,*args,**kwargs)
        calls.append(clip["id"])
        if "fault" in step and clip["id"]==f"clip_{step['fault']+1:02}" and calls.count(clip["id"])==1:
            (study_tools.folder(s)/(clip["id"]+"."+step["kind"])).write_bytes(b"broken")

    data = dict(question=step["q"],keep_project=True,online=False)
    files = {}
    if history:
        data["parent"]=history[-1]["id"]
    else:
        files={k:(n,(ROOT/n).read_bytes()) for k,n in [("media","demo.mp4"),("captions","demo.srt")]}
    start=perf_counter()
    with patch.object(creation,"render",observe):
        response=client.post("/study",data=data,files=files)
    row["ms"]=round((perf_counter()-start)*1000,2)
    response.raise_for_status()
    events=row["events"]=[json.loads(x[6:]) for x in response.text.splitlines() if x.startswith("data: ")]
    end=events[-1]
    checks=row["checks"]
    if step.get("error"):
        checks["rejection"]=end.get("error")==step["error"] and end["type"]=="error" and not calls
        return
    checks["completion"]=end["type"]=="final" and bool(end.get("project"))
    if not checks["completion"]:
        row["error"]=end.get("error","NoProject")
        return
    tools=[x["tool"] for x in events if x["type"]=="tool"]
    checks["trajectory"]=tools==(["revise_plan","render_clips","validate_artifact","finish"] if history else list(creation.FLOW))
    links=end["files"]
    plan=json.loads(fetch(client,links["edit.json"]))
    gold=step["g"]
    names=[f"clip_{i+1:02}" for i in range(len(gold))]
    checks["count"]=len(plan["clips"])==len(gold) and sorted(k for k in links if k.endswith(".mp4"))==[n+".mp4" for n in names]
    checks["version"]=plan["version"]==len(history)+1 and plan.get("parent")==data.get("parent")
    reuse=step.get("reuse",[])
    expected=[n for i,n in enumerate(names) if i not in reuse]
    if "fault" in step:
        expected.append(names[step["fault"]])
        checks["repair"]=end["project"]["repaired"]==[expected[-1]]
    checks["render_budget"]=Counter(calls)==Counter(expected)
    checks["reuse"]=sorted(end["project"]["reused"])==sorted(names[i] for i in reuse)
    hashes=[]
    row["iou"]=[]
    for i,g in enumerate(gold):
        clip=plan["clips"][i]
        n=names[i]
        raw=fetch(client,links[n+".mp4"])
        hashes.append(hashlib.sha256(raw).hexdigest())
        sub=fetch(client,links[n+".srt"]) if n+".srt" in links else None
        score=iou(clip["start"],clip["end"],*g[:2])
        row["iou"].append(score)
        checks[n+".location"]=score>=.95
        checks[n+".identity"]=clip["id"]==n
        if len(g)>4:
            checks[n+".title"]=clip["title"]==g[4]
        if i in reuse:
            old=history[step.get("origin",-1)]
            checks[n+".same_file"]=old["hashes"][i]==hashes[i]
            if len(g)<=4:
                checks[n+".same_title"]=old["clips"][i]["title"]==clip["title"]
        checks.update({n+"."+k:v for k,v in measure(raw,g,sub).items()})
    history.append(dict(id=end["project"]["id"],hashes=hashes,clips=plan["clips"]))


def run_case(client,case,attempt):
    turns,history=[],[]
    for step in case["turns"]:
        row=dict(question=step["q"],checks={})
        turns.append(row)
        try:
            evaluate_turn(client,step,history,row)
        except Exception as exc:
            row["error"]=type(exc).__name__
            row["checks"]["exception"]=False
        row["failed"]=[k for k,v in row["checks"].items() if not v]
        if row["failed"]:
            break
    return dict(id=case["id"],group=case["group"],gate=case["gate"],attempt=attempt,
                passed=not turns[-1]["failed"],turns=turns)


def summary(rows,k):
    groups=defaultdict(list)
    for r in rows:
        groups[r["id"]].append(r["passed"])
    turns=[t for r in rows for t in r["turns"]]
    clips=[x for t in turns for x in t.get("iou",[])]
    edits=[t for r in rows for t in r["turns"][1:] if "render_budget" in t["checks"]]
    total=sum(len(t["iou"]) for t in edits if "iou" in t)
    actual=sum(len(t["renders"]) for t in edits)
    def rate(items):
        return f"{sum(items)}/{len(items)}"
    media=[t for t in turns if "count" in t["checks"]]
    valid=[t["checks"]["count"] and "exception" not in t["checks"] and all(
        val for key,val in t["checks"].items() if key.split(".")[-1] in
        ("duration","visual","dimensions","audio","subtitles")) for t in media]
    return {"任务通过":rate([r["passed"] for r in rows]),
            f"pass^{k}":rate([len(g)==k and all(g) for g in groups.values()]),
            "成片验收":rate(valid),
            "多轮任务":rate([r["passed"] for r in rows if r["group"] in ("多轮","记忆恢复")]),
            "故障修复任务":rate([r["passed"] for r in rows if r["group"]=="成片验收"]),
            "轨迹合规":rate([t["checks"]["trajectory"] for t in turns if "trajectory" in t["checks"]]),
            "平均时间 IoU":round(mean(clips),4) if clips else None,
            "编辑实际编码/全量编码":f"{actual}/{total}",
            "平均请求耗时 ms":round(mean(t.get("ms",0) for t in turns),1),
            "失败项":dict(Counter(x.split(".")[-1] for t in turns for x in t["failed"]))}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--repeat",type=int,choices=range(1,6),default=3)
    parser.add_argument("--out",type=Path,default=ROOT/"reports/creation")
    parser.add_argument("--baseline",type=Path)
    args=parser.parse_args()
    os.environ["OMNI_OFFLINE"]="1"
    import main as api
    cases=[json.loads(x) for x in DATA.read_text(encoding="utf8").splitlines()]
    assert len(set(c["id"] for c in cases))==len(cases)==50
    sig=hashlib.sha256()
    for f in [DATA,ROOT/"demo.mp4",ROOT/"demo.srt",Path(__file__)]:
        sig.update(f.read_bytes())
    rows=[]
    with TestClient(api.app) as client:
        for i in range(1,args.repeat+1):
            for c in cases:
                with tempfile.TemporaryDirectory() as temp, patch.object(study_tools,"OUTPUT",Path(temp)):
                    r=run_case(client,c,i)
                rows.append(r)
                if not r["passed"]:
                    print(r["id"],r["turns"][-1]["failed"],r["turns"][-1].get("error"),flush=True)
            print(i,summary(rows,i),flush=True)
    metrics=summary(rows,args.repeat)
    failures=sorted({r["id"] for r in rows if not r["passed"]})
    report=dict(metrics=metrics,signature=sig.hexdigest(),repeat=args.repeat,failed=failures,cases=rows)
    if args.baseline:
        old=json.loads(args.baseline.read_text(encoding="utf8"))
        if (old["signature"],old["repeat"])!=(report["signature"],args.repeat):
            parser.error("Baseline dataset, scorer or repeat count differs")
        report["regressed"]=sorted(set(failures)-set(old["failed"]))
        report["fixed"]=sorted(set(old["failed"])-set(failures))
    args.out.mkdir(parents=True,exist_ok=True)
    (args.out/"creation.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    lines=["# OmniPilot 创作评测 · 离线", "", *[f"- {k}　{v}" for k,v in metrics.items()],
           "", "## 失败任务", ""]
    for r in rows:
        t=r["turns"][-1]
        if not r["passed"]:
            lines.append(f"- {r['id']} 第 {r['attempt']} 次 · {t['question']} · {t['failed']} {t.get('error','')}")
    (args.out/"creation.md").write_text("\n".join(lines),encoding="utf8")
    return int(bool(report.get("regressed")) or any(not r["passed"] and
        (r["gate"] or "exception" in r["turns"][-1]["failed"]) for r in rows))


if __name__=="__main__":
    raise SystemExit(main())
