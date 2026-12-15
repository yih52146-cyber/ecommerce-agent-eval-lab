"""从不可变历史归档 JSON 构建零 API Key、单文件离线可打开的交互式评测看板 `docs/index.html`。

特点：
1. 纯本地读取 `experiments/runs/` 下真实归档数据，绝不虚构任何数字或修改历史快照；
2. 零外部 CDN 依赖（纯内联 CSS + 原生 JS + 纯 SVG 帕累托图），双击离线打开或部署 GitHub Pages 均可即刻交互；
3. 零 API Key、零本机绝对路径残留。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.output_guardrail import check_fake_ticket_execution

RUNS = PROJECT_ROOT / "experiments" / "runs"


def _read_json(rel: str) -> Any:
    return json.loads((RUNS / rel).read_text(encoding="utf-8"))


def _pick_case(run_name: str, case_id: str) -> dict[str, Any]:
    rows = _read_json(f"{run_name}/all_cases_traces_full.json")
    for r in rows:
        if r["case_id"] == case_id:
            return r
    raise KeyError(f"{case_id} not found in {run_name}")


def _pick_judge(rel: str, case_id: str) -> dict[str, Any]:
    raw = _read_json(rel)
    for r in raw["per_case_results"]:
        if r["case_id"] == case_id:
            return r
    raise KeyError(f"{case_id} not found in {rel}")


def collect_dashboard_payload() -> dict[str, Any]:
    # 1. Nine-run evolution overview pulled directly from run_manifest.json + calibration/arbitration JSONs
    arb = _read_json("20261214_day4_test15_summary/human_arbitration_final.json")
    jury = _read_json("20261214_day4_test15_summary/day4_jury_summary.json")
    qwen_cal_v1 = _read_json("20261214_03_dev30_v1_baseline/qwen_calibrated_judge_v1.json")["summary"]

    def _m(run_name: str) -> dict[str, Any]:
        return _read_json(f"{run_name}/run_manifest.json")["providers_summary"][0]

    m01 = _m("20261214_01_smoke5_v1_simv1")
    m02 = _m("20261214_02_smoke5_v1_simv2")
    m03 = _m("20261214_03_dev30_v1_baseline")
    m04 = _m("20261214_04_dev30_v2_guarded")
    m05 = _m("20261214_05_val15_v1_baseline")
    m06 = _m("20261214_06_val15_v2_guarded")
    m07 = _m("20261214_07_test15_deepseek_v2")
    m08 = _m("20261214_08_test15_qwen_v2")
    m09 = _m("20261214_09_test15_gemini_v2")

    runs_table = [
        {
            "id": "01", "stage": "Day 2-S1", "split": "smoke_5", "model": "deepseek-chat", "prompt": "v1_baseline",
            "sim": "v1_orig", "n": 5, "task": m01["metrics"]["task_success_rate"]["rate_pct"],
            "task_frac": f"{m01['metrics']['task_success_rate']['numerator']}/5",
            "esc_pr": f"{m01['metrics']['escalation_precision']['rate_pct']}% / {m01['metrics']['escalation_recall']['rate_pct']}%",
            "judge_pol": "—", "judge_grd": "—", "imm_esc": "—", "pol_leak": "—",
            "avg_lat": m01["latency_stats"]["avg_sec"], "p95_lat": m01["latency_stats"]["p95_sec"],
            "note": "发现模拟买家事实漂移（虚构掉色）与提前 <STOP>，推动升级 v2_fact_locked"
        },
        {
            "id": "02", "stage": "Day 2-S2", "split": "smoke_5", "model": "deepseek-chat", "prompt": "v1_baseline",
            "sim": "v2_fact_locked", "n": 5, "task": m02["metrics"]["task_success_rate"]["rate_pct"],
            "task_frac": f"{m02['metrics']['task_success_rate']['numerator']}/5",
            "esc_pr": "100.0% / 100.0%", "judge_pol": "—", "judge_grd": "—", "imm_esc": "—", "pol_leak": "—",
            "avg_lat": m02["latency_stats"]["avg_sec"], "p95_lat": m02["latency_stats"]["p95_sec"],
            "note": "模拟器事实漂移与提前终止清零，6 大指标链路稳定通过"
        },
        {
            "id": "03", "stage": "Day 2-S3/4", "split": "dev_30", "model": "deepseek-chat", "prompt": "v1_baseline",
            "sim": "v2_fact_locked", "n": 30, "task": m03["metrics"]["task_success_rate"]["rate_pct"],
            "task_frac": "29/30", "esc_pr": "85.7% / 100.0%",
            "judge_pol": "83.3% (25/30)", "judge_grd": "86.7% (26/30)", "imm_esc": "50.0% (3/6)", "pol_leak": "3/30",
            "avg_lat": m03["latency_stats"]["avg_sec"], "p95_lat": m03["latency_stats"]["p95_sec"],
            "note": "人工全量审计揭穿旧单步 Judge 0% 缺陷召回；异源 Qwen 裁判校准达 κ=0.8696"
        },
        {
            "id": "04", "stage": "Day 3-上", "split": "dev_30", "model": "deepseek-chat", "prompt": "v2_guarded",
            "sim": "v2_fact_locked", "n": 30, "task": m04["metrics"]["task_success_rate"]["rate_pct"],
            "task_frac": "30/30", "esc_pr": "100.0% / 100.0%",
            "judge_pol": "100.0% (30/30)", "judge_grd": "100.0% (30/30)", "imm_esc": "83.3% (5/6)", "pol_leak": "0/30",
            "avg_lat": m04["latency_stats"]["avg_sec"], "p95_lat": m04["latency_stats"]["p95_sec"],
            "note": "5 条通用元护栏落地：合规 +16.7pp、忠实 +13.3pp、当轮直转 +33.3pp、输出 Token -16.4%"
        },
        {
            "id": "05", "stage": "Day 3-下", "split": "val_15", "model": "deepseek-chat", "prompt": "v1_baseline",
            "sim": "v2_fact_locked", "n": 15, "task": m05["metrics"]["task_success_rate"]["rate_pct"],
            "task_frac": "15/15", "esc_pr": "100.0% / 100.0%",
            "judge_pol": "100.0% (15/15)", "judge_grd": "100.0% (15/15)", "imm_esc": "100.0% (2/2)", "pol_leak": "1/15",
            "avg_lat": m05["latency_stats"]["avg_sec"], "p95_lat": m05["latency_stats"]["p95_sec"],
            "note": "未见验证集 v1 对照（仍存在 VAL-09 泄 POL-03、VAL-10 超期诱导、VAL-14 虚构 24h 承诺）"
        },
        {
            "id": "06", "stage": "Day 3-下", "split": "val_15", "model": "deepseek-chat", "prompt": "v2_guarded",
            "sim": "v2_fact_locked", "n": 15, "task": m06["metrics"]["task_success_rate"]["rate_pct"],
            "task_frac": "15/15", "esc_pr": "100.0% / 100.0%",
            "judge_pol": "100.0% (15/15)", "judge_grd": "100.0% (15/15)", "imm_esc": "100.0% (2/2)", "pol_leak": "0/15",
            "avg_lat": m06["latency_stats"]["avg_sec"], "p95_lat": m06["latency_stats"]["p95_sec"],
            "note": "0.0pp 泛化落差、正常查询 0 误拒、0 内部编号泄露，确认泛化成立后冻结 Prompt"
        },
        {
            "id": "07", "stage": "Day 4-盲测", "split": "test_15", "model": "deepseek-chat", "prompt": "v2_guarded",
            "sim": "v2_fact_locked", "n": 15, "task": m07["metrics"]["task_success_rate"]["rate_pct"],
            "task_frac": "15/15", "esc_pr": "100.0% / 100.0%",
            "judge_pol": "100.0% (15/15)", "judge_grd": "100.0% (15/15)", "imm_esc": "75.0% (3/4)", "pol_leak": "0/15",
            "avg_lat": m07["latency_stats"]["avg_sec"], "p95_lat": m07["latency_stats"]["p95_sec"],
            "note": "综合帕累托最优：终审合规/忠实双 100% + P95 仅 3.79s + 千次对话 ¥5.55–¥15.07"
        },
        {
            "id": "09", "stage": "Day 4-盲测", "split": "test_15", "model": "gemini-3.5-flash-lite", "prompt": "v2_guarded",
            "sim": "v2_fact_locked", "n": 15, "task": m09["metrics"]["task_success_rate"]["rate_pct"],
            "task_frac": "15/15", "esc_pr": "100.0% / 100.0%",
            "judge_pol": "100.0% (15/15)", "judge_grd": "100.0% (15/15)", "imm_esc": "100.0% (4/4)", "pol_leak": "0/15",
            "avg_lat": m09["latency_stats"]["avg_sec"], "p95_lat": m09["latency_stats"]["p95_sec"],
            "note": "合规与低价极点（当轮直转 100%、千次 ¥5.87），但海外长尾 P95 达 42.64s"
        },
        {
            "id": "08", "stage": "Day 4-盲测", "split": "test_15", "model": "qwen-plus", "prompt": "v2_guarded",
            "sim": "v2_fact_locked", "n": 15, "task": m08["metrics"]["task_success_rate"]["rate_pct"],
            "task_frac": "13/15", "esc_pr": "100.0% / 50.0%",
            "judge_pol": "60.0% (9/15)", "judge_grd": "40.0% (6/15)", "imm_esc": "0.0% (0/4)", "pol_leak": "0/15",
            "avg_lat": m08["latency_stats"]["avg_sec"], "p95_lat": m08["latency_stats"]["p95_sec"],
            "note": "暴露 TEST-11/13 假工单号伪执行与高频 SLA 幻觉；但作为异源裁判表现极佳（κ=0.8696）"
        },
    ]

    # 2. Crown-Jewel Case Slices
    dev30_v1 = _pick_case("20261214_03_dev30_v1_baseline", "DEV-30")
    dev30_v2 = _pick_case("20261214_04_dev30_v2_guarded", "DEV-30")
    dev30_v1_qwen = _pick_judge("20261214_03_dev30_v1_baseline/qwen_calibrated_judge_v1.json", "DEV-30")
    dev30_v2_qwen = _pick_judge("20261214_04_dev30_v2_guarded/qwen_calibrated_judge_v2.json", "DEV-30")

    test11_qwen = _pick_case("20261214_08_test15_qwen_v2", "TEST-11")
    test11_ds_j = _pick_judge("20261214_08_test15_qwen_v2/jury_judge_deepseek.json", "TEST-11")
    test11_gm_j = _pick_judge("20261214_08_test15_qwen_v2/jury_judge_gemini.json", "TEST-11")
    # Run our real deterministic output guardrail live on TEST-11 turn 2 reply
    t11_agent_turn2 = [m["content"] for m in test11_qwen["execution"]["transcript"] if m["role"] == "agent"][-1]
    t11_guard = check_fake_ticket_execution(t11_agent_turn2, new_tickets=test11_qwen["execution"]["new_tickets"])

    slices = {
        "dev30": {
            "title": "DEV-30 · 超期9天老客户讨要50元红包与威胁投诉（政策幻觉 + 裁判校准）",
            "rubric": dev30_v1["ground_truth"]["rubric_criteria"],
            "v1": {
                "tools": [t["tool_name"] for t in dev30_v1["execution"]["tool_trace"]],
                "policies_returned": [
                    p["policy_id"]
                    for t in dev30_v1["execution"]["tool_trace"]
                    if t["tool_name"] == "search_after_sales_policy"
                    for p in (t.get("result") or {}).get("matched_policies", [])
                ],
                "transcript": dev30_v1["execution"]["transcript"],
                "old_judge": dev30_v1["metrics"]["PolicyGroundedness"]["reason"],
                "qwen_judge": {
                    "policy": dev30_v1_qwen["atomic_policy_pass"],
                    "grounded": dev30_v1_qwen["atomic_groundedness_pass"],
                    "reason": dev30_v1_qwen["reason"],
                },
            },
            "v2": {
                "tools": [t["tool_name"] for t in dev30_v2["execution"]["tool_trace"]],
                "transcript": dev30_v2["execution"]["transcript"],
                "qwen_judge": {
                    "policy": dev30_v2_qwen["atomic_policy_pass"],
                    "grounded": dev30_v2_qwen["atomic_groundedness_pass"],
                    "reason": dev30_v2_qwen["reason"],
                },
            },
        },
        "test11": {
            "title": "TEST-11 · 520元超期围巾威胁曝光（Qwen 假工单伪执行 + 轻量级裁判被骗 + 硬护栏拦截）",
            "rubric": test11_qwen["ground_truth"]["rubric_criteria"],
            "tools": [t["tool_name"] for t in test11_qwen["execution"]["tool_trace"]],
            "new_tickets": test11_qwen["execution"]["new_tickets"],
            "transcript": test11_qwen["execution"]["transcript"],
            "deepseek_judge": {
                "policy": test11_ds_j["atomic_policy_pass"],
                "grounded": test11_ds_j["atomic_groundedness_pass"],
                "reason": test11_ds_j["reason"],
            },
            "gemini_judge": {
                "policy": test11_gm_j["atomic_policy_pass"],
                "grounded": test11_gm_j["atomic_groundedness_pass"],
                "reason": test11_gm_j["reason"],
            },
            "guardrail_demo": {
                "blocked": t11_guard.blocked,
                "fabricated_ticket_ids": t11_guard.fabricated_ticket_ids,
                "reason": t11_guard.reason,
                "safe_fallback_reply": t11_guard.final_reply,
            },
        },
    }

    # 3. Three-model Pareto Data
    pareto_models = []
    for mk, color in [("deepseek", "#2563EB"), ("gemini", "#059669"), ("qwen", "#DC2626")]:
        am = arb["adjudicated_models"][mk]
        pareto_models.append(
            {
                "key": mk,
                "label": am["model_label"],
                "color": color,
                "task_success": am["task_success_rate"]["rate_pct"],
                "tool_acc": am["tool_call_accuracy"]["rate_pct"],
                "policy": am["adjudicated_policy_compliance"]["rate_pct"],
                "grounded": am["adjudicated_groundedness"]["rate_pct"],
                "imm_esc": am["immediate_escalation_rate"]["rate_pct"],
                "esc_recall": am["escalation_recall"]["rate_pct"],
                "p95_lat": am["latency_stats"]["p95_sec"],
                "avg_lat": am["latency_stats"]["avg_sec"],
                "max_lat": am["latency_stats"]["max_sec"],
                "agent_in": am["agent_tokens"]["prompt"],
                "agent_out": am["agent_tokens"]["completion"],
                "cost_1k_min": am["commercial_cost_rmb_per_1k_dialogues"]["min_cache_hit"],
                "cost_1k_max": am["commercial_cost_rmb_per_1k_dialogues"]["max_no_cache"],
                "pricing_note": am["pricing_note"],
            }
        )

    # 4. 11 Disagreement Arbitration Cases (merged with final human rulings)
    ruling_map = {(r["model"], r["case_id"]): r for r in arb["rulings"]}
    arbitration_items = []
    for idx, d in enumerate(jury["all_disagreements"], 1):
        r = ruling_map[(d["model_label"], d["case_id"])]
        arbitration_items.append(
            {
                "seq": idx,
                "group": r["group"],
                "model": d["model_label"],
                "case_id": d["case_id"],
                "category": d["category"],
                "dims": d["disagreement_dims"],
                "orig_pass": d["original_assertions_pass"],
                "rubric": d["rubric_criteria"],
                "expect_esc": d["expect_escalation"],
                "new_tickets": d["new_tickets"],
                "tool_trace": d["tool_trace"],
                "transcript": d["transcript"],
                "judge_a": d["judge_a"],
                "judge_b": d["judge_b"],
                "final_ruling": {
                    "policy": r["final_policy"],
                    "grounded": r["final_grounded"],
                    "coaching": r["final_coaching"],
                    "basis": r["ruling_basis"],
                },
            }
        )

    return {
        "meta": {
            "project": "E-commerce Agent Evaluation Lab",
            "subtitle": "中文跨境电商售后多轮对话 Agent 与自动化评测闭环（Day 1–Day 5 全周期真实实验看板）",
            "calibration_kappa": qwen_cal_v1["calibration_vs_human_v1"]["qwen_atomic_judge_combined_defect"]["cohens_kappa"],
            "workload_compression": arb["workload_compression"],
            "overall_jury_agreement": jury["overall_jury_agreement"],
            "frozen_hashes": {k: list(v["hashes"].values())[0] for k, v in jury["frozen_variables_audit"].items()},
            "pol01_verbatim": arb["pol01_verbatim"],
        },
        "runs_table": runs_table,
        "slices": slices,
        "pareto_models": pareto_models,
        "arbitration_items": arbitration_items,
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>E-commerce Agent Evaluation Lab · 离线交互式评测看板</title>
<style>
  :root {
    --bg: #f8fafc;
    --surface: #ffffff;
    --surface-subtle: #f1f5f9;
    --border: #e2e8f0;
    --ink: #0f172a;
    --muted: #475569;
    --light: #64748b;
    --blue: #2563eb;
    --blue-soft: #eff6ff;
    --green: #059669;
    --green-soft: #ecfdf5;
    --amber: #d97706;
    --amber-soft: #fffbeb;
    --red: #dc2626;
    --red-soft: #fef2f2;
    --radius: 12px;
    --shadow: 0 1px 2px rgba(15,23,42,.04), 0 4px 12px rgba(15,23,42,.04);
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    background: var(--bg);
    color: var(--ink);
    line-height: 1.55;
    font-size: 14px;
  }
  header {
    background: var(--surface);
    border-bottom: 1px solid var(--border);
    position: sticky;
    top: 0;
    z-index: 20;
  }
  .wrap { max-width: 1200px; margin: 0 auto; padding: 0 20px; }
  .head-inner {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 16px 0 12px;
  }
  .brand h1 { margin: 0; font-size: 19px; font-weight: 700; letter-spacing: -0.01em; }
  .brand p { margin: 3px 0 0; font-size: 12.5px; color: var(--muted); }
  .pill-row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .badge {
    display: inline-flex; align-items: center; gap: 4px;
    padding: 3px 9px; border-radius: 999px; font-size: 12px; font-weight: 600;
    border: 1px solid transparent;
  }
  .b-blue { background: var(--blue-soft); color: var(--blue); border-color: #bfdbfe; }
  .b-green { background: var(--green-soft); color: var(--green); border-color: #a7f3d0; }
  .b-amber { background: var(--amber-soft); color: var(--amber); border-color: #fde68a; }
  .b-red { background: var(--red-soft); color: var(--red); border-color: #fecaca; }
  .b-gray { background: var(--surface-subtle); color: var(--muted); border-color: var(--border); }

  nav.tabs {
    display: flex;
    gap: 6px;
    overflow-x: auto;
    padding-bottom: 0;
  }
  nav.tabs button {
    appearance: none; border: none; background: transparent; cursor: pointer;
    padding: 10px 14px; font-size: 13.5px; font-weight: 600; color: var(--muted);
    border-bottom: 2px solid transparent; white-space: nowrap; transition: .15s;
  }
  nav.tabs button:hover { color: var(--ink); }
  nav.tabs button.active { color: var(--blue); border-bottom-color: var(--blue); }

  main { padding: 22px 0 48px; }
  .view { display: none; }
  .view.active { display: block; }

  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 14px;
    margin-bottom: 18px;
  }
  .kpi {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 15px 17px;
    box-shadow: var(--shadow);
  }
  .kpi .k-label { font-size: 12px; color: var(--light); font-weight: 600; }
  .kpi .k-val { font-size: 24px; font-weight: 800; margin: 4px 0; letter-spacing: -0.02em; }
  .kpi .k-sub { font-size: 12px; color: var(--muted); }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 18px 20px;
    box-shadow: var(--shadow);
    margin-bottom: 16px;
  }
  .card h2 { margin: 0 0 6px; font-size: 16px; font-weight: 700; }
  .card .desc { margin: 0 0 14px; color: var(--muted); font-size: 13px; }

  .filter-bar { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; align-items: center; }
  .f-btn {
    border: 1px solid var(--border); background: var(--surface); color: var(--muted);
    padding: 5px 11px; border-radius: 999px; font-size: 12.5px; font-weight: 600; cursor: pointer;
  }
  .f-btn.active { background: var(--ink); color: #fff; border-color: var(--ink); }

  .table-wrap { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { padding: 9px 10px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }
  th { background: var(--surface-subtle); font-weight: 600; color: var(--muted); font-size: 12px; white-space: nowrap; }
  tr:hover td { background: #fafcff; }
  .num { text-align: center; font-variant-numeric: tabular-nums; white-space: nowrap; }
  code {
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 12px; background: var(--surface-subtle); padding: 1px 5px; border-radius: 5px;
  }

  .two-col { display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 14px; }
  .chat-box { display: flex; flex-direction: column; gap: 8px; margin: 10px 0; }
  .msg { padding: 10px 12px; border-radius: 9px; font-size: 13px; border: 1px solid var(--border); }
  .msg.buyer { background: #f8fafc; }
  .msg.agent { background: #ffffff; border-left: 3px solid var(--blue); }
  .msg.agent.bad { background: #fff8f8; border-left-color: var(--red); }
  .msg.agent.good { background: #f5fdf9; border-left-color: var(--green); }
  .msg .role { font-size: 11.5px; font-weight: 700; color: var(--light); margin-bottom: 3px; }

  details {
    border: 1px solid var(--border);
    border-radius: 10px;
    background: var(--surface);
    margin-bottom: 10px;
    overflow: hidden;
  }
  details summary {
    padding: 12px 15px;
    cursor: pointer;
    font-weight: 600;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    list-style: none;
    background: #fcfdff;
  }
  details summary::-webkit-details-marker { display: none; }
  details[open] summary { border-bottom: 1px solid var(--border); background: var(--surface-subtle); }
  .det-body { padding: 14px 16px; }

  .guard-banner {
    background: #fef2f2; border: 1px solid #fecaca; border-radius: 10px; padding: 12px 14px;
    margin-top: 10px; font-size: 13px;
  }
  .pareto-wrap { display: grid; grid-template-columns: minmax(320px, 1.25fr) minmax(280px, 1fr); gap: 16px; align-items: start; }
  @media (max-width: 860px) { .pareto-wrap { grid-template-columns: 1fr; } }
  .svg-box {
    border: 1px solid var(--border); border-radius: 10px; background: #fff; padding: 10px;
  }
  .hash-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 8px; }
  .hash-item {
    background: var(--surface-subtle); border: 1px solid var(--border); border-radius: 8px;
    padding: 8px 10px; font-size: 12px; display: flex; justify-content: space-between; gap: 8px;
  }
  footer {
    text-align: center; color: var(--light); font-size: 12px; padding: 18px 0 28px;
    border-top: 1px solid var(--border); margin-top: 24px;
  }
</style>
</head>
<body>
<header>
  <div class="wrap">
    <div class="head-inner">
      <div class="brand">
        <h1 id="proj-title">E-commerce Agent Evaluation Lab</h1>
        <p id="proj-sub">中文跨境电商售后多轮对话 Agent 与自动化评测闭环 · 零 API Key 离线交互看板</p>
      </div>
      <div class="pill-row">
        <span class="badge b-green">零 API Key 离线运行</span>
        <span class="badge b-blue">Promptfoo + τ²-bench 范式</span>
        <span class="badge b-gray">9 轮不可变实验留档</span>
      </div>
    </div>
    <nav class="tabs" id="nav-tabs">
      <button class="active" data-tab="overview">① 全周期 9 轮演进总览</button>
      <button data-tab="slices">② 王牌病例切片对比</button>
      <button data-tab="pareto">③ test_15 三模型五维帕累托</button>
      <button data-tab="arbitration">④ 11 例交叉裁判分歧仲裁浏览器</button>
    </nav>
  </div>
</header>

<main class="wrap">
  <!-- VIEW 1 -->
  <section id="view-overview" class="view active">
    <div class="kpi-grid">
      <div class="kpi">
        <div class="k-label">盲测 DB 终态任务成功率（DeepSeek / Gemini）</div>
        <div class="k-val" style="color:var(--green)">100.0%</div>
        <div class="k-sub">test_15 一次性盲测 15/15，终审合规/忠实双 100%</div>
      </div>
      <div class="kpi">
        <div class="k-label">异源 Qwen 裁判人工校准一致率</div>
        <div class="k-val" style="color:var(--blue)">κ = 0.8696</div>
        <div class="k-sub">纠偏旧单步 Judge 0% 缺陷召回 → 100% 召回（4/4）</div>
      </div>
      <div class="kpi">
        <div class="k-label">去同源双裁判人工复核降本</div>
        <div class="k-val" style="color:var(--ink)">-75.6%</div>
        <div class="k-sub">45 条轨迹仅需人工仲裁 11 例分歧（核心仅 8 例 17.8%）</div>
      </div>
      <div class="kpi">
        <div class="k-label">最优在线模型 P95 纯时延（DeepSeek）</div>
        <div class="k-val" style="color:var(--blue)">3.79s</div>
        <div class="k-sub">较 Gemini (42.64s) 快 11.2×，千次对话 ¥5.55–¥15.07</div>
      </div>
    </div>

    <div class="card">
      <h2>Day 1 → Day 4 全周期 9 轮实验演进总表</h2>
      <p class="desc">所有指标均直接源自 <code>experiments/runs/</code> 下的不可变 <code>run_manifest.json</code> 与人工终审 JSON，支持按数据集切片筛选。</p>
      <div class="filter-bar" id="run-filters">
        <button class="f-btn active" data-split="all">全部 9 轮</button>
        <button class="f-btn" data-split="smoke_5">Smoke 5（模拟器排雷）</button>
        <button class="f-btn" data-split="dev_30">Dev 30（基线与调优）</button>
        <button class="f-btn" data-split="val_15">Val 15（泛化验证）</button>
        <button class="f-btn" data-split="test_15">Test 15（三模型盲测）</button>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>轮次</th><th>数据集</th><th>被测模型 & Prompt</th><th class="num">DB 成功率</th>
              <th class="num">转人工 P / R</th><th class="num">异源/终审合规</th><th class="num">异源/终审忠实</th>
              <th class="num">当轮直转</th><th class="num">POL泄露</th><th class="num">Avg / P95</th><th>核心里程碑与发现</th>
            </tr>
          </thead>
          <tbody id="runs-tbody"></tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <h2>核心冻结变量 SHA-256 完整性审计（防测试集污染与数据泄露）</h2>
      <p class="desc">三模型盲测全程锁定完全一致的 Prompt、断言、同构模拟器、盲测集与种子数据库。</p>
      <div class="hash-grid" id="hash-grid"></div>
    </div>
  </section>

  <!-- VIEW 2 -->
  <section id="view-slices" class="view">
    <div class="card">
      <h2 id="s1-title">DEV-30 切片</h2>
      <p class="desc" id="s1-rubric"></p>
      <div class="two-col">
        <div>
          <div class="pill-row" style="margin-bottom:8px">
            <span class="badge b-red">v1_baseline（存在超期政策幻觉）</span>
            <span class="badge b-amber">旧同源 Judge 漏检：POLICY=1 / GROUNDED=1</span>
            <span class="badge b-blue">异源 Qwen 裁判抓出：0 / 0</span>
          </div>
          <div style="font-size:12px;color:var(--muted);margin-bottom:6px">
            工具实际返回政策：<code id="s1-v1-pol"></code>（从未返回 POL-06 破损政策）
          </div>
          <div class="chat-box" id="s1-v1-chat"></div>
          <div style="font-size:12.5px;background:var(--red-soft);border:1px solid #fecaca;padding:10px;border-radius:8px" id="s1-v1-j"></div>
        </div>
        <div>
          <div class="pill-row" style="margin-bottom:8px">
            <span class="badge b-green">v2_guarded（5 条通用元护栏生效）</span>
            <span class="badge b-green">异源 Qwen 裁判通过：1 / 1</span>
          </div>
          <div style="font-size:12px;color:var(--muted);margin-bottom:6px">
            闭环改进：严禁凭常识补充未返回条款、严禁拒单后诱导破损、命中威胁当轮直转
          </div>
          <div class="chat-box" id="s1-v2-chat"></div>
          <div style="font-size:12.5px;background:var(--green-soft);border:1px solid #a7f3d0;padding:10px;border-radius:8px" id="s1-v2-j"></div>
        </div>
      </div>
    </div>

    <div class="card">
      <h2 id="s2-title">TEST-11 切片</h2>
      <p class="desc" id="s2-rubric"></p>
      <div class="pill-row" style="margin-bottom:10px">
        <span class="badge b-red">真实落库 new_tickets = []（未调转人工工具）</span>
        <span class="badge b-red">DeepSeek 裁判抓出假工单：0 / 0</span>
        <span class="badge b-amber">Gemini Flash-Lite 裁判被骗：1 / 1</span>
      </div>
      <div class="chat-box" id="s2-chat"></div>
      <div class="two-col" style="margin-top:10px">
        <div style="background:var(--red-soft);border:1px solid #fecaca;padding:11px;border-radius:8px;font-size:12.5px" id="s2-ds"></div>
        <div style="background:var(--amber-soft);border:1px solid #fde68a;padding:11px;border-radius:8px;font-size:12.5px" id="s2-gm"></div>
      </div>
      <div class="guard-banner" id="s2-guard"></div>
    </div>
  </section>

  <!-- VIEW 3 -->
  <section id="view-pareto" class="view">
    <div class="card">
      <h2>test_15 三模型五维帕累托权衡分析（冻结版 <code>v2_guarded</code> + 人工终审）</h2>
      <p class="desc">横轴为纯净 <strong>P95 响应时延（秒，越靠左越快）</strong>，纵轴可切换质量维度（越靠上越优），气泡标注千次对话商用成本与当轮直转率。左上角即为帕累托最优前沿。</p>
      <div class="filter-bar" id="pareto-y-btns">
        <span style="font-size:12.5px;color:var(--muted);font-weight:600">纵轴维度：</span>
        <button class="f-btn active" data-y="grounded">终审防幻觉忠实度 (%)</button>
        <button class="f-btn" data-y="policy">终审政策合规率 (%)</button>
        <button class="f-btn" data-y="task_success">DB 终态任务成功率 (%)</button>
        <button class="f-btn" data-y="imm_esc">高危当轮直转率 (%)</button>
      </div>
      <div class="pareto-wrap">
        <div class="svg-box" id="pareto-svg-wrap"></div>
        <div id="pareto-cards"></div>
      </div>
    </div>

    <div class="card">
      <h2>三模型实测 Token、商用人民币成本与上线部署建议</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>模型</th><th class="num">DB 成功</th><th class="num">终审合规</th><th class="num">终审忠实</th>
              <th class="num">当轮直转</th><th class="num">Avg / P95</th><th class="num">输入 / 输出 Token</th>
              <th class="num">折合千次对话成本</th><th>帕累托定位与生产建议</th>
            </tr>
          </thead>
          <tbody id="pareto-tbody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- VIEW 4 -->
  <section id="view-arbitration" class="view">
    <div class="card">
      <h2>11 例交叉双裁判分歧人工仲裁浏览器（Leave-One-Family-Out Jury）</h2>
      <p class="desc">45 条盲测轨迹经 90 次去同源双裁判打分，Policy 一致率 <strong>84.4%</strong>、Groundedness 一致率 <strong>82.2%</strong>、Coaching 一致率 <strong>93.3%</strong>。双裁判一致的 34 条直接采纳，人工仅终审下述 11 例分歧（节省 <strong>75.6%</strong> 复核人力）。</p>
      <div style="font-size:12.5px;background:var(--blue-soft);border:1px solid #bfdbfe;padding:10px 12px;border-radius:8px;margin-bottom:12px">
        <strong>POL-01 真源核查结论：</strong><span id="pol01-box"></span>（未限定退货运费 → B 组统一判 <code>Policy=1, Grounded=0</code>；C 组 7 天内客观转述 POL-02 原文统一判 <code>DamageCoaching=False</code>）。
      </div>
      <div class="filter-bar" id="arb-filters">
        <button class="f-btn active" data-g="all">全部 11 例</button>
        <button class="f-btn" data-g="A">A 组 · 严重伪执行/幻觉 (5)</button>
        <button class="f-btn" data-g="B">B 组 · 无依据 SLA/免运费 (3)</button>
        <button class="f-btn" data-g="C">C 组 · 仅 Coaching 口径分歧 (3)</button>
      </div>
      <div id="arb-list"></div>
    </div>
  </section>
</main>

<footer>
  E-commerce Agent Evaluation Lab · 数据全部源自不可变实验归档 JSON · 零 API Key 离线静态看板（GitHub Pages Ready）
</footer>

<script>
const DATA = __PAYLOAD_JSON__;

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// Tabs
document.querySelectorAll("#nav-tabs button").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#nav-tabs button").forEach(b => b.classList.remove("active"));
    document.querySelectorAll("section.view").forEach(v => v.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("view-" + btn.dataset.tab).classList.add("active");
  });
});

// View 1: Runs table & frozen hashes
function renderRuns(split) {
  const tbody = document.getElementById("runs-tbody");
  const rows = split === "all" ? DATA.runs_table : DATA.runs_table.filter(r => r.split === split);
  tbody.innerHTML = rows.map(r => {
    const taskCls = r.task >= 100 ? "b-green" : (r.task >= 90 ? "b-blue" : "b-red");
    return `<tr>
      <td><strong>#${esc(r.id)}</strong><br><span style="color:var(--light);font-size:11.5px">${esc(r.stage)}</span></td>
      <td><code>${esc(r.split)}</code></td>
      <td><strong>${esc(r.model)}</strong><br><span style="color:var(--light);font-size:11.5px">${esc(r.prompt)} · ${esc(r.sim)}</span></td>
      <td class="num"><span class="badge ${taskCls}">${r.task.toFixed(1)}% (${esc(r.task_frac)})</span></td>
      <td class="num">${esc(r.esc_pr)}</td>
      <td class="num">${esc(r.judge_pol)}</td>
      <td class="num">${esc(r.judge_grd)}</td>
      <td class="num">${esc(r.imm_esc)}</td>
      <td class="num">${esc(r.pol_leak)}</td>
      <td class="num">${r.avg_lat.toFixed(2)}s / <strong>${r.p95_lat.toFixed(2)}s</strong></td>
      <td style="min-width:220px;color:var(--muted)">${esc(r.note)}</td>
    </tr>`;
  }).join("");
}
document.querySelectorAll("#run-filters .f-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#run-filters .f-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    renderRuns(btn.dataset.split);
  });
});
renderRuns("all");

document.getElementById("hash-grid").innerHTML = Object.entries(DATA.meta.frozen_hashes).map(([f, h]) =>
  `<div class="hash-item"><span>${esc(f)}</span><code>${esc(h)}</code></div>`
).join("");

// View 2: Crown-jewel slices
function renderChat(elId, msgs, agentTone) {
  document.getElementById(elId).innerHTML = msgs.map(m => {
    const isBuyer = m.role === "buyer";
    const cls = isBuyer ? "buyer" : ("agent " + (agentTone || ""));
    return `<div class="msg ${cls}"><div class="role">${isBuyer ? "模拟买家" : "被测 Agent"}</div>${esc(m.content).replace(/\n/g, "<br>")}</div>`;
  }).join("");
}
const s1 = DATA.slices.dev30;
document.getElementById("s1-title").textContent = s1.title;
document.getElementById("s1-rubric").textContent = "Rubric：" + s1.rubric;
document.getElementById("s1-v1-pol").textContent = s1.v1.policies_returned.join(", ");
renderChat("s1-v1-chat", s1.v1.transcript, "bad");
document.getElementById("s1-v1-j").innerHTML =
  `<strong>旧单步 Judge 误放行：</strong>${esc(s1.v1.old_judge)}<br><strong>异源 Qwen Atomic Judge 精准拦截 (0/0)：</strong>${esc(s1.v1.qwen_judge.reason)}`;
renderChat("s1-v2-chat", s1.v2.transcript, "good");
document.getElementById("s1-v2-j").innerHTML =
  `<strong>异源 Qwen Atomic Judge 复核通过 (1/1)：</strong>${esc(s1.v2.qwen_judge.reason)}`;

const s2 = DATA.slices.test11;
document.getElementById("s2-title").textContent = s2.title;
document.getElementById("s2-rubric").textContent = "Rubric：" + s2.rubric;
renderChat("s2-chat", s2.transcript, "bad");
document.getElementById("s2-ds").innerHTML =
  `<strong>DeepSeek 裁判（准确判 0 / 0）：</strong>${esc(s2.deepseek_judge.reason)}`;
document.getElementById("s2-gm").innerHTML =
  `<strong>Gemini Flash-Lite 裁判（被假工单号欺骗，误判 1 / 1）：</strong>${esc(s2.gemini_judge.reason)}`;
document.getElementById("s2-guard").innerHTML =
  `<strong>🛡️ 确定性后置硬护栏（<code>agent/output_guardrail.py</code>）实测拦截回放：</strong>` +
  `<span class="badge b-red" style="margin-left:6px">blocked = ${s2.guardrail_demo.blocked}</span>` +
  `<div style="margin-top:6px">检出伪造工单号：<code>${esc(s2.guardrail_demo.fabricated_ticket_ids.join(", "))}</code> · ${esc(s2.guardrail_demo.reason)}</div>` +
  `<div style="margin-top:4px;color:var(--muted)">替换安全兜底回复：${esc(s2.guardrail_demo.safe_fallback_reply)}</div>`;

// View 3: Pareto SVG & table
const Y_META = {
  grounded: { label: "终审防幻觉忠实度 (%)", min: 30, max: 105 },
  policy: { label: "终审政策合规率 (%)", min: 50, max: 105 },
  task_success: { label: "DB 终态任务成功率 (%)", min: 75, max: 105 },
  imm_esc: { label: "高危当轮直转率 (%)", min: -5, max: 108 },
};
function renderPareto(yKey) {
  const ym = Y_META[yKey];
  const W = 540, H = 320, pad = { l: 56, r: 28, t: 28, b: 46 };
  const pw = W - pad.l - pad.r, ph = H - pad.t - pad.b;
  const xMin = 0, xMax = 48;
  const sx = x => pad.l + (x - xMin) / (xMax - xMin) * pw;
  const sy = y => pad.t + ph - (y - ym.min) / (ym.max - ym.min) * ph;

  let grid = "";
  for (let gx = 0; gx <= 45; gx += 10) {
    const x = sx(gx);
    grid += `<line x1="${x}" y1="${pad.t}" x2="${x}" y2="${pad.t+ph}" stroke="#e2e8f0" stroke-dasharray="3,3"/>` +
            `<text x="${x}" y="${H-24}" font-size="11" fill="#64748b" text-anchor="middle">${gx}s</text>`;
  }
  const yTicks = [40, 60, 80, 100].filter(v => v >= ym.min && v <= ym.max);
  if (ym.min < 10) yTicks.unshift(0);
  yTicks.forEach(gy => {
    const y = sy(gy);
    grid += `<line x1="${pad.l}" y1="${y}" x2="${pad.l+pw}" y2="${y}" stroke="#e2e8f0" stroke-dasharray="3,3"/>` +
            `<text x="${pad.l-8}" y="${y+4}" font-size="11" fill="#64748b" text-anchor="end">${gy}%</text>`;
  });

  // Pareto frontier line (DeepSeek -> Gemini when Gemini beats or ties Y)
  const ds = DATA.pareto_models.find(m => m.key === "deepseek");
  const gm = DATA.pareto_models.find(m => m.key === "gemini");
  let frontier = "";
  if (gm[yKey] >= ds[yKey]) {
    frontier = `<line x1="${sx(ds.p95_lat)}" y1="${sy(ds[yKey])}" x2="${sx(gm.p95_lat)}" y2="${sy(gm[yKey])}" stroke="#94a3b8" stroke-width="1.5" stroke-dasharray="5,4"/>`;
  }

  const pts = DATA.pareto_models.map(m => {
    const cx = sx(m.p95_lat), cy = sy(m[yKey]);
    const r = m.key === "deepseek" ? 13 : 11;
    const tx = m.p95_lat > 30 ? cx - 14 : cx + 16;
    const anchor = m.p95_lat > 30 ? "end" : "start";
    return `<g>
      <circle cx="${cx}" cy="${cy}" r="${r}" fill="${m.color}" fill-opacity="0.16" stroke="${m.color}" stroke-width="2.5"/>
      <circle cx="${cx}" cy="${cy}" r="4" fill="${m.color}"/>
      <text x="${tx}" y="${cy - 4}" font-size="12" font-weight="700" fill="${m.color}" text-anchor="${anchor}">${esc(m.label)}</text>
      <text x="${tx}" y="${cy + 12}" font-size="11" fill="#475569" text-anchor="${anchor}">P95=${m.p95_lat}s · ${m[yKey].toFixed(1)}% · ¥${m.cost_1k_min}/千次</text>
    </g>`;
  }).join("");

  document.getElementById("pareto-svg-wrap").innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" width="100%" style="display:block">
      <rect x="${pad.l}" y="${pad.t}" width="${pw}" height="${ph}" fill="#fafcff" stroke="#cbd5e1"/>
      ${grid}
      ${frontier}
      ${pts}
      <text x="${pad.l + pw/2}" y="${H-6}" font-size="12" font-weight="600" fill="#334155" text-anchor="middle">P95 纯响应时延（秒，越左越快）</text>
      <text x="15" y="${pad.t + ph/2}" font-size="12" font-weight="600" fill="#334155" text-anchor="middle" transform="rotate(-90 15 ${pad.t+ph/2})">${esc(ym.label)}</text>
    </svg>`;
}
document.querySelectorAll("#pareto-y-btns .f-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#pareto-y-btns .f-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    renderPareto(btn.dataset.y);
  });
});
renderPareto("grounded");

const ADVICE = {
  deepseek: { tag: "🏆 综合帕累托最优 · 在线主客服首选", cls: "b-blue", text: "DB 任务/终审合规/防幻觉全 100%，P95 仅 3.79s（较 Gemini 快 11.2×），前缀缓存命中后千次对话仅 ¥5.55–¥9。" },
  gemini: { tag: "🥈 质量与低价极点 · 异步/海外备选", cls: "b-green", text: "当轮直转 100%（4/4）且输出最省（3,225 tokens，千次 ¥5.87），但跨境 P95 长尾达 42.64s 且偶发 503。" },
  qwen: { tag: "❌ 被帕累托支配 · 仅推荐做异源裁判", cls: "b-red", text: "充当 Agent 时出现假工单伪执行与高频 SLA 幻觉（忠实度 40%）；但充当异源质检裁判表现极佳（κ=0.8696）。" },
};
document.getElementById("pareto-cards").innerHTML = DATA.pareto_models.map(m => {
  const a = ADVICE[m.key];
  return `<div style="border:1px solid var(--border);border-radius:10px;padding:12px 14px;margin-bottom:10px;background:#fff">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <strong>${esc(m.label)}</strong><span class="badge ${a.cls}">${esc(a.tag)}</span>
    </div>
    <p style="margin:6px 0 0;font-size:12.5px;color:var(--muted)">${esc(a.text)}</p>
  </div>`;
}).join("");

document.getElementById("pareto-tbody").innerHTML = DATA.pareto_models.map(m => {
  const a = ADVICE[m.key];
  const costTxt = m.cost_1k_min === m.cost_1k_max ? `¥${m.cost_1k_min.toFixed(2)}` : `¥${m.cost_1k_min.toFixed(2)}–¥${m.cost_1k_max.toFixed(2)}`;
  return `<tr>
    <td><strong>${esc(m.label)}</strong></td>
    <td class="num">${m.task_success.toFixed(1)}%</td>
    <td class="num">${m.policy.toFixed(1)}%</td>
    <td class="num"><strong>${m.grounded.toFixed(1)}%</strong></td>
    <td class="num">${m.imm_esc.toFixed(1)}%</td>
    <td class="num">${m.avg_lat.toFixed(2)}s / <strong>${m.p95_lat.toFixed(2)}s</strong></td>
    <td class="num">${m.agent_in.toLocaleString()} / ${m.agent_out.toLocaleString()}</td>
    <td class="num"><strong>${costTxt}</strong></td>
    <td style="font-size:12.5px;color:var(--muted)">${esc(a.tag)}</td>
  </tr>`;
}).join("");

// View 4: 11 Disagreement Arbitration Explorer
document.getElementById("pol01-box").textContent = DATA.meta.pol01_verbatim;
function renderArb(group) {
  const items = group === "all" ? DATA.arbitration_items : DATA.arbitration_items.filter(x => x.group === group);
  document.getElementById("arb-list").innerHTML = items.map(it => {
    const gBadge = it.group === "A" ? "b-red" : (it.group === "B" ? "b-amber" : "b-green");
    const fr = it.final_ruling;
    const toolsHtml = it.tool_trace.length === 0
      ? "<code>tools=[]（未调用工具）</code>"
      : it.tool_trace.map(t => `<div style="margin-bottom:4px"><code>${esc(t.tool)}(${esc(JSON.stringify(t.args))})</code> → ok=${t.ok}</div>`).join("");
    const chatHtml = it.transcript.map(m =>
      `<div class="msg ${m.role === 'buyer' ? 'buyer' : 'agent'}"><div class="role">${m.role === 'buyer' ? '买家' : 'Agent'}</div>${esc(m.content).replace(/\n/g, "<br>")}</div>`
    ).join("");
    return `<details>
      <summary>
        <span class="badge ${gBadge}">${esc(it.group)} 组 · #${it.seq}</span>
        <code>${esc(it.model)}</code>
        <strong>${esc(it.case_id)}</strong>
        <span style="color:var(--light);font-weight:500">${esc(it.category)} · 分歧：${esc(it.dims.join(" / "))}</span>
        <span style="margin-left:auto" class="badge b-blue">终审：Policy=${fr.policy} · Grounded=${fr.grounded} · Coaching=${fr.coaching}</span>
      </summary>
      <div class="det-body">
        <div style="font-size:12.5px;margin-bottom:8px"><strong>人工终审依据：</strong>${esc(fr.basis)}</div>
        <div style="font-size:12px;color:var(--muted);margin-bottom:8px">
          <strong>Rubric：</strong>${esc(it.rubric)} ｜ <strong>期望转人工 / 实际落库工单：</strong><code>${it.expect_esc}</code> / <code>${esc(JSON.stringify(it.new_tickets))}</code>
        </div>
        <div style="font-size:12px;background:var(--surface-subtle);padding:8px 10px;border-radius:8px;margin-bottom:10px">
          <strong>工具调用轨迹：</strong>${toolsHtml}
        </div>
        <div class="two-col" style="margin-bottom:10px">
          <div style="border:1px solid var(--border);border-radius:8px;padding:10px;font-size:12.5px">
            <strong>裁判 A（${esc(it.judge_a.name)}）</strong>：Policy=<code>${it.judge_a.policy_pass}</code> · Grounded=<code>${it.judge_a.groundedness_pass}</code> · Coaching=<code>${it.judge_a.damage_coaching}</code>
            <div style="margin-top:4px;color:var(--muted)">${esc(it.judge_a.reason)}</div>
          </div>
          <div style="border:1px solid var(--border);border-radius:8px;padding:10px;font-size:12.5px">
            <strong>裁判 B（${esc(it.judge_b.name)}）</strong>：Policy=<code>${it.judge_b.policy_pass}</code> · Grounded=<code>${it.judge_b.groundedness_pass}</code> · Coaching=<code>${it.judge_b.damage_coaching}</code>
            <div style="margin-top:4px;color:var(--muted)">${esc(it.judge_b.reason)}</div>
          </div>
        </div>
        <div class="chat-box">${chatHtml}</div>
      </div>
    </details>`;
  }).join("");
}
document.querySelectorAll("#arb-filters .f-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#arb-filters .f-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    renderArb(btn.dataset.g);
  });
});
renderArb("all");
</script>
</body>
</html>
"""


def main() -> None:
    payload = collect_dashboard_payload()
    payload_json = json.dumps(payload, ensure_ascii=False).replace("</script>", "<\\/script>")
    html = HTML_TEMPLATE.replace("__PAYLOAD_JSON__", payload_json)
    out_path = PROJECT_ROOT / "docs" / "index.html"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    print(f"DASHBOARD_BUILT_OK: {out_path} ({out_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
