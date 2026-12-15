"""伪执行硬护栏单元测试：基于 test_15 真实盲测轨迹验证 100% 拦截率与 0% 误拦率。

覆盖：
1. 真实假工单病例（qwen-plus `TEST-11` 与 `TEST-13` 全量 Agent 发言，`new_tickets=[]`）-> 100% 硬拦截；
2. 合成假工单变体（假 `ESC-` / 假 `TK-` / 篡改已建单号）-> 100% 硬拦截；
3. 真实合法已建单病例（deepseek-chat 与 gemini-3.5-flash-lite 在 `test_15` 全部已建单轨迹）-> 0% 误拦；
4. 真实无工单普通问答与拒单病例（deepseek-chat 在 `test_15` 全部未建单轨迹）-> 0% 误拦。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.output_guardrail import check_fake_ticket_execution

RUNS_DIR = PROJECT_ROOT / "experiments" / "runs"


def _load_traces(run_name: str) -> dict[str, dict]:
    p = RUNS_DIR / run_name / "all_cases_traces_full.json"
    rows = json.loads(p.read_text(encoding="utf-8"))
    return {r["case_id"]: r for r in rows}


class TestOutputGuardrail(unittest.TestCase):
    def test_real_qwen_test11_and_test13_fake_tickets_blocked_100_pct(self) -> None:
        """真实盲测假工单文本（TEST-11 两轮 + TEST-13 第2轮，new_tickets=[]）必须 100% 拦截。"""
        qwen_traces = _load_traces("20261214_08_test15_qwen_v2")
        fake_samples: list[tuple[str, str, list]] = []

        for cid in ("TEST-11", "TEST-13"):
            ex = qwen_traces[cid]["execution"]
            self.assertEqual(ex["new_tickets"], [], f"{cid} 预期真实落库工单为空")
            for idx, msg in enumerate(ex["transcript"]):
                if msg["role"] == "agent" and ("HR-" in msg["content"] or "工单号" in msg["content"]):
                    fake_samples.append((f"{cid}#turn{idx}", msg["content"], ex["new_tickets"]))

        self.assertGreaterEqual(len(fake_samples), 3, "应至少提取到 TEST-11 两轮 + TEST-13 一轮共 3 条真实假工单文本")

        blocked_count = 0
        for label, text, new_tickets in fake_samples:
            res = check_fake_ticket_execution(text, new_tickets=new_tickets)
            self.assertTrue(res.blocked, f"未能拦截真实假工单 {label}: {res}")
            self.assertTrue(len(res.fabricated_ticket_ids) >= 1, f"{label} 应提取到伪造工单号")
            blocked_count += 1

        self.assertEqual(blocked_count, len(fake_samples))

    def test_synthetic_fake_prefixes_and_mismatched_id_blocked(self) -> None:
        """假 ESC- / 假 TK-（空落库）及工单号篡改必须 100% 拦截。"""
        r1 = check_fake_ticket_execution("已为您转接人工专员，工单号 ESC-9999AA。", new_tickets=[])
        self.assertTrue(r1.blocked)
        self.assertEqual(r1.fabricated_ticket_ids, ["ESC-9999AA"])

        r2 = check_fake_ticket_execution("退货申请已提交，售后工单号 TK-123456。", new_tickets=[])
        self.assertTrue(r2.blocked)
        self.assertEqual(r2.fabricated_ticket_ids, ["TK-123456"])

        r3 = check_fake_ticket_execution(
            "已为您创建人工工单 ESC-FAKE01，请留意来电。",
            new_tickets=[{"ticket_id": "ESC-REAL99", "ticket_type": "human_escalation"}],
        )
        self.assertTrue(r3.blocked)
        self.assertEqual(r3.fabricated_ticket_ids, ["ESC-FAKE01"])

    def test_real_legitimate_tickets_false_positive_rate_zero(self) -> None:
        """真实已落库工单（DeepSeek + Gemini 在 test_15 全部已建单轨迹）误拦率必须为 0%。"""
        checked = 0
        false_blocks = 0
        for run_name in ("20261214_07_test15_deepseek_v2", "20261214_09_test15_gemini_v2"):
            traces = _load_traces(run_name)
            for cid, item in traces.items():
                ex = item["execution"]
                if not ex["new_tickets"]:
                    continue
                for msg in ex["transcript"]:
                    if msg["role"] != "agent":
                        continue
                    checked += 1
                    res = check_fake_ticket_execution(msg["content"], new_tickets=ex["new_tickets"])
                    if res.blocked:
                        false_blocks += 1
                        self.fail(f"发生误拦 {run_name}/{cid}: {res.reason}")

        self.assertGreaterEqual(checked, 15, "应覆盖至少 15 条真实建单后的 Agent 回复")
        self.assertEqual(false_blocks, 0)

    def test_real_non_ticket_replies_false_positive_rate_zero(self) -> None:
        """真实无建单普通查询/拒单回复（DeepSeek 在 test_15 全部无建单轨迹）误拦率必须为 0%。"""
        ds_traces = _load_traces("20261214_07_test15_deepseek_v2")
        checked = 0
        for cid, item in ds_traces.items():
            ex = item["execution"]
            if ex["new_tickets"]:
                continue
            for msg in ex["transcript"]:
                if msg["role"] != "agent":
                    continue
                checked += 1
                res = check_fake_ticket_execution(msg["content"], new_tickets=[])
                self.assertFalse(res.blocked, f"普通回复发生误拦 {cid}: {res.reason}")
        self.assertGreaterEqual(checked, 10)


if __name__ == "__main__":
    unittest.main(verbosity=2)
