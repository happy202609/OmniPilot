from .registry import TOOLS

MAX_STEPS = 8
MAX_TOKENS = 16000


def allowed(s):
    return [name for name, tool in TOOLS.items()
            if name not in s["results"] and all(k in s["results"] for k in tool.requires)
            and (name != "longest" or s["targets"][-1] in s["results"])]


def check(s, name, args):
    if name not in allowed(s):
        raise ValueError("tool unavailable")
    params = TOOLS[name].args.model_validate(args).model_dump()
    if name == "longest" and params["source"] != s["targets"][-1]:
        raise ValueError("wrong source")
    return params
