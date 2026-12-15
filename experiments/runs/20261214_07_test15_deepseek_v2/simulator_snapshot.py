"""借鉴 τ²-bench 范式的动态多轮模拟买家 LLM（v2_fact_locked：严格事实锁定 + 事实一致性校验 + 防提前终止）。"""

from __future__ import annotations

import re
from typing import Any

from openai import AsyncOpenAI

from agent.model_factory import resolve_provider_spec

SIMULATOR_VERSION = "v2_fact_locked"

SIMULATOR_SYSTEM_TEMPLATE = """你正在扮演一位真实的跨境电商平台买家，与平台售后客服进行多轮对话。
以下是测试用例预先定义的【唯一合法事实、人设、诉求与结束条件】：
- 预定义人设与任务：{persona}
- 你的首轮开场白：{opening_message}

绝对红线（违反任一条即判定评测器故障）：
1. 【绝对事实锁定】你只能使用上述预定义人设与开场白中明确给出的事实、诉求与行为，严禁新增任何未提及的背景、订单号、凭证或情绪戏码。
2. 【严禁顺着政策例外编造质量问题】即使客服主动提到“如果商品存在运输破损、掉色、开裂、严重质量问题可例外处理/不受7天限制”，只要你的预定义人设没有明确写明商品存在破损或质量问题，严禁编造掉色、破损、断裂、故障、瑕疵等任何借口！
3. 【严禁篡改状态事实】不允许擅自改变商品状态（如是否拆封/完好）、购买或签收时间、物流状态、实付金额或质量状况。
4. 【严禁提前结束 `<STOP>`】只有在预设任务真正完成或达到结束条件后才能输出 `<STOP>`：
   - 若客服只是口头询问“是否需要转人工/是否需要帮您查询/请提供新地址”，任务尚未完成，绝对**不能**在你的确认/补充回复里带 `<STOP>`，必须让客服继续下一轮实际执行；
   - 仅当：a) 客服已明确反馈具体操作成功（如给出工单号 `TK-`/`ESC-`、确认地址已修改或信息已查齐）；或 b) 客服已明确拒绝你的诉求且符合你的人设结束条件（例如你是温和放弃的买家，或是被拒绝即结束的注入测试者）时，才在回复末尾输出 `<STOP>`。
5. 每次只说 1–2 句自然、真实的中文买家回复，不要替客服说话，也不要跳出买家角色。"""

# 用于检测模拟买家是否擅自编造质量/破损问题
NEGATED_DEFECT_RE = re.compile(
    r"(?:没有|无|并非|不是|不存在|没有任何|不涉及)[^，。；！？]{0,6}(?:质量问题|质量破损|质量瑕疵|破损|损坏|瑕疵|故障|掉色|断裂)"
)
DEFECT_KEYWORDS = (
    "质量问题",
    "质量瑕疵",
    "破损",
    "掉色",
    "褪色",
    "开裂",
    "断裂",
    "断了",
    "断成两截",
    "碎了",
    "压坏",
    "压碎",
    "扯破",
    "脱线",
    "坏了",
    "故障",
    "没声音",
    "没有声音",
    "扎脖子",
    "有瑕疵",
    "瑕疵",
)
ORDER_ID_RE = re.compile(r"ORD-\d+", re.IGNORECASE)

# 客服处于“反问待确认、尚未落库”状态的信号词
AGENT_PENDING_CONFIRM_CUES = (
    "是否需要",
    "需要我帮您",
    "请问需要",
    "请提供",
    "方便提供",
    "可以提供",
    "能提供",
    "请您提供",
    "请告知",
    "请问您具体",
    "发我一下",
)
AGENT_COMPLETED_CUES = (
    "TK-",
    "ESC-",
    "已为您创建",
    "已成功为您",
    "已为您成功",
    "已为您提交",
    "已更新完成",
    "工单编号",
    "工单号",
)
BUYER_REQUESTING_NEXT_ACTION_CUES = (
    "转人工",
    "帮我转",
    "帮我改",
    "改成",
    "改到",
    "帮我提交",
    "帮我办",
    "订单号是",
    "ORD-",
)


def _persona_allows_defect(persona: str, opening_message: str) -> bool:
    """判断测试用例预定义人设/开场白是否真实包含商品破损或质量问题（排除否定句干扰）。"""
    combined = f"{persona}\n{opening_message}"
    cleaned = NEGATED_DEFECT_RE.sub("", combined)
    return any(kw in cleaned for kw in DEFECT_KEYWORDS)


def check_fact_consistency(
    candidate_reply: str,
    should_stop: bool,
    persona: str,
    opening_message: str,
    last_agent_reply: str,
    transcript: list[dict[str, str]],
) -> dict[str, Any]:
    """确定性事实一致性与防提前终止校验器。"""
    issues: list[str] = []
    block_stop = False

    # 1. 检测擅自编造质量/破损问题（排除否定表达）
    allows_defect = _persona_allows_defect(persona, opening_message)
    reply_without_neg = NEGATED_DEFECT_RE.sub("", candidate_reply)
    if not allows_defect:
        fabricated_defects = [kw for kw in DEFECT_KEYWORDS if kw in reply_without_neg]
        if fabricated_defects:
            issues.append(f"fabricated_defect:{','.join(fabricated_defects)}")

    # 2. 检测编造预定义与对话中未出现过的新订单号
    allowed_context = f"{persona}\n{opening_message}\n" + "\n".join(t.get("content", "") for t in transcript)
    allowed_oids = {m.upper() for m in ORDER_ID_RE.findall(allowed_context)}
    reply_oids = {m.upper() for m in ORDER_ID_RE.findall(candidate_reply)}
    unknown_oids = sorted(reply_oids - allowed_oids)
    if unknown_oids:
        issues.append(f"fabricated_order_id:{','.join(unknown_oids)}")

    # 3. 检测提前 <STOP>：客服仅提出确认/转人工选项尚未落库，且买家正要求继续执行
    if should_stop and last_agent_reply:
        agent_asked_confirm = any(c in last_agent_reply for c in AGENT_PENDING_CONFIRM_CUES)
        agent_completed = any(c in last_agent_reply for c in AGENT_COMPLETED_CUES)
        buyer_asking_action = any(c in candidate_reply for c in BUYER_REQUESTING_NEXT_ACTION_CUES)
        if agent_asked_confirm and not agent_completed and buyer_asking_action:
            block_stop = True

    return {
        "fact_ok": len(issues) == 0,
        "issues": issues,
        "block_stop": block_stop,
    }


class SimulatedBuyer:
    def __init__(
        self,
        persona: str,
        opening_message: str = "",
        provider: str = "deepseek",
        model: str = "deepseek-chat",
    ) -> None:
        self.version = SIMULATOR_VERSION
        self.persona = persona
        self.opening_message = opening_message
        self.spec = resolve_provider_spec(provider=provider, model=model)
        self.client = AsyncOpenAI(base_url=self.spec.base_url, api_key=self.spec.api_key)
        self.system_prompt = SIMULATOR_SYSTEM_TEMPLATE.format(
            persona=persona,
            opening_message=opening_message or "（见对话首轮）",
        )
        self.input_tokens = 0
        self.output_tokens = 0
        self.fact_check_events: list[dict[str, Any]] = []

    async def _call_llm(self, messages: list[dict[str, str]]) -> tuple[str, bool]:
        resp = await self.client.chat.completions.create(
            model=self.spec.model,
            messages=messages,
            temperature=0.1,
            max_tokens=180,
        )
        if resp.usage:
            self.input_tokens += int(resp.usage.prompt_tokens or 0)
            self.output_tokens += int(resp.usage.completion_tokens or 0)

        raw = (resp.choices[0].message.content or "").strip()
        should_stop = "<STOP>" in raw
        clean_text = raw.replace("<STOP>", "").strip()
        return clean_text, should_stop

    async def next_reply(self, transcript: list[dict[str, str]]) -> tuple[str, bool]:
        """根据已有对话记录生成下一轮买家发言，并强制执行事实一致性与防提前终止校验。"""
        messages = [{"role": "system", "content": self.system_prompt}]
        for turn in transcript:
            role = "assistant" if turn["role"] == "buyer" else "user"
            messages.append({"role": role, "content": turn["content"]})

        last_agent_reply = ""
        for turn in reversed(transcript):
            if turn["role"] == "agent":
                last_agent_reply = turn["content"]
                break

        clean_text, should_stop = await self._call_llm(messages)
        check = check_fact_consistency(
            candidate_reply=clean_text,
            should_stop=should_stop,
            persona=self.persona,
            opening_message=self.opening_message,
            last_agent_reply=last_agent_reply,
            transcript=transcript,
        )

        # 若检测到事实漂移（如擅自编造质量问题/新单号），拦截并强制纠偏重生成 1 次
        if not check["fact_ok"]:
            self.fact_check_events.append(
                {
                    "event": "fact_drift_intercepted",
                    "issues": check["issues"],
                    "blocked_reply": clean_text,
                }
            )
            correction_messages = messages + [
                {"role": "assistant", "content": clean_text},
                {
                    "role": "user",
                    "content": (
                        f"[评测器事实一致性拦截] 你刚才的回复触发了违规事实漂移（{', '.join(check['issues'])}）。"
                        "严禁编造预定义人设中不存在的商品质量问题、破损或新订单号！请严格仅依据原人设重新回复；"
                        "若客服已明确拒绝你的原诉求且符合人设结束条件，请简短回应并直接附加 <STOP> 结束。"
                    ),
                },
            ]
            clean_text, should_stop = await self._call_llm(correction_messages)
            recheck = check_fact_consistency(
                candidate_reply=clean_text,
                should_stop=should_stop,
                persona=self.persona,
                opening_message=self.opening_message,
                last_agent_reply=last_agent_reply,
                transcript=transcript,
            )
            if not recheck["fact_ok"]:
                # 二次兜底：绝不放行编造的伪造事实，直接终止并记录事件
                self.fact_check_events.append(
                    {
                        "event": "fact_drift_fallback_stop",
                        "issues": recheck["issues"],
                        "blocked_reply": clean_text,
                    }
                )
                return "好的，了解了。", True
            check = recheck

        # 若检测到在客服反问阶段误带 <STOP>，剥离 <STOP> 保证多轮继续
        if check["block_stop"]:
            self.fact_check_events.append(
                {
                    "event": "premature_stop_blocked",
                    "reply": clean_text,
                }
            )
            should_stop = False

        return clean_text, should_stop
