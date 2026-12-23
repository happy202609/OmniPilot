"""Run as a separate process. Fault injection never touches the running web server."""
import argparse
import hashlib
import json
import os
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from .dataset import ROOT, load
from .failure_analysis import classify
from .judge import judge
from .regression import compare
from .report import summary, write
from .scorer import score


def post(client, endpoint, data, files=None):
    response = client.post(endpoint, data=data, files=files)
    response.raise_for_status()
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def prepare(client, case):
    import main
    data = {"question":case["question"]}
    files = {}
    kind = case.get("input")
    if kind:
        data.update(strategy=case.get("strategy","compact"),reflect=case.get("reflect",False))
        data["keyword"] = case["keyword"]
        data["online"] = case.get("online",False)
        if kind in ("video","both","srt"):
            files["captions"] = ("demo.srt",(ROOT/"demo.srt").read_bytes())
        if kind in ("video","speech"):
            name = "speech.wav" if kind == "speech" else "demo.mp4"
            files["media"] = (name,(ROOT/name).read_bytes())
        if "document" in case:
            files["document"] = ("doc.txt",case["document"].encode())
        return "/study", data, files
    thread = uuid4().hex
    data["thread_id"] = thread
    if case.get("prior"):
        prior = post(client,"/run",dict(thread_id=thread,question=case["prior"]))
        if prior[-1]["type"] != "final":
            raise RuntimeError("history setup")
    if case.get("resume"):
        stream = main.run(ROOT/"demo.mp4",case["question"],thread)
        try:
            data["resume_id"] = next(stream)["task_id"]
            if next(stream).get("tool") != "black":
                raise RuntimeError("checkpoint setup")
        finally:
            stream.close()
        if case.get("wrongThread"):
            data["thread_id"] = uuid4().hex
    return "/run", data, files


def inject(stack, fault):
    from harness import executor, guardrails
    if fault in ("retry","timeout"):
        original = executor.invoke
        remaining = 1 if fault == "retry" else 3
        def invoke(*args):
            nonlocal remaining
            if remaining:
                remaining -= 1
                raise TimeoutError()
            return original(*args)
        stack.enter_context(patch.object(executor,"invoke",invoke))
    elif fault == "budget":
        stack.enter_context(patch.object(guardrails,"MAX_STEPS",1))
    elif fault == "blocked":
        stack.enter_context(patch.object(guardrails,"allowed",lambda state:[]))


def evaluate(client, case, use_judge=False):
    result = dict(spec=case,id=case["id"],category=case["category"],negative="error" in case,
        recovery=case.get("fault")=="retry" or bool(case.get("resume") and not case.get("wrongThread")),
        checks={},failures=[],status="fail")
    weights = Path(os.getenv("WHISPER_MODEL") or ROOT/".weights"/"tiny")
    if case.get("input")=="speech" and not (weights/"model.bin").is_file():
        return dict(result,status="skip",reason="缺少本地 Whisper 权重")
    stage = "setup"
    start = perf_counter()
    try:
        args = prepare(client, case)
        with ExitStack() as stack:
            inject(stack,case.get("fault"))
            stage = "request"
            start = perf_counter()
            rows = post(client,*args)
            result["ms"] = round((perf_counter()-start)*1000,2)
        end = rows[-1]
        result.update(trace_id=end["trace_id"],tokens=end["metrics"]["tokens"],events=rows,
                      tools=[e["tool"] for e in rows if e["type"]=="tool"])
        stage = "scoring"
        checks = result["checks"] = score(case,rows,client)
        result["failures"] = classify(checks)
        if use_judge and case.get("input") and end["type"]=="final":
            stage = "judge"
            result["judge"] = judge(case["question"],end)
            checks["judge"] = result["judge"]["grounded"]
            result["failures"] = classify(checks)
        result["status"] = "pass" if all(checks.values()) else "fail"
        from .failure_analysis import diagnose
        result["diagnosis"]=diagnose(result)
    except Exception as exc:
        result.setdefault("ms", round((perf_counter()-start)*1000,2))
        result["failures"].append(stage+"."+type(exc).__name__)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,default=ROOT/"reports")
    parser.add_argument("--baseline",type=Path)
    parser.add_argument("--judge",action="store_true",help="Send benchmark answers and evidence to CHAT_URL")
    parser.add_argument("--suite",choices=["all","regression","challenge"],default="all")
    parser.add_argument("--enhanced",action="store_true")
    parser.add_argument("--strict",action="store_true",help="Also fail on any challenge miss")
    parser.add_argument("--repeat",type=int,choices=range(1,6),default=1)
    parser.add_argument("--online",action="store_true",help="Send study text and subtitle tasks to the configured LLM only")
    parser.add_argument("--require-asr",action="store_true")
    args = parser.parse_args()
    os.environ["OMNI_OFFLINE"] = "0" if args.online else "1"
    import main as api
    os.environ["OMNI_OFFLINE"] = "0" if args.online else "1"
    if (args.online or args.judge) and not all(os.getenv(k) for k in ("MODEL_KEY","MODEL_NAME","CHAT_URL")):
        parser.error("Online mode needs MODEL_KEY, MODEL_NAME and CHAT_URL")
    cases = load(suite=args.suite)
    if args.online:
        cases = [dict(c,online=True) for c in cases if c.get("input") in ("text","srt","both")]
    if not cases:
        parser.error("No matching cases")
    signature = hashlib.sha256(json.dumps(["quality-v2",cases,args.judge,args.repeat],sort_keys=True).encode())
    for name in ("demo.mp4","demo.srt","speech.wav"):
        signature.update((ROOT/name).read_bytes())
    previous = json.loads(args.baseline.read_text(encoding="utf-8-sig")) if args.baseline else None
    with TestClient(api.app) as client:
        rows = []
        for attempt in range(1,args.repeat+1):
            for case in cases:
                variant = dict(case,strategy="summary",reflect=True) if args.enhanced else case
                row = evaluate(client,variant,args.judge)
                row["attempt"] = attempt
                if args.repeat>1:
                    row["id"] += f"@{attempt}"
                rows.append(row)
    protected = set(json.loads((ROOT/"benchmarks"/"gate.json").read_text(encoding="utf8")))
    lost = []
    if not args.online and args.suite!="regression":
        lost = sorted((protected - {r["spec"]["id"] for r in rows}) |
                      {r["spec"]["id"] for r in rows if r["spec"]["id"] in protected and r["status"]!="pass"})
        if lost:
            print("Challenge regression:", lost)
    report = dict(enhanced=args.enhanced,gate_failures=lost,mode="online" if args.online else "offline",scope=args.suite,
        model=os.getenv("MODEL_NAME") if args.online else None,created=datetime.now(timezone.utc).isoformat(),suite=signature.hexdigest(),
        storage="postgres" if api.DB else "local",redis=api.cache is not None,
        judge_model=os.getenv("MODEL_NAME") if args.judge else None,metrics=summary(rows),cases=rows)
    if previous:
        report["comparison"] = compare(previous,report)
    write(report,args.out)
    print(report["metrics"])
    failed = any(r["status"]=="fail" and (args.strict or r["spec"]["suite"]=="regression"
        or args.online or args.judge or any("." in f for f in r["failures"])) for r in rows)
    failed |= bool(lost) or bool(report.get("comparison",{}).get("regressed"))
    return int(failed or (args.require_asr and report["metrics"]["skipped"]>0)
               or bool(report.get("comparison",{}).get("lost_coverage")))


if __name__ == "__main__":
    raise SystemExit(main())



