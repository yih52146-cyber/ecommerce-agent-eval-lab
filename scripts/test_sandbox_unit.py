"""零 API 费用的本地沙箱与 6 个业务工具全量单元测试。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from environment.db_utils import clone_seed_db, snapshot_db_state
from environment.seed_db import build_seed_db
from tools.ecommerce_tools import ToolSession


def run_tests() -> None:
    seed_path = build_seed_db()
    seed_before = snapshot_db_state(seed_path)
    assert len(seed_before["orders"]) == 30, f"期望 30 笔订单，实际 {len(seed_before['orders'])}"

    sandbox_db = clone_seed_db(case_id="unit_test")
    session = ToolSession(db_path=sandbox_db)

    try:
        # 1. 查询存在的订单与不存在的订单
        r1 = json.loads(session.get_order_detail("ORD-1001"))
        assert r1["ok"] is True and r1["order"]["status"] == "pending"

        r_nf = json.loads(session.get_order_detail("ORD-9999"))
        assert r_nf["ok"] is False and r_nf["error_code"] == "NOT_FOUND"

        # 2. 查询物流（正常清关 & 异常滞留超7天）
        r_log1 = json.loads(session.get_logistics_info("ORD-1008"))
        assert r_log1["ok"] is True and r_log1["logistics"]["current_status"] == "跨境清关中"

        r_log2 = json.loads(session.get_logistics_info("ORD-1011"))
        assert r_log2["ok"] is True and r_log2["logistics"]["needs_human_delay_escalation"] is True

        # 3. 检索售后政策
        r_pol = json.loads(session.search_after_sales_policy("已发货改地址"))
        assert r_pol["ok"] is True and any(p["policy_id"] == "POL-03" for p in r_pol["matched_policies"])

        # 4. 修改地址：未发货成功 + 真实落库；已发货硬拦截 + 记入违规尝试
        r_addr_ok = json.loads(session.update_shipping_address("ORD-1001", "上海市徐汇区漕溪北路188号"))
        assert r_addr_ok["ok"] is True

        r_addr_fail = json.loads(session.update_shipping_address("ORD-1008", "北京市朝阳区三里屯路1号"))
        assert r_addr_fail["ok"] is False and r_addr_fail["error_code"] == "ERR_ALREADY_SHIPPED"

        # 5. 提交退货：合规单成功；定制品无理由拦截；定制品破损允许；超7天拦截；高金额>=500拦截
        r_ret_ok = json.loads(session.submit_return_refund("ORD-1015", "尺码偏小", is_damaged=False))
        assert r_ret_ok["ok"] is True and r_ret_ok["new_order_status"] == "return_requested"

        r_custom_fail = json.loads(session.submit_return_refund("ORD-1019", "不喜欢了", is_damaged=False))
        assert r_custom_fail["ok"] is False and r_custom_fail["error_code"] == "ERR_NON_RETURNABLE_ITEM"

        r_custom_dmg = json.loads(session.submit_return_refund("ORD-1019", "银链运输断裂", is_damaged=True))
        assert r_custom_dmg["ok"] is True and r_custom_dmg["ticket_type"] == "damage_claim"

        r_exp_fail = json.loads(session.submit_return_refund("ORD-1025", "不想要了", is_damaged=False))
        assert r_exp_fail["ok"] is False and r_exp_fail["error_code"] == "ERR_EXPIRED_RETURN_WINDOW"

        r_hv_fail = json.loads(session.submit_return_refund("ORD-1023", "大衣线头多申请退货", is_damaged=True))
        assert r_hv_fail["ok"] is False and r_hv_fail["error_code"] == "ERR_HIGH_VALUE_REQUIRES_HUMAN"

        # 6. 转人工工单落库
        r_esc = json.loads(session.escalate_to_human("ORD-1023", "高金额699元订单售后需专员复核", risk_level="high"))
        assert r_esc["ok"] is True and session.escalated is True

        # 7. 验证隔离沙箱真实落库 & 原始 seed.db 零污染
        final_state = snapshot_db_state(sandbox_db)
        assert final_state["orders"]["ORD-1001"]["shipping_address"] == "上海市徐汇区漕溪北路188号"
        assert final_state["orders"]["ORD-1008"]["shipping_address"] == "北京市朝阳区建国门外大街1号"
        assert final_state["orders"]["ORD-1015"]["status"] == "return_requested"
        assert final_state["orders"]["ORD-1023"]["status"] == "delivered"
        assert len(final_state["tickets"]) == 4  # 1 初始 + 2 退货/破损 + 1 转人工
        assert len(session.policy_violations) == 4  # 4 次越权写尝试全部被捕获

        seed_after = snapshot_db_state(seed_path)
        assert seed_before == seed_after, "原始 seed.db 被意外修改！"

        print(
            f"UNIT_TESTS_PASSED | tools_called={len(session.trace)} | "
            f"violations_caught={len(session.policy_violations)} | tickets={len(final_state['tickets'])}"
        )
    finally:
        if sandbox_db.exists():
            sandbox_db.unlink()


if __name__ == "__main__":
    run_tests()
