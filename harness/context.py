import json

# UTF-8 byte cap for evidence, independent of provider usage accounting.
def build(s, limit=4096):
    ctx = {"question": s["question"], "required": s["targets"],
           "feedback": s["feedback"], "evidence": {}, "history": []}

    def fits():
        return len(json.dumps(ctx, ensure_ascii=False).encode()) <= limit

    for name, rows in s["results"].items():
        ctx["evidence"][name] = {"count": len(rows), "sample": []}
    if not fits():
        raise ValueError("context too large")
    for name, rows in s["results"].items():
        for row in rows[:5]:
            sample = ctx["evidence"][name]["sample"]
            sample.append(row)
            if not fits():
                sample.pop()
                break
    for item in reversed(s["history"][-3:]):
        ctx["history"].insert(0, item)
        if not fits():
            ctx["history"].pop(0)
            break
    return json.dumps(ctx, ensure_ascii=False)
