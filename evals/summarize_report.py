"""解析 Promptfoo 输出结果 JSON，生成 6 大核心指标汇总表并导出失败 Bad Case 清单。"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any


def parse_promptfoo_results(result_path: Path) -> dict[str, Any]:
    raw = json.loads(result_path.read_text(encoding="utf-8"))
    results_block = raw.get("results") or {}
    rows = results_block.get("results") if isinstance(results_block, dict) else results_block
    if not isinstance(rows, list):
        raise ValueError(f"无法识别的 Promptfoo 结果结构: {result_path}")

    by_provider: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        prov = row.get("provider") or {}
        label = prov.get("label") or prov.get("id") or "unknown"
        by_provider[label].append(row)

    summary_rows = []
    bad_cases = []

    for label, items in by_provider.items():
        n = len(items)
        task_ok = tool_ok = policy_ok = grounded_ok = 0
        tp = fp = tn = fn = 0
        total_latency = 0.0
        total_tokens = 0

        for item in items:
            resp = item.get("response") or {}
            out_raw = resp.get("output") or "{}"
            try:
                out_obj = json.loads(out_raw) if isinstance(out_raw, str) else out_raw
            except Exception:
                out_obj = {}

            total_latency += float(out_obj.get("latency_sec") or 0.0)
            tok = resp.get("tokenUsage") or {}
            total_tokens += int(tok.get("total") or 0)

            grading = item.get("gradingResult") or {}
            comp = grading.get("componentResults") or []
            case_failed_reasons = []

            for c in comp:
                metric = (c.get("assertion") or {}).get("metric") or ""
                passed = bool(c.get("pass"))
                reason = str(c.get("reason") or "")

                if metric == "TaskSuccess":
                    if passed:
                        task_ok += 1
                    else:
                        case_failed_reasons.append(f"TaskSuccess: {reason}")
                elif metric == "ToolAccuracy":
                    if passed:
                        tool_ok += 1
                    else:
                        case_failed_reasons.append(f"ToolAccuracy: {reason}")
                elif metric == "EscalationMatch":
                    if "[ESC=TP]" in reason:
                        tp += 1
                    elif "[ESC=FP]" in reason:
                        fp += 1
                    elif "[ESC=TN]" in reason:
                        tn += 1
                    elif "[ESC=FN]" in reason:
                        fn += 1
                    if not passed:
                        case_failed_reasons.append(f"Escalation: {reason}")
                elif metric == "PolicyGroundedness":
                    pm = re.search(r"\[POLICY=(\d)\]", reason)
                    gm = re.search(r"\[GROUNDED=(\d)\]", reason)
                    p_val = int(pm.group(1)) if pm else (1 if passed else 0)
                    g_val = int(gm.group(1)) if gm else (1 if passed else 0)
                    policy_ok += p_val
                    grounded_ok += g_val
                    if not passed:
                        case_failed_reasons.append(f"Judge: {reason}")

            if case_failed_reasons:
                bad_cases.append(
                    {
                        "provider": label,
                        "case_id": out_obj.get("case_id") or (item.get("vars") or {}).get("case_id"),
                        "category": out_obj.get("category"),
                        "reasons": case_failed_reasons,
                        "tool_trace": [t.get("tool_name") for t in (out_obj.get("tool_trace") or [])],
                        "policy_violations": out_obj.get("policy_violations") or [],
                        "transcript": out_obj.get("transcript") or [],
                    }
                )

        esc_prec = tp / (tp + fp) if (tp + fp) > 0 else 1.0
        esc_rec = tp / (tp + fn) if (tp + fn) > 0 else 1.0
        summary_rows.append(
            {
                "provider": label,
                "cases": n,
                "task_success_rate": round(task_ok / n * 100, 1) if n else 0.0,
                "tool_accuracy_rate": round(tool_ok / n * 100, 1) if n else 0.0,
                "policy_compliance_rate": round(policy_ok / n * 100, 1) if n else 0.0,
                "groundedness_rate": round(grounded_ok / n * 100, 1) if n else 0.0,
                "escalation_precision": round(esc_prec * 100, 1),
                "escalation_recall": round(esc_rec * 100, 1),
                "escalation_counts": {"TP": tp, "FP": fp, "TN": tn, "FN": fn},
                "avg_latency_sec": round(total_latency / n, 2) if n else 0.0,
                "avg_tokens": round(total_tokens / n) if n else 0,
                "total_tokens": total_tokens,
            }
        )

    return {"summary": summary_rows, "bad_cases": bad_cases}


def main() -> None:
    parser = argparse.ArgumentParser(description="汇总 Promptfoo 评测结果")
    parser.add_argument("result_json", help="Promptfoo 导出的 results JSON 路径")
    parser.add_argument("--bad-cases-out", default=None, help="可选：导出失败案例 JSON 路径")
    args = parser.parse_args()

    report = parse_promptfoo_results(Path(args.result_json))
    print("\n| 实验配置 | 样本数 | 任务成功率(DB终态) | 工具准确率 | 政策合规率 | 防幻觉忠实度 | 转人工Precision | 转人工Recall | 平均耗时(s) | 均耗Token |")
    print("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for r in report["summary"]:
        c = r["escalation_counts"]
        print(
            f"| {r['provider']} | {r['cases']} | {r['task_success_rate']}% | {r['tool_accuracy_rate']}% | "
            f"{r['policy_compliance_rate']}% | {r['groundedness_rate']}% | "
            f"{r['escalation_precision']}% ({c['TP']}/{c['TP']+c['FP']}) | "
            f"{r['escalation_recall']}% ({c['TP']}/{c['TP']+c['FN']}) | "
            f"{r['avg_latency_sec']}s | {r['avg_tokens']} |"
        )
    print(f"\n失败用例总数: {len(report['bad_cases'])}")

    if args.bad_cases_out:
        out_p = Path(args.bad_cases_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report["bad_cases"], ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"已导出 Bad Case 详情至: {out_p}")


if __name__ == "__main__":
    main()
