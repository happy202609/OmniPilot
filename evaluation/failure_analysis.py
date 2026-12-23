def diagnose(row):
    if row["status"]=="pass":
        return "ok"
    end=row["events"][-1]
    if end["type"]=="error":
        return end.get("stage","runtime")+"."+end.get("error","unknown")
    for key,label in [("selection","tool_selection"),("order","dependency"),("arguments","parameters"),
                      ("evidence","retrieval" if row["spec"].get("input") else "intervals"),
                      ("artifacts","export"),("judge","grounding_review"),("replay","storage")]:
        if key in row["failures"]:
            return label
    return "review"


def classify(checks):
    return [name for name, ok in checks.items() if not ok and (name != "trajectory" or all(checks.get(k) for k in ("selection","order","arguments")))]
