from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]


def load(folder=ROOT / "benchmarks", suite="all"):
    cases = {}
    paths = sorted(folder.glob("*.jsonl")) if suite!="challenge" else []
    if suite!="regression":
        paths.extend(sorted((folder/"challenge").glob("*.jsonl")))
    for path in paths:
        if path == folder/"creation.jsonl":  # multi-turn schema, evaluated by evaluation.creation
            continue
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if not line.strip():
                continue
            case = json.loads(line)
            key = case["id"]
            if key in cases or not case["question"] or not isinstance(case["tools"], list):
                raise ValueError(f"Invalid or duplicate case {key}")
            challenge = path.parent.name=="challenge"
            if challenge and case.get("difficulty") not in {"easy","medium","hard","adversarial"}:
                raise ValueError(key)
            if "distractors" in case:
                noise = "".join(f"附录 {i}：本段说明硬件维护时间与设备编号。\n" for i in range(case["distractors"]))
                case["document"] = noise + case["document"]
            cases[key] = dict(case, category=path.stem,suite="challenge" if challenge else "regression")
    if not cases:
        raise ValueError("Empty benchmark")
    return list(cases.values())
