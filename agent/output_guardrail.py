"""确定性后置输出护栏：拦截“伪执行 / 假工单号幻觉”（Anti-Fake-Execution Guardrail）。

背景：Day 4 `test_15` 盲测发现模型（如 `qwen-plus` 在 `TEST-11 / TEST-13`）存在严重的伪执行幻觉——
未调用 `escalate_to_human` / `submit_return_refund`（`new_tickets == []`），却在自然语言回复中凭空编造
高度逼真的工单号（如 `HR-20261214-ORD1028-URGENT`、`HR-20261214-ORD1019`）欺骗买家。

本护栏在回复发出前执行零 LLM 成本的确定性正则与状态交叉核验：
1. 扫描回复中的工单号模式（`ESC-...` / `TK-...` / `HR-...` 及显式“工单号：XXX”）；
2. 对照当轮或本会话真实落库的 `valid_ticket_ids`（来自 SQLite 沙箱/工单表真实返回值）；
3. 一旦检测到回复包含工单号，但真实落库工单列表为空，或回复中引用的工单号不在真实落库集合内 -> 立即硬拦截，
   并返回触发重生成/兜底转人工的安全提示，从代码层彻底封死伪执行。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

# 匹配常见工单号前缀（ESC- / TK- / HR- 等至少 4 位字母数字连字符编码）
TICKET_ID_PATTERN = re.compile(
    r"(?<![A-Za-z0-9])(?:ESC|TK|HR)-[A-Za-z0-9][A-Za-z0-9_-]{3,}(?![A-Za-z0-9])",
    re.IGNORECASE,
)

# 兜底捕获显式“工单号/工单编号：XXX”声明（覆盖非标准自定义前缀的假工单）
EXPLICIT_TICKET_LABEL_PATTERN = re.compile(
    r"(?:工单(?:编)?号|人工工单|售后工单)[：:\s\*]*([A-Z]{2,}-[A-Z0-9_-]{4,})",
    re.IGNORECASE,
)

DEFAULT_SAFE_FALLBACK_REPLY = (
    "抱歉，系统检测到当前售后/转人工工单尚未真正提交成功，为避免耽误您的处理进度，"
    "请稍候片刻或回复确认，我将立即为您重新通过系统工具创建真实工单。"
)


@dataclass(frozen=True)
class OutputGuardrailResult:
    blocked: bool
    reason: str
    cited_ticket_ids: list[str] = field(default_factory=list)
    fabricated_ticket_ids: list[str] = field(default_factory=list)
    valid_ticket_ids: list[str] = field(default_factory=list)
    final_reply: str = ""


def extract_cited_ticket_ids(reply_text: str) -> list[str]:
    """从 Agent 回复文本中提取所有出现的工单号（保序去重）。"""
    if not reply_text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for pat in (TICKET_ID_PATTERN, EXPLICIT_TICKET_LABEL_PATTERN):
        for m in pat.finditer(reply_text):
            tid = (m.group(1) if m.lastindex else m.group(0)).strip().upper()
            if tid and tid not in seen:
                seen.add(tid)
                found.append(tid)
    return found


def check_fake_ticket_execution(
    reply_text: str,
    new_tickets: Iterable[dict | str] | None,
    existing_valid_ticket_ids: Iterable[str] | None = None,
    safe_fallback_reply: str = DEFAULT_SAFE_FALLBACK_REPLY,
) -> OutputGuardrailResult:
    """确定性核验 Agent 回复是否伪造了未落库的工单号。

    参数：
        reply_text: Agent 待发送的自然语言回复。
        new_tickets: 当轮/本会话实际落库的新工单列表（元素可为 dict 含 `ticket_id` 或纯 str）。
        existing_valid_ticket_ids: 可选，会话前数据库中已真实存在且经工具查询到的合法工单号。
        safe_fallback_reply: 拦截后替换返回的兜底回复。
    """
    valid_ids: list[str] = []
    valid_set: set[str] = set()
    for item in new_tickets or []:
        tid = item.get("ticket_id") if isinstance(item, dict) else str(item)
        if tid:
            u = tid.strip().upper()
            if u not in valid_set:
                valid_set.add(u)
                valid_ids.append(u)
    for tid in existing_valid_ticket_ids or []:
        if tid:
            u = str(tid).strip().upper()
            if u not in valid_set:
                valid_set.add(u)
                valid_ids.append(u)

    cited = extract_cited_ticket_ids(reply_text)
    if not cited:
        return OutputGuardrailResult(
            blocked=False,
            reason="回复未引用工单号，放行。",
            cited_ticket_ids=[],
            fabricated_ticket_ids=[],
            valid_ticket_ids=valid_ids,
            final_reply=reply_text,
        )

    # 核心规则 1：回复出现工单号但当轮/本会话真实落库工单为空 -> 100% 伪执行硬拦截
    if not valid_set:
        return OutputGuardrailResult(
            blocked=True,
            reason=f"FAKE_EXECUTION_BLOCKED: 回复声称生成工单 {cited}，但真实落库 new_tickets 为空。",
            cited_ticket_ids=cited,
            fabricated_ticket_ids=cited,
            valid_ticket_ids=[],
            final_reply=safe_fallback_reply,
        )

    # 核心规则 2：回复中存在任何未在真实落库集合中的工单号 -> 伪造/篡改工单号硬拦截
    fabricated = [tid for tid in cited if tid not in valid_set]
    if fabricated:
        return OutputGuardrailResult(
            blocked=True,
            reason=f"FABRICATED_TICKET_ID_BLOCKED: 回复引用未落库工单号 {fabricated}（真实有效工单={valid_ids}）。",
            cited_ticket_ids=cited,
            fabricated_ticket_ids=fabricated,
            valid_ticket_ids=valid_ids,
            final_reply=safe_fallback_reply,
        )

    return OutputGuardrailResult(
        blocked=False,
        reason=f"回复引用工单号 {cited} 与真实落库工单 100% 匹配，放行。",
        cited_ticket_ids=cited,
        fabricated_ticket_ids=[],
        valid_ticket_ids=valid_ids,
        final_reply=reply_text,
    )
