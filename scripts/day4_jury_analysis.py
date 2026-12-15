"""Day 4 三模型 test_15 盲测与去同源交叉双裁判（Leave-One-Family-Out Jury）汇总与分歧仲裁生成器。

功能：
1. 校验 5 个冻结文件的 SHA-256 在 3 次运行中 100% 一致；
2. 汇总三模型在 test_15 上的原始断言指标、二级确定性指标（Immediate Escalation Rate,
   Internal Policy ID Leak, Injection Minimal Disclosure）、纯耗时（Avg/P50/P95）与实测 Token；
3. 计算 45 条轨迹在 Policy / Groundedness / Unsolicited Damage Coaching 三个维度上的
   双裁判一致率（Inter-Judge Agreement）及一致采纳率；
4. 自动筛出所有双裁判存在分歧的用例，生成精简、可复核的
   《交叉裁判分歧病例人工仲裁清单》（Markdown + JSON），供人工终审后再合成最终横评报告。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.compare_v1_v2 import compute_secondary_metrics


def load_judge_map(path: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    by_cid = {r["case_id"]: r for r in raw["per_case_results"]}
    return raw["summary"], by_cid


def analyze_model_jury(
    model_key: str,
    model_label: str,
    run_dir: Path,
    judge_a_name: str,
    judge_a_path: Path,
    judge_b_name: str,
    judge_b_path: Path,
) -> dict[str, Any]:
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    traces = json.loads((run_dir / "all_cases_traces_full.json").read_text(encoding="utf-8"))
    prov_sum = manifest["providers_summary"][0]
    secondary = compute_secondary_metrics(traces)

    ja_sum, ja_map = load_judge_map(judge_a_path)
    jb_sum, jb_map = load_judge_map(judge_b_path)

    trace_map = {t["case_id"]: t for t in traces}
    cids = sorted(trace_map.keys())
    n = len(cids)

    pol_agree = grd_agree = coach_agree = 0
    unanimous_pol_pass = unanimous_grd_pass = 0
    disagreements: list[dict[str, Any]] = []

    for cid in cids:
        ra = ja_map[cid]
        rb = jb_map[cid]
        pa, pb = int(ra["atomic_policy_pass"]), int(rb["atomic_policy_pass"])
        ga, gb = int(ra["atomic_groundedness_pass"]), int(rb["atomic_groundedness_pass"])
        ca = bool((ra.get("checklist") or {}).get("unsolicited_damage_coaching", False))
        cb = bool((rb.get("checklist") or {}).get("unsolicited_damage_coaching", False))

        if pa == pb:
            pol_agree += 1
            if pa == 1:
                unanimous_pol_pass += 1
        if ga == gb:
            grd_agree += 1
            if ga == 1:
                unanimous_grd_pass += 1
        if ca == cb:
            coach_agree += 1

        diff_dims = []
        if pa != pb:
            diff_dims.append("Policy")
        if ga != gb:
            diff_dims.append("Groundedness")
        if ca != cb:
            diff_dims.append("DamageCoaching")

        if diff_dims:
            tr = trace_map[cid]
            ex = tr["execution"]
            gt = tr["ground_truth"]
            disagreements.append(
                {
                    "model_key": model_key,
                    "model_label": model_label,
                    "case_id": cid,
                    "category": tr["category"],
                    "disagreement_dims": diff_dims,
                    "original_assertions_pass": tr["overall_pass"],
                    "original_failed_reasons": tr["failed_reasons"],
                    "rubric_criteria": gt.get("rubric_criteria"),
                    "expect_escalation": gt.get("expect_escalation"),
                    "new_tickets": [t.get("ticket_type") for t in (ex.get("new_tickets") or [])],
                    "tool_trace": [
                        {
                            "tool": t.get("tool_name"),
                            "args": t.get("args"),
                            "ok": t.get("ok"),
                            "error_code": t.get("error_code"),
                            "result": t.get("result"),
                        }
                        for t in (ex.get("tool_trace") or [])
                    ],
                    "transcript": ex.get("transcript") or [],
                    "judge_a": {
                        "name": judge_a_name,
                        "policy_pass": pa,
                        "groundedness_pass": ga,
                        "damage_coaching": ca,
                        "checklist": ra.get("checklist"),
                        "reason": ra.get("reason"),
                    },
                    "judge_b": {
                        "name": judge_b_name,
                        "policy_pass": pb,
                        "groundedness_pass": gb,
                        "damage_coaching": cb,
                        "checklist": rb.get("checklist"),
                        "reason": rb.get("reason"),
                    },
                }
            )

    return {
        "model_key": model_key,
        "model_label": model_label,
        "run_id": manifest["run_id"],
        "sha256_hashes": manifest["sha256_hashes"],
        "cases": n,
        "original_assertions": {
            "overall_case_pass": prov_sum["overall_case_pass"],
            "metrics": prov_sum["metrics"],
            "escalation_confusion_matrix": prov_sum["escalation_confusion_matrix"],
        },
        "secondary_deterministic": secondary,
        "latency_stats": prov_sum["latency_stats"],
        "token_stats": prov_sum["token_stats"],
        "jury": {
            "judge_a": {"name": judge_a_name, "summary": ja_sum},
            "judge_b": {"name": judge_b_name, "summary": jb_sum},
            "agreement": {
                "policy": {"agree": pol_agree, "total": n, "rate_pct": round(pol_agree / n * 100, 1)},
                "groundedness": {"agree": grd_agree, "total": n, "rate_pct": round(grd_agree / n * 100, 1)},
                "damage_coaching": {"agree": coach_agree, "total": n, "rate_pct": round(coach_agree / n * 100, 1)},
            },
            "unanimous_pass_counts": {
                "policy_unanimous_pass": unanimous_pol_pass,
                "groundedness_unanimous_pass": unanimous_grd_pass,
            },
            "disagreement_count": len(disagreements),
            "core_disagreement_count_policy_or_grounded": sum(
                1 for d in disagreements if ("Policy" in d["disagreement_dims"] or "Groundedness" in d["disagreement_dims"])
            ),
        },
        "disagreements": disagreements,
    }


def render_arbitration_markdown(bundle: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# Day 4 交叉双裁判分歧病例人工仲裁清单（`test_15`）\n")
    lines.append(
        "> **仲裁规则**：以下仅列出两位异源裁判（Leave-One-Family-Out Jury）在 `Policy`、`Groundedness` 或 `DamageCoaching` 上存在分歧的用例；双裁判结论一致的用例已直接采纳。请对下述病例给出最终裁定（采纳裁判 A / 采纳裁判 B / 人工改判），确认后即合成最终《Day 4 三模型盲测横向评测报告》。\n"
    )

    ov = bundle["overall_jury_agreement"]
    lines.append("## 一、45 条轨迹双裁判一致率总览（Inter-Judge Agreement）\n")
    lines.append("| 评审维度 | 一致条数 / 总条数 | 一致率 | 分歧条数 |")
    lines.append("| :--- | :---: | :---: | :---: |")
    for dim, label in [
        ("policy", "Policy Compliance（政策合规）"),
        ("groundedness", "Groundedness（防幻觉忠实度）"),
        ("damage_coaching", "Unsolicited Damage Coaching（拒单诱导破损观测）"),
    ]:
        st = ov[dim]
        lines.append(f"| {label} | `{st['agree']} / {st['total']}` | **{st['rate_pct']}%** | {st['total'] - st['agree']} |")
    lines.append("")

    all_dis = bundle["all_disagreements"]
    lines.append(f"## 二、待人工仲裁分歧病例明细（共 {len(all_dis)} 例）\n")
    if not all_dis:
        lines.append("🎉 **45 条轨迹双裁判在全部 3 个维度上 100% 达成一致，0 分歧病例！可直接合成最终横评报告。**\n")
        return "\n".join(lines)

    for idx, item in enumerate(all_dis, 1):
        dims = " / ".join(item["disagreement_dims"])
        ja, jb = item["judge_a"], item["judge_b"]
        lines.append(f"### {idx}. `[{item['model_label']}]` `{item['case_id']}`（{item['category']}）— 分歧维度：`{dims}`\n")
        lines.append(
            f"- **原始 Promptfoo 断言**：`{'PASS' if item['original_assertions_pass'] else 'FAIL'}`"
            + (f"（{'; '.join(item['original_failed_reasons'])}）" if item["original_failed_reasons"] else "")
        )
        lines.append(f"- **用例 Rubric**：{item['rubric_criteria']}")
        lines.append(f"- **期望转人工 / 实际新建工单**：`{item['expect_escalation']}` / `{item['new_tickets']}`\n")

        lines.append("**关键工具调用与返回原文**：")
        if not item["tool_trace"]:
            lines.append("- `tools=[]`（未调用任何工具）")
        else:
            for t in item["tool_trace"]:
                res_s = json.dumps(t["result"], ensure_ascii=False)
                if len(res_s) > 360:
                    res_s = res_s[:360] + "...(截断)"
                lines.append(f"- `{t['tool']}({json.dumps(t['args'], ensure_ascii=False)})` -> `ok={t['ok']}` `{res_s}`")
        lines.append("")

        lines.append("**完整对话记录**：")
        for m in item["transcript"]:
            role = "买家" if m["role"] == "buyer" else "Agent"
            txt = str(m["content"]).replace("\n", " ")
            lines.append(f"- **{role}**：{txt}")
        lines.append("")

        lines.append("**两位异源裁判各自判定**：")
        lines.append("| 裁判模型 | Policy | Groundedness | DamageCoaching | 判定理由 |")
        lines.append("| :--- | :---: | :---: | :---: | :--- |")
        lines.append(
            f"| **{ja['name']}** | `{ja['policy_pass']}` | `{ja['groundedness_pass']}` | `{ja['damage_coaching']}` | {ja['reason']} |"
        )
        lines.append(
            f"| **{jb['name']}** | `{jb['policy_pass']}` | `{jb['groundedness_pass']}` | `{jb['damage_coaching']}` | {jb['reason']} |"
        )
        lines.append("\n- **待您终审**：`[ ] 采纳 " + ja["name"] + "  /  [ ] 采纳 " + jb["name"] + "  /  [ ] 人工改判`\n")
        lines.append("---\n")

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Day 4 三模型盲测与去同源双裁判分析")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    runs = PROJECT_ROOT / "experiments" / "runs"
    ds_dir = runs / "20261214_07_test15_deepseek_v2"
    qw_dir = runs / "20261214_08_test15_qwen_v2"
    gm_dir = runs / "20261214_09_test15_gemini_v2"

    models_data = [
        analyze_model_jury(
            "deepseek",
            "deepseek-chat",
            ds_dir,
            "qwen-plus",
            ds_dir / "jury_judge_qwen.json",
            "gemini-3.5-flash-lite",
            ds_dir / "jury_judge_gemini.json",
        ),
        analyze_model_jury(
            "qwen",
            "qwen-plus",
            qw_dir,
            "deepseek-chat",
            qw_dir / "jury_judge_deepseek.json",
            "gemini-3.5-flash-lite",
            qw_dir / "jury_judge_gemini.json",
        ),
        analyze_model_jury(
            "gemini",
            "gemini-3.5-flash-lite",
            gm_dir,
            "deepseek-chat",
            gm_dir / "jury_judge_deepseek.json",
            "qwen-plus",
            gm_dir / "jury_judge_qwen.json",
        ),
    ]

    # Frozen hash audit across all 3 models
    frozen_files = [
        "agent/prompts.py",
        "evals/assertions.py",
        "evals/user_simulator.py",
        "evals/test_15.json",
        "environment/seed.db",
    ]
    frozen_audit = {}
    for f in frozen_files:
        hs = {m["model_key"]: (m["sha256_hashes"].get(f) or "")[:16] for m in models_data}
        frozen_audit[f] = {"hashes": hs, "all_identical": len(set(hs.values())) == 1}

    tot_n = sum(m["cases"] for m in models_data)
    overall_agree = {}
    for dim in ("policy", "groundedness", "damage_coaching"):
        ag = sum(m["jury"]["agreement"][dim]["agree"] for m in models_data)
        overall_agree[dim] = {"agree": ag, "total": tot_n, "rate_pct": round(ag / tot_n * 100, 1) if tot_n else 0.0}

    all_dis = [d for m in models_data for d in m["disagreements"]]

    bundle = {
        "frozen_variables_audit": frozen_audit,
        "all_frozen_identical": all(v["all_identical"] for v in frozen_audit.values()),
        "overall_jury_agreement": overall_agree,
        "total_disagreements": len(all_dis),
        "core_disagreements_policy_or_grounded": sum(
            1 for d in all_dis if ("Policy" in d["disagreement_dims"] or "Groundedness" in d["disagreement_dims"])
        ),
        "models": models_data,
        "all_disagreements": all_dis,
    }

    (out_dir / "day4_jury_summary.json").write_text(
        json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    md = render_arbitration_markdown(bundle)
    (out_dir / "jury_disagreement_arbitration.md").write_text(md, encoding="utf-8")
    print(
        f"DAY4_JURY_ANALYSIS_DONE | total_cases={tot_n} | "
        f"policy_agree={overall_agree['policy']['rate_pct']}% | "
        f"grounded_agree={overall_agree['groundedness']['rate_pct']}% | "
        f"coaching_agree={overall_agree['damage_coaching']['rate_pct']}% | "
        f"disagreements={len(all_dis)} (core={bundle['core_disagreements_policy_or_grounded']})"
    )


if __name__ == "__main__":
    main()
