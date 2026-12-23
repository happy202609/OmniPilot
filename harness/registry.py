from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict
import media
from .validator import intervals


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Source(Empty):
    source: Literal["black", "silence", "overlap"]


@dataclass(frozen=True)
class Tool:
    fn: Callable
    args: type[BaseModel]
    description: str
    requires: tuple
    validate: Callable
    cacheable: bool

    def schema(self, name):
        return {"type": "function", "function": {
            "name": name, "description": self.description,
            "parameters": self.args.model_json_schema()}}


TOOLS = {}


def register(description, args=Empty, requires=(), validate=intervals, cacheable=False):
    def decorate(fn):
        if fn.__name__ in TOOLS:
            raise ValueError("duplicate name")
        TOOLS[fn.__name__] = Tool(fn, args, description, requires, validate, cacheable)
        return fn
    return decorate


@register("检测视频黑屏区间", cacheable=True)
def black(s):
    return media.detect(Path(s["path"]), "black")


@register("检测音频静音区间", cacheable=True)
def silence(s):
    return media.detect(Path(s["path"]), "silence")


@register("计算黑屏与静音同时发生的区间", requires=("black", "silence"))
def overlap(s):
    return media.overlap(s["results"]["black"], s["results"]["silence"])


@register("返回已检测的某种异常中最长的一段", args=Source)
def longest(s, source):
    rows = s["results"][source]
    return [max(rows, key=lambda row: row[1]-row[0])] if rows else []
