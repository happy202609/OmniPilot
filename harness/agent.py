from models import gateway
from . import context, guardrails, recovery
from .registry import TOOLS


def targets(question, history):
    keys = [k for k, word in (("black","黑屏"),("silence","静音")) if word in question]
    if not keys and history and any(w in question for w in ("上次","刚才","其中")):
        keys = history[-1]["targets"]
    if len(keys) != 1 or any(w in question for w in ("同时","重叠","交集")):
        return ["black","silence","overlap"]
    return keys


def choose(s, options):
    data = gateway.request(context.build(s), [TOOLS[k].schema(k) for k in options])
    return data


def decide(s):
    missing = [k for k in s["targets"] if k not in s["results"]]
    if "最长" in s["question"] and "longest" not in s["results"]:
        missing.append("longest")
    if not missing:
        return dict(route="end", event=dict(type="final", unit="s", results=s["results"],
                    evidence=list(s["results"]), tokens=s["tokens"]))
    if s["steps"] >= guardrails.MAX_STEPS or s["tokens"] >= guardrails.MAX_TOKENS:
        return dict(route="end",event=dict(type="error",error="BudgetExceeded"))
    options = guardrails.allowed(s)
    if not options:
        return dict(route="end",event=dict(type="error",error="NoAllowedTool"))
    used, usage = s["tokens"], {}
    mode = "rule"
    try:
        if gateway.enabled() and s["retries"] < 2:
            mode = "model"
            data = choose(s, options)
            usage = data.get("usage") or {}
            used += usage.get("total_tokens", 0)
            name, args = gateway.parse(data)
        else:
            if gateway.enabled():
                mode = "fallback"
            name = missing[0]
            args = {"source":s["targets"][-1]} if name == "longest" else {}
        args = guardrails.check(s, name, args)
    except Exception as exc:
        return dict(tokens=used, **recovery.failure(s, exc, "decision", mode=mode, usage=usage))
    return dict(action=name, args=args, tokens=used, route="execute", feedback="",
                event=dict(type="decision", allowed=options, mode=mode, usage=usage,
                           tool=name, args=args))

