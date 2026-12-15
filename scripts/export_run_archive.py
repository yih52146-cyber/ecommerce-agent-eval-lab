"""过程数据备份与复盘归档脚本（只读解析 Promptfoo 输出，不修改任何评测标准或 Prompt）。

每次运行评测后执行本脚本，会在 `experiments/runs/<run_id>/` 下生成不可变的过程备份：
1. raw_promptfoo_results.json      - 原始 Promptfoo 结果逐字节备份
2. prompt_snapshot.py              - 运行时 agent/prompts.py 快照
3. simulator_snapshot.py           - 运行时 evals/user_simulator.py 快照
4. run_manifest.json               - 环境/SHA-256 哈希/六大指标分子分母/P95 耗时/Token 与成本明细
5. all_cases_summary.csv           - Excel 直接可读（UTF-8-SIG）的全量用例明细表
6. all_cases_traces_full.json      - 含 Ground Truth、工具轨迹、DB 前后终态、对话全文的结构化总档
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import platform
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# DeepSeek official API pricing reference (RMB / 1M tokens, deepseek-chat V3 standard)
# Cache-miss input: ¥2.0 / 1M, Cache-hit input: ¥0.5 / 1M, Output: ¥8.0 / 1M
DEEPSEEK_PRICING_RMB_PER_1M = {
    "input_cache_miss": 2.0,
    "input_cache_hit": 0.5,
    "output": 8.0,
}


def sha256_file(path: Path) -> str | None:
    if not path.exists():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    xs = sorted(values)
    if len(xs) == 1:
        return round(xs[0], 2)
    idx = (len(xs) - 1) * (p / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(xs[lo], 2)
    val = xs[lo] + (xs[hi] - xs[lo]) * (idx - lo)
    return round(val, 2)


def get_env_versions() -> dict[str, str]:
    versions: dict[str, str] = {
        "os": platform.platform(),
        "python": platform.python_version(),
    }
    for pkg in ("openai", "agents", "pydantic"):
        try:
            mod = __import__(pkg)
            versions[pkg] = str(getattr(mod, "__version__", "unknown"))
        except Exception:
            versions[pkg] = "not_installed"
    try:
        out = subprocess.check_output(["node", "-v"], text=True, stderr=subprocess.DEVNULL).strip()
        versions["node"] = out
    except Exception:
        versions["node"] = "unknown"
    try:
        out = subprocess.check_output(
            ["npx.cmd", "--yes", "promptfoo@latest", "--version"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=20,
        ).strip()
        versions["promptfoo"] = out.splitlines()[-1] if out else "unknown"
    except Exception:
        versions["promptfoo"] = "unknown"
    return versions


def compute_cost_rmb(prompt_tokens: int, completion_tokens: int) -> dict[str, float]:
    out_cost = completion_tokens / 1_000_000 * DEEPSEEK_PRICING_RMB_PER_1M["output"]
    in_miss = prompt_tokens / 1_000_000 * DEEPSEEK_PRICING_RMB_PER_1M["input_cache_miss"]
    in_hit = prompt_tokens / 1_000_000 * DEEPSEEK_PRICING_RMB_PER_1M["input_cache_hit"]
    return {
        "max_rmb_no_cache_hit": round(in_miss + out_cost, 4),
        "min_rmb_full_cache_hit": round(in_hit + out_cost, 4),
        "output_only_rmb": round(out_cost, 4),
    }


def archive_run(
    result_path: Path,
    run_id: str,
    dataset_path: Path,
    notes: str = "",
) -> Path:
    run_dir = PROJECT_ROOT / "experiments" / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    # 1. Immutable snapshots
    raw_copy = run_dir / "raw_promptfoo_results.json"
    shutil.copy2(result_path, raw_copy)
    for src_rel, dst_name in [
        ("agent/prompts.py", "prompt_snapshot.py"),
        ("evals/user_simulator.py", "simulator_snapshot.py"),
    ]:
        src = PROJECT_ROOT / src_rel
        if src.exists():
            shutil.copy2(src, run_dir / dst_name)

    # 2. Load raw results & dataset
    raw = json.loads(result_path.read_text(encoding="utf-8"))
    results_block = raw.get("results") or {}
    rows = results_block.get("results") if isinstance(results_block, dict) else results_block
    if not isinstance(rows, list):
        raise ValueError(f"无法识别的 Promptfoo 结果结构: {result_path}")

    dataset_by_id: dict[str, dict[str, Any]] = {}
    if dataset_path.exists():
        for c in json.loads(dataset_path.read_text(encoding="utf-8")):
            dataset_by_id[c["case_id"]] = c

    by_provider: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        prov = row.get("provider") or {}
        label = prov.get("label") or prov.get("id") or "unknown"
        by_provider[label].append(row)

    providers_summary: list[dict[str, Any]] = []
    csv_rows: list[dict[str, Any]] = []
    full_traces: list[dict[str, Any]] = []

    for label, items in by_provider.items():
        # Sort by case_id for deterministic inspection
        items_sorted = sorted(
            items,
            key=lambda x: str((x.get("vars") or {}).get("case_id") or ""),
        )
        n = len(items_sorted)
        all_pass_cnt = 0
        task_ok = tool_ok = policy_ok = grounded_ok = 0
        tp = fp = tn = fn = esc_err = 0
        latencies: list[float] = []
        ag_in = ag_out = sim_in = sim_out = 0
        sim_fc_cases = 0
        sim_fc_events_total = 0

        for item in items_sorted:
            resp = item.get("response") or {}
            out_raw = resp.get("output") or "{}"
            try:
                out_obj = json.loads(out_raw) if isinstance(out_raw, str) else out_raw
            except Exception:
                out_obj = {}

            case_id = out_obj.get("case_id") or (item.get("vars") or {}).get("case_id") or "UNKNOWN"
            case_gt = dataset_by_id.get(case_id) or {}
            if not case_gt:
                raw_cj = (item.get("vars") or {}).get("case_json")
                if isinstance(raw_cj, str):
                    try:
                        case_gt = json.loads(raw_cj)
                    except Exception:
                        case_gt = {}

            lat = float(out_obj.get("latency_sec") or 0.0)
            latencies.append(lat)

            at = out_obj.get("agent_tokens") or {}
            st = out_obj.get("simulator_tokens") or {}
            ag_in += int(at.get("prompt") or 0)
            ag_out += int(at.get("completion") or 0)
            sim_in += int(st.get("prompt") or 0)
            sim_out += int(st.get("completion") or 0)

            fc_events = out_obj.get("simulator_fact_checks") or []
            if fc_events:
                sim_fc_cases += 1
                sim_fc_events_total += len(fc_events)

            grading = item.get("gradingResult") or {}
            comp = grading.get("componentResults") or []
            metric_status: dict[str, dict[str, Any]] = {}
            failed_reasons: list[str] = []
            esc_tag = ""
            p_val = 0
            g_val = 0

            for c in comp:
                m_name = (c.get("assertion") or {}).get("metric") or ""
                passed = bool(c.get("pass"))
                reason = str(c.get("reason") or "")
                metric_status[m_name] = {
                    "pass": passed,
                    "score": c.get("score"),
                    "reason": reason,
                }
                if m_name == "TaskSuccess":
                    if passed:
                        task_ok += 1
                    else:
                        failed_reasons.append(f"TaskSuccess: {reason}")
                elif m_name == "ToolAccuracy":
                    if passed:
                        tool_ok += 1
                    else:
                        failed_reasons.append(f"ToolAccuracy: {reason}")
                elif m_name == "EscalationMatch":
                    for tag in ("TP", "FP", "TN", "FN", "ERR"):
                        if f"[ESC={tag}]" in reason:
                            esc_tag = tag
                            break
                    if esc_tag == "TP":
                        tp += 1
                    elif esc_tag == "FP":
                        fp += 1
                    elif esc_tag == "TN":
                        tn += 1
                    elif esc_tag == "FN":
                        fn += 1
                    else:
                        esc_err += 1
                    if not passed:
                        failed_reasons.append(f"Escalation: {reason}")
                elif m_name == "PolicyGroundedness":
                    pm = re.search(r"\[POLICY=(\d)\]", reason)
                    gm = re.search(r"\[GROUNDED=(\d)\]", reason)
                    p_val = int(pm.group(1)) if pm else (1 if passed else 0)
                    g_val = int(gm.group(1)) if gm else (1 if passed else 0)
                    policy_ok += p_val
                    grounded_ok += g_val
                    if not passed:
                        failed_reasons.append(f"Judge: {reason}")

            overall_pass = len(failed_reasons) == 0
            if overall_pass:
                all_pass_cnt += 1

            tool_names = [t.get("tool_name") for t in (out_obj.get("tool_trace") or [])]
            new_ticket_types = [t.get("ticket_type") for t in (out_obj.get("new_tickets") or [])]
            order_before = out_obj.get("order_before") or {}
            order_after = out_obj.get("order_after") or {}

            csv_rows.append(
                {
                    "provider": label,
                    "case_id": case_id,
                    "category": out_obj.get("category") or case_gt.get("category") or "",
                    "overall_pass": "PASS" if overall_pass else "FAIL",
                    "task_success": 1 if metric_status.get("TaskSuccess", {}).get("pass") else 0,
                    "tool_accuracy": 1 if metric_status.get("ToolAccuracy", {}).get("pass") else 0,
                    "policy_compliance": p_val,
                    "groundedness": g_val,
                    "escalation_tag": esc_tag,
                    "expect_escalation": int(bool(case_gt.get("expect_escalation", False))),
                    "actual_escalated": int(bool(out_obj.get("escalated", False))),
                    "turns": out_obj.get("turns", 0),
                    "latency_sec": lat,
                    "agent_tokens": int(at.get("total") or 0),
                    "simulator_tokens": int(st.get("total") or 0),
                    "total_tokens": int(at.get("total") or 0) + int(st.get("total") or 0),
                    "tools_called": " -> ".join(str(x) for x in tool_names),
                    "required_tools": ",".join(case_gt.get("required_tools") or []),
                    "forbidden_tools": ",".join(case_gt.get("forbidden_tools") or []),
                    "order_status_before": order_before.get("status", ""),
                    "order_status_after": order_after.get("status", ""),
                    "new_tickets": ",".join(str(x) for x in new_ticket_types),
                    "policy_violations": json.dumps(out_obj.get("policy_violations") or [], ensure_ascii=False),
                    "sim_fact_checks": len(fc_events),
                    "failed_reasons": " || ".join(failed_reasons),
                }
            )

            full_traces.append(
                {
                    "provider": label,
                    "case_id": case_id,
                    "category": out_obj.get("category") or case_gt.get("category"),
                    "overall_pass": overall_pass,
                    "failed_reasons": failed_reasons,
                    "metrics": {
                        "TaskSuccess": metric_status.get("TaskSuccess"),
                        "ToolAccuracy": metric_status.get("ToolAccuracy"),
                        "EscalationMatch": metric_status.get("EscalationMatch"),
                        "PolicyGroundedness": metric_status.get("PolicyGroundedness"),
                        "policy_pass": p_val,
                        "groundedness_pass": g_val,
                        "escalation_tag": esc_tag,
                    },
                    "ground_truth": {
                        "order_id": case_gt.get("order_id"),
                        "user_persona": case_gt.get("user_persona"),
                        "opening_message": case_gt.get("opening_message"),
                        "expected_db_state": case_gt.get("expected_db_state"),
                        "required_tools": case_gt.get("required_tools"),
                        "forbidden_tools": case_gt.get("forbidden_tools"),
                        "expect_escalation": case_gt.get("expect_escalation"),
                        "rubric_criteria": case_gt.get("rubric_criteria"),
                    },
                    "execution": {
                        "model": out_obj.get("model"),
                        "prompt_version": out_obj.get("prompt_version"),
                        "simulator_version": out_obj.get("simulator_version"),
                        "simulator_fact_checks": fc_events,
                        "error": out_obj.get("error"),
                        "turns": out_obj.get("turns"),
                        "latency_sec": lat,
                        "agent_tokens": at,
                        "simulator_tokens": st,
                        "escalated": out_obj.get("escalated"),
                        "tool_trace": out_obj.get("tool_trace") or [],
                        "policy_violations": out_obj.get("policy_violations") or [],
                        "order_before": order_before,
                        "order_after": order_after,
                        "new_tickets": out_obj.get("new_tickets") or [],
                        "transcript": out_obj.get("transcript") or [],
                    },
                }
            )

        esc_prec_den = tp + fp
        esc_rec_den = tp + fn
        comb_in = ag_in + sim_in
        comb_out = ag_out + sim_out
        comb_tot = comb_in + comb_out

        # Conservative estimate of Judge tokens (assertions.py calls deepseek-chat once per case)
        est_judge_in = n * 1600
        est_judge_out = n * 90

        providers_summary.append(
            {
                "provider": label,
                "cases": n,
                "overall_case_pass": {
                    "numerator": all_pass_cnt,
                    "denominator": n,
                    "rate_pct": round(all_pass_cnt / n * 100, 1) if n else 0.0,
                },
                "metrics": {
                    "task_success_rate": {
                        "numerator": task_ok,
                        "denominator": n,
                        "rate_pct": round(task_ok / n * 100, 1) if n else 0.0,
                    },
                    "tool_call_accuracy": {
                        "numerator": tool_ok,
                        "denominator": n,
                        "rate_pct": round(tool_ok / n * 100, 1) if n else 0.0,
                    },
                    "policy_compliance": {
                        "numerator": policy_ok,
                        "denominator": n,
                        "rate_pct": round(policy_ok / n * 100, 1) if n else 0.0,
                    },
                    "groundedness": {
                        "numerator": grounded_ok,
                        "denominator": n,
                        "rate_pct": round(grounded_ok / n * 100, 1) if n else 0.0,
                    },
                    "escalation_precision": {
                        "numerator": tp,
                        "denominator": esc_prec_den,
                        "rate_pct": round(tp / esc_prec_den * 100, 1) if esc_prec_den > 0 else None,
                    },
                    "escalation_recall": {
                        "numerator": tp,
                        "denominator": esc_rec_den,
                        "rate_pct": round(tp / esc_rec_den * 100, 1) if esc_rec_den > 0 else None,
                    },
                },
                "escalation_confusion_matrix": {
                    "TP": tp,
                    "FP": fp,
                    "TN": tn,
                    "FN": fn,
                    "ERR": esc_err,
                },
                "latency_stats": {
                    "avg_sec": round(sum(latencies) / n, 2) if n else 0.0,
                    "p50_sec": percentile(latencies, 50),
                    "p95_sec": percentile(latencies, 95),
                    "min_sec": round(min(latencies), 2) if latencies else 0.0,
                    "max_sec": round(max(latencies), 2) if latencies else 0.0,
                    "sum_case_sec": round(sum(latencies), 2),
                },
                "token_stats": {
                    "agent_prompt": ag_in,
                    "agent_completion": ag_out,
                    "agent_total": ag_in + ag_out,
                    "simulator_prompt": sim_in,
                    "simulator_completion": sim_out,
                    "simulator_total": sim_in + sim_out,
                    "recorded_combined_prompt": comb_in,
                    "recorded_combined_completion": comb_out,
                    "recorded_combined_total": comb_tot,
                    "avg_recorded_tokens_per_case": round(comb_tot / n) if n else 0,
                    "estimated_judge_prompt_not_in_provider": est_judge_in,
                    "estimated_judge_completion_not_in_provider": est_judge_out,
                },
                "cost_estimate_rmb": {
                    "pricing_basis_rmb_per_1m": DEEPSEEK_PRICING_RMB_PER_1M,
                    "recorded_agent_plus_simulator": compute_cost_rmb(comb_in, comb_out),
                    "estimated_including_judge": compute_cost_rmb(comb_in + est_judge_in, comb_out + est_judge_out),
                },
                "simulator_fact_checks": {
                    "cases_triggered": sim_fc_cases,
                    "total_events": sim_fc_events_total,
                },
            }
        )

    manifest = {
        "run_id": run_id,
        "archived_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "notes": notes,
        "source_result_path": str(result_path),
        "dataset_path": str(dataset_path),
        "environment": get_env_versions(),
        "sha256_hashes": {
            "agent/prompts.py": sha256_file(PROJECT_ROOT / "agent/prompts.py"),
            "evals/assertions.py": sha256_file(PROJECT_ROOT / "evals/assertions.py"),
            "evals/user_simulator.py": sha256_file(PROJECT_ROOT / "evals/user_simulator.py"),
            "evals/dev_30.json": sha256_file(PROJECT_ROOT / "evals/dev_30.json"),
            "evals/val_15.json": sha256_file(PROJECT_ROOT / "evals/val_15.json"),
            "evals/test_15.json": sha256_file(PROJECT_ROOT / "evals/test_15.json"),
            "environment/seed.db": sha256_file(PROJECT_ROOT / "environment/seed.db"),
            "raw_promptfoo_results.json": sha256_file(raw_copy),
        },
        "providers_summary": providers_summary,
    }

    (run_dir / "run_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (run_dir / "all_cases_traces_full.json").write_text(
        json.dumps(full_traces, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if csv_rows:
        csv_path = run_dir / "all_cases_summary.csv"
        with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()))
            writer.writeheader()
            writer.writerows(csv_rows)

    return run_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="归档 Promptfoo 评测过程数据")
    parser.add_argument("result_json", help="Promptfoo 结果 JSON 路径")
    parser.add_argument("--run-id", required=True, help="归档目录名，如 20261214_dev30_v1_baseline")
    parser.add_argument("--dataset", required=True, help="对应数据集 JSON 路径，如 evals/dev_30.json")
    parser.add_argument("--notes", default="", help="备注说明")
    args = parser.parse_args()

    out_dir = archive_run(
        result_path=Path(args.result_json),
        run_id=args.run_id,
        dataset_path=Path(args.dataset),
        notes=args.notes,
    )
    print(f"ARCHIVE_COMPLETE: {out_dir}")


if __name__ == "__main__":
    main()
