import json
import math
from collections import Counter
from .quality import quality


def summary(rows):
    active = [r for r in rows if r["status"] != "skip"]
    times = sorted(r["ms"] for r in active)
    def rate(items, key=None):
        values = [r["status"] == "pass" if key is None else r["checks"].get(key,False) for r in items]
        return f"{sum(values)}/{len(values)}" if values else "N/A"
    tasks = [r for r in active if not r["negative"]]
    return dict(passed=rate(active), skipped=len(rows)-len(active), task_success=rate(tasks),
        expected_rejection=rate([r for r in active if r["negative"]]),
        recovery=rate([r for r in tasks if r["recovery"]]),
        selection=rate(tasks,"selection"), trajectory=rate(tasks,"trajectory"), **quality(rows),
        evidence=rate(tasks,"evidence"), replay=rate(active,"replay"),
        p50_ms=times[math.ceil(len(times)*.5)-1] if times else None,
        p95_ms=times[math.ceil(len(times)*.95)-1] if times else None,
        agent_tokens=sum(r.get("tokens",0) for r in active),
        judge_grounded=rate([r for r in active if "judge" in r],"judge"),
        failures=dict(Counter(f for r in active for f in r["failures"])))


def write(report, folder):
    folder.mkdir(parents=True,exist_ok=True)
    (folder/"evaluation.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    lines = ["# OmniPilot · "+report.get("mode","offline")+" · "+report.get("scope","all"), "", report["created"],
        "", "分母排除跳过项。工具选择和轨迹只计正常任务。outcome_rate 单独计算证据与产物达标率。任务成功率与证据指标不含预期拒绝。耗时为本机请求至读完 SSE，含冷启动，不含准备、评分和裁判。", "",
        "| 指标 | 结果 |", "|---|---|"]
    for k,v in report["metrics"].items():
        if k not in ("per_tool","slices","tool_counts"):
            lines.append(f"| {k} | {v if v is not None else 'N/A'} |")
    lines.extend(["","## 工具诊断","","| 工具 | 命中 | 预测 | 期望 | Precision | Recall |","|---|---:|---:|---:|---:|---:|"])
    for name,v in report["metrics"]["per_tool"].items():
        lines.append(f"| {name} | {v['tp']} | {v['pred']} | {v['gold']} | {v['precision']} | {v['recall']} |")
    lines.extend(["","## 分组通过数","","| 分组 | 通过 / 执行 |","|---|---|"])
    for k,v in report["metrics"]["slices"].items():
        lines.append(f"| {k} | {v['passed']} / {v['total']} |")
    if "comparison" in report:
        lines.extend(["","## 与基线对比","",str(report["comparison"])])
    lines.extend(["","## 用例与失败定位","","| 用例 | 结果 | 工具 | ms | 失败项或跳过原因 | Trace ID |",
                  "|---|---|---|---:|---|---|"])
    for r in report["cases"]:
        reason = r.get("reason") or ", ".join(r["failures"])
        lines.append(f"| {r['id']} | {r['status']} | {' → '.join(r.get('tools',[]))} | {r.get('ms','–')} | {reason} | {r.get('trace_id','–')} |")
    (folder/"evaluation.md").write_text("\n".join(lines)+"\n",encoding="utf8")
