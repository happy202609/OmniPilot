import json
import os
import redis
from . import recovery, guardrails
from .registry import TOOLS


def connect():
    url = os.getenv("REDIS_URL")
    if url:
        return redis.Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)


def invoke(s, cache):
    name = s["action"]
    args = guardrails.check(s, name, s["args"])
    tool = TOOLS[name]
    status = "disabled"
    key = f"omni:v2:{s['digest']}:{name}:" + json.dumps(args, sort_keys=True)
    if cache is not None and tool.cacheable:
        try:
            raw = cache.get(key)
            if raw:
                return tool.validate(json.loads(raw)), "hit"
            status = "miss"
        except redis.RedisError:
            status = "unavailable"
        except (ValueError, TypeError):
            status = "invalid"
    if s.get("video_client") and name in ("black","silence"):
        result = tool.validate(s["video_client"].call("inspect_video",kind=name)["intervals"])
    else:
        result = tool.validate(tool.fn(s, **args))
    if status in ("miss","invalid"):
        try:
            cache.setex(key, 3600, json.dumps(result))
        except redis.RedisError:
            status = "write_failed"
    return result, status


def execute(s, cache):
    name = s["action"]
    try:
        value, status = invoke(s, cache)
    except Exception as exc:
        return recovery.failure(s, exc, "execute", tool=name)
    return dict(results={**s["results"], name:value}, steps=s["steps"]+1,
                route="decision",feedback="",event=dict(type="tool",tool=name,
                args=s["args"], intervals=value, cache=status))
