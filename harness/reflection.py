"""Bounded verification of explicit user constraints. No access to labels."""
import json
import re


def literal(q):
    m = re.search(r'[「“"《]([^」”"》]{1,80})[」”"》]', q)
    return m[1].strip() if m else ""


def ordinal(q):
    m = re.search(r"第\s*([一二三四五六七八九十]|[0-9]+)\s*(?:次|处|段|个|条)", q)
    if not m:
        return None
    return int(m[1])-1 if m[1].isdigit() else "一二三四五六七八九十".index(m[1])


def review(s, result):
    name = s["action"]
    if name=="search" and not s.get("hybrid") and not s.get("term"):
        target = literal(s["question"])
        if target and target.casefold()!=result["term"].casefold():
            return {"term":target}
    if name in ("frame","clip"):
        index = ordinal(s["question"])
        if index is not None and index != result["index"]:
            if not 0 <= index < len(s["results"]["search"]["hits"]):
                raise IndexError("Requested segment unavailable")
            return {"index":index}
    return None


def payload(s, compact):
    strategy = s.get("strategy","compact")
    results = s["results"]
    if strategy=="full":
        evidence = results
    elif strategy=="window":
        evidence = dict(list(results.items())[-2:])
    else:
        evidence = compact(results)
        if strategy=="summary":
            # Retain source counts after retrieval, plus matching source lines before it.
            term = (s.get("term") or literal(s["question"])).casefold()
            for k in ("read_text","transcribe"):
                if k not in results:
                    continue
                lines = results[k]["text"].splitlines() if k=="read_text" else results[k]["rows"]
                matches = [x for x in lines if term and term in str(x).casefold()]
                evidence[k] = {"count":len(lines)}
                if "search" not in results:
                    evidence[k]["sample"] = (matches or lines)[:3]
    def encode(e):
        return json.dumps(dict(question=s["question"],keyword=s["term"],
            evidence=e,feedback=s["feedback"]),ensure_ascii=False)
    text = encode(evidence)
    clipped = len(text.encode()) > 32000
    if clipped:
        text = encode(compact(results))
    if len(text.encode()) > 32000:
        raise ValueError("Context limit")
    return text, clipped
