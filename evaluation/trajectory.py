"""Evaluate observed decisions, separately from successful tool completions."""
from collections import Counter


def norm(s):
    return "".join(str(s).casefold().split())


def term_ok(case, value):
    return any(norm(value)==norm(t) for t in case.get("terms",[case.get("keyword")]))


def arg_ok(case, event):
    k, a = event["tool"], event.get("args",{})
    if k == "search":
        return set(a)=={"term"} and term_ok(case,a["term"])
    if k in ("frame","clip"):
        return a == {"index":case.get("index",0)}
    if k == "longest":
        return "longest" in case["tools"] and a == {"source":case["tools"][-2]}
    return a == {}


def counts(case, rows):
    planned = case["tools"] or (["silence"] if case.get("fault")=="timeout" else [])
    decisions = [r for r in rows if r["type"]=="decision"]
    actual = Counter(d["tool"] for d in decisions)
    correct = sum((Counter(planned) & actual).values())
    params = [d for d in decisions if d["tool"] in ("search","frame","clip","longest")]
    return dict(tp=correct,pred=len(decisions),gold=len(planned),
                duplicate=sum(actual.values())-len(actual),
                arg_ok=sum(arg_ok(case,d) for d in params),arg_n=len(params))


def finalized(rows):
    # Preserve raw decisions for first-pass metrics. A repair must match an open decision.
    effective = []
    for e in rows:
        if e["type"]=="reflection" and effective:
            d=effective[-1]
            if (d["type"]=="decision" and d["tool"]==e["tool"] and
                    d["args"]==e["before"] and not d.get("repaired")):
                effective[-1]=dict(d,args=e["after"],repaired=True)
                continue
        effective.append(e)
    return effective


def inspect(case, rows):
    rows = finalized(rows)
    totals = counts(case,rows)
    expected = set(case["tools"])
    selection = totals["tp"] == totals["pred"] == totals["gold"]
    deps = {"overlap":{"black","silence"}, "search":{"transcribe","read_text"},
            "frame":{"search"}, "clip":{"search"}, "vision":{"frame"},
            "finish":expected-{"finish"}, "longest":set(case["tools"][-2:-1])}
    done = {"black"} if case.get("resume") else set()
    pending = None
    valid = order = True
    retries = 0
    for event in rows[:-1]:
        kind, k = event["type"], event.get("tool")
        if kind=="decision":
            valid &= k in event["allowed"] and arg_ok(case,event)
            needed = deps.get(k,set()) & (expected | done)
            order &= pending is None and needed <= done and k not in done
            pending = event
        elif kind=="tool":
            if not pending or pending["tool"]!=k:
                order=False
            else:
                valid &= event.get("args",pending["args"])==pending["args"]
            done.add(k)
            pending=None
        elif kind=="retry":
            retries += 1
            order &= bool(pending and pending["tool"]==k and event.get("attempt")==retries
                          and event.get("error")=="TimeoutError")
        else:
            order=False
    fault = case.get("fault")
    order &= retries=={"retry":1,"timeout":2}.get(fault,0)
    order &= (pending is not None)==(fault=="timeout")
    order &= bool(rows and rows[-1]["type"]==("error" if case.get("error") else "final"))
    completed = Counter(r.get("tool") for r in rows if r["type"]=="tool")==Counter(case["tools"])
    return dict(selection=selection,arguments=valid,order=order,
                trajectory=selection and valid and order and completed)
