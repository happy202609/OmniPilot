from collections import Counter, defaultdict
from .trajectory import counts, finalized


def ratio(a,b):
    return round(a/b,4) if b else None


def quality(rows):
    active = [r for r in rows if r["status"]!="skip"]
    tasks = [r for r in active if not r["negative"] and "spec" in r]
    t = Counter()
    groups = defaultdict(Counter)
    pairs = defaultdict(list)
    for r in active:
        spec = r.get("spec",{})
        for name in (spec.get("suite","regression"),spec.get("difficulty","standard")):
            groups[name]["total"]+=1
            groups[name]["passed"]+=int(r["status"]=="pass")
    by_tool = defaultdict(Counter)
    attempts = defaultdict(list)
    for r in tasks:
        spec = r["spec"]
        attempts[spec["id"]].append(r["status"]=="pass")
        want = Counter(spec["tools"])
        got = Counter(e["tool"] for e in r.get("events",[]) if e["type"]=="decision")
        for name in want.keys() | got.keys():
            by_tool[name].update(tp=min(want[name],got[name]),gold=want[name],pred=got[name])
        events=r.get("events",[])
        t.update(counts(spec,events))
        t["corrected"]+=counts(spec,finalized(events))["arg_ok"]
        t["repairs"]+=sum(e["type"]=="reflection" for e in events)
        t["finished"] += int(r["checks"].get("terminal",False))
        t["outcome"] += int(r["checks"].get("evidence",False) and
                             (not spec.get("input") or r["checks"].get("artifacts",False)))
        if spec.get("input") and not any(spec.get(k) for k in ("refs","times","phrase")):
            t["missing"]+=1
            t["empty_correct"]+=int(r["checks"].get("evidence",False))
        if spec.get("pair"):
            pairs[(spec["pair"],r.get("attempt",1))].append(bool(r["checks"].get("evidence")))
    complete = [x for x in pairs.values() if len(x)==2]
    k = max(map(len,attempts.values()),default=0)
    eligible = [a for a in attempts.values() if len(a)==k]
    detail = {key:dict(c,precision=ratio(c["tp"],c["pred"]),recall=ratio(c["tp"],c["gold"]))
              for key,c in sorted(by_tool.items())}
    return dict(final_argument_accuracy=ratio(t["corrected"],t["arg_n"]),repairs=t["repairs"],per_tool=detail,attempts=k,pass_at_k=ratio(sum(any(a) for a in eligible),len(eligible)) if k>1 else None,
        tool_precision=ratio(t["tp"],t["pred"]),tool_recall=ratio(t["tp"],t["gold"]),
        tool_f1=ratio(2*t["tp"],t["pred"]+t["gold"]),argument_accuracy=ratio(t["arg_ok"],t["arg_n"]),
        redundant_rate=ratio(t["duplicate"],t["pred"]),outcome_rate=ratio(t["outcome"],len(tasks)),
        no_evidence_accuracy=ratio(t["empty_correct"],t["missing"]),
        paired_accuracy=ratio(sum(all(x) for x in complete),len(complete)),
        paired_count=len(complete),tool_counts=dict(t),slices={k:dict(v) for k,v in groups.items()})
