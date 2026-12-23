"""Independent prompt set. Default is local and never invokes a provider."""
import argparse
import json
import os
from pathlib import Path
from fastapi.testclient import TestClient
from .dataset import ROOT
from .runner import evaluate
from .report import summary


def bench(client,cases,name,strategy,reflect,online):
    rows=[evaluate(client,dict(c,strategy=strategy,reflect=reflect,online=online)) for c in cases]
    metrics=summary(rows)
    events=[e for r in rows for e in r.get("events",[])]
    metrics["payload_bytes"]=sum(e.get("context_bytes",0) for e in events)
    metrics["executions"]=sum(e["type"] in ("tool","reflection") for e in events)
    metrics["failures_by_case"]={r["id"]:r.get("diagnosis",r["failures"]) for r in rows if r["status"]!="pass"}
    metrics["infra_errors"]=[r["id"] for r in rows if not r.get("events") or r["events"][-1]["type"]=="error"]
    return dict(version=name,strategy=strategy,reflect=reflect,online=online,**metrics)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--online",action="store_true")
    parser.add_argument("--out",type=Path,default=ROOT/"reports"/"experiment")
    args=parser.parse_args()
    os.environ["OMNI_OFFLINE"]="0" if args.online else "1"
    import main as api
    from models.gateway import enabled
    if args.online and not enabled():
        parser.error("Set MODEL_KEY before requesting online trials")
    cases=json.loads((ROOT/"benchmarks/holdout.json").read_text(encoding="utf-8-sig"))
    for c in cases:
        if c["input"]=="text":
            c["document"]="安全规程与日常检查记录。\n"*180+c["document"]
    variants=[("V0","full",False,False)]
    if args.online:
        cases=[c for c in cases if c["input"]=="text"]
        variants.extend([("V1","full",False,True),("V2","summary",False,True),
                         ("V3","summary",True,True)])
    else:
        variants.extend([("window","window",False,False),("summary","summary",False,False),
                         ("summary+review","summary",True,False)])
    with TestClient(api.app) as client:
        result=[bench(client,cases,*v) for v in variants]
    folder=args.out/("online" if args.online else "local")
    folder.mkdir(exist_ok=True,parents=True)
    (folder/"metrics.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf8")
    lines=["# 留出问题对照实验","", "同组使用相同输入。离线策略仅组装上下文，决策规则直接读取状态。字节数为整组决策载荷合计，执行次数含复核引起的重做。","",
        "| 版本 | 通过 | 工具执行 | 复核修正 | 载荷字节 | Token | P95 ms |","|---|---|---|---|---|---|---|"]
    for r in result:
        lines.append("| {version} | {passed} | {executions} | {repairs} | {payload_bytes} | {agent_tokens} | {p95_ms} |".format(**r))
    print(*lines,sep="\n")
    (folder/"results.md").write_text("\n".join(lines),encoding="utf8")
    if any(r["infra_errors"] for r in result):
        raise SystemExit(1)


if __name__=="__main__":
    main()
