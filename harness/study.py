"""Evidence-driven study graph. Model chooses among permitted actions."""
import json
import re


from langgraph.graph import START, END, StateGraph

import creation
from mcp_tools.adapter import study_call
from models import gateway
from study_tools import TOOLS
from . import recovery, guardrails, reflection
from .state import State


class Study(State, total=False):
    parent: str
    keep_project: bool
    strategy: str
    reflect: bool
    repairs: int
    correcting: bool
    subtitle: str
    text: str
    image: str
    video: bool
    term: str
    online: bool

    cache: object
    hybrid: bool
    db: str | None



def vision_ready():
    import os
    from urllib.parse import urlsplit
    return (urlsplit(os.getenv("CHAT_URL","")).hostname != "api.deepseek.com"
            or bool(os.getenv("VISION_URL") and os.getenv("VISION_KEY") and os.getenv("VISION_MODEL")))


def options(s):
    r = s["results"]
    if creation.requested(s):
        flow = ("revise_plan","render_clips","validate_artifact","finish") if s.get("parent") else creation.FLOW
        return [next(k for k in flow if k not in r)]
    hits = r.get("search",{}).get("hits",[])
    choices = []
    if s["text"] and "read_text" not in r:
        choices.append("read_text")
    if (s["path"] or s["subtitle"]) and "transcribe" not in r:
        choices.append("transcribe")
    if choices:
        return choices
    if ("transcribe" in r or "read_text" in r) and "search" not in r:
        return ["search"]
    if hits and s["video"]:
        if "frame" not in r:
            choices.append("frame")
        if "clip" not in r and re.search("剪|片段|clip",s["question"],re.I):
            choices.append("clip")
    if s["online"] and vision_ready() and ("frame" in r or s["image"]) and "vision" not in r and "frame" not in choices:
        choices.append("vision")
    if not choices or (choices==["frame"] and not re.search("截图|画面|抽帧|图片|笔记",s["question"])):
        choices.append("finish")
    return choices


def local(s,allowed):
    name = allowed[0]
    if creation.requested(s):
        if name == "generate_edit_plan":
            return name, creation.choose(s["results"]["find_highlights"])
        if name == "finish":
            return name, {"answer":creation.answer(s)}
        return name, {}
    if name=="search":
        if not s["term"] and s.get("hybrid"):
            return name, {"term":s["question"][:80]}
        if not s["term"]:
            rows = s["results"].get("transcribe",{}).get("rows",[])
            words = re.findall(r"[一-龥]{2,}",s["question"])
            for size in range(12,1,-1):
                for word in words:
                    for pos in range(len(word)-size+1):
                        part = word[pos:pos+size]
                        if any(part in row[2] for row in rows):
                            return name, {"term":part}
        terms = re.findall(r"[a-zA-Z][a-zA-Z0-9 +._-]*",s["question"])
        return name, {"term":s["term"] or (max(terms,key=len).strip() if terms else "*")}
    if name in ("frame","clip"):
        return name, {"index":0}
    if name=="finish":
        r = s["results"].get("search",{})
        found = r.get("hits") or r.get("references")
        answer = "离线摘录，详见下方原始证据。" if found else "未找到匹配文本或缺少可用证据。"
        return name, {"answer":answer}
    return name, {}


def compact(r):
    brief = {}
    for name,item in r.items():
        if name=="transcribe":
            brief[name] = {"count":len(item["rows"]),"sample":item["rows"][:2]}
        elif name=="read_text":
            brief[name] = item["text"][:800]
        elif name=="search":
            brief[name] = dict(item,hits=[[a,b,x[:160]] for a,b,x in item["hits"]])
        else:
            brief[name] = item
    return brief


def decide(s):
    if s["steps"]>=guardrails.MAX_STEPS or s["tokens"]>=guardrails.MAX_TOKENS:
        return dict(route="end",event=dict(type="error",error="BudgetExceeded"))
    allowed = options(s)
    usage = {}
    use_model = s["online"] and (not creation.requested(s) or allowed == ["generate_edit_plan"])
    mode = "model" if use_model else "offline"
    try:
        payload, clipped = reflection.payload(s,compact)
        if use_model:
            data = gateway.study_request(payload,[TOOLS[k].schema(k) for k in allowed])
            usage = data.get("usage") or {}
            name,args = gateway.parse(data)
        else:
            name,args = local(s,allowed)
        if name not in allowed:
            raise ValueError("invalid action")
        args = TOOLS[name].args.model_validate(args).model_dump()
        if name=="generate_edit_plan":
            creation.check(s["results"]["find_highlights"], **args)
        if name=="search" and s["term"]:
            args["term"] = s["term"]
        if name in ("frame","clip") and args["index"]>=len(s["results"]["search"]["hits"]):
            raise IndexError("invalid evidence")
    except Exception as exc:
        return dict(tokens=s["tokens"]+usage.get("total_tokens",0),
                    **recovery.failure(s,exc,"decision",mode=mode,usage=usage))
    return dict(route="execute",action=name,args=args,feedback="",
                tokens=s["tokens"]+usage.get("total_tokens",0),
                event=dict(type="decision",context_bytes=len(payload.encode()),clipped=clipped,strategy=s.get("strategy"),tool=name,mode=mode,allowed=allowed,
                           args=args if name!="finish" else {},usage=usage))


def execute(s):
    name = s["action"]
    try:
        if name not in options(s):
            raise ValueError("invalid action")
        tool = TOOLS[name]
        args = tool.args.model_validate(s["args"]).model_dump()
        if s["steps"]>=guardrails.MAX_STEPS or s["tokens"]>=guardrails.MAX_TOKENS:
            return dict(route="end",event=dict(type="error",error="BudgetExceeded"))
        result = tool.validate(study_call(s,name,tool,args))
        correction = reflection.review(s,result) if s.get("reflect") else None
        if correction:
            if s.get("correcting") or s.get("repairs",0)>=3:
                return dict(route="end",event=dict(type="error",error="ReflectionLimit"))
            fixed = tool.args.model_validate(correction).model_dump()
            return dict(route="execute",steps=s["steps"]+1,repairs=s.get("repairs",0)+1,
                args=fixed,correcting=True,event=dict(type="reflection",tool=name,
                before=args,after=fixed,reason="LiteralMismatch" if name=="search" else "IndexMismatch"))
    except Exception as exc:
        return recovery.failure(s,exc,"execute",tool=name)
    usage = result.get("usage",{})
    return dict(route="end" if name=="finish" else "decision",
                correcting=False,steps=s["steps"]+1, results={**s["results"],name:result},
                tokens=s["tokens"]+usage.get("total_tokens",0),
                event=dict(type="tool",tool=name,args=args if name!="finish" else {},cache=result.get("cache","disabled"),
                           usage=usage,output=compact({name:result})[name]))


def build():
    g = StateGraph(Study)
    g.add_node("decision",decide)
    g.add_node("execute",execute)
    g.add_edge(START,"decision")
    for node in ("decision","execute"):
        g.add_conditional_edges(node,lambda s:s["route"],
                                {"decision":"decision","execute":"execute","end":END})
    return g.compile()


