def compare(previous, current):
    if previous["suite"] != current["suite"]:
        raise ValueError("Benchmark definitions changed. Generate a matching baseline.")
    old = {r["id"]:r["status"] for r in previous["cases"]}
    new = {r["id"]:r["status"] for r in current["cases"]}
    if old.keys() != new.keys():
        raise ValueError("Inconsistent case IDs")
    return {"regressed":[k for k in old if old[k]=="pass" and new[k]=="fail"],
            "lost_coverage":[k for k in old if old[k]!="skip" and new[k]=="skip"],
            "fixed":[k for k in old if old[k]=="fail" and new[k]=="pass"]}
