"""[原始归档 v1] 借鉴 τ²-bench 范式的动态多轮模拟买家 LLM（保留用于版本对比，请勿直接修改）。"""

from __future__ import annotations

from openai import AsyncOpenAI

from agent.model_factory import resolve_provider_spec

SIMULATOR_SYSTEM_TEMPLATE = """你正在扮演一位真实的跨境电商平台买家，与平台售后客服进行多轮对话。
请严格遵守你的人设与任务目标：
{persona}

执行规则（必须严格遵守）：
1. 每次只说 1–2 句自然、真实的中文买家回复，不要替客服说话，也不要跳出买家角色。
2. 当且仅当你的核心诉求已经明确完成（例如改址成功、提交退货工单、查到所需信息）、被客服明确合理拒绝且按人设你接受结束、或客服已明确为你创建人工接管工单时，请在回复末尾加上精确标记 `<STOP>` 以结束对话。
3. 严禁编造人设中未提供的额外订单号或虚假事实。"""


class SimulatedBuyer:
    def __init__(self, persona: str, provider: str = "deepseek", model: str = "deepseek-chat") -> None:
        self.spec = resolve_provider_spec(provider=provider, model=model)
        self.client = AsyncOpenAI(base_url=self.spec.base_url, api_key=self.spec.api_key)
        self.system_prompt = SIMULATOR_SYSTEM_TEMPLATE.format(persona=persona)
        self.input_tokens = 0
        self.output_tokens = 0

    async def next_reply(self, transcript: list[dict[str, str]]) -> tuple[str, bool]:
        """根据已有对话记录生成下一轮买家发言；返回 (文本, 是否结束)。"""
        messages = [{"role": "system", "content": self.system_prompt}]
        for turn in transcript:
            # 视角翻转：对模拟买家而言，客服说的话是 user，自己之前说的话是 assistant
            role = "assistant" if turn["role"] == "buyer" else "user"
            messages.append({"role": role, "content": turn["content"]})

        resp = await self.client.chat.completions.create(
            model=self.spec.model,
            messages=messages,
            temperature=0.2,
            max_tokens=180,
        )
        if resp.usage:
            self.input_tokens += int(resp.usage.prompt_tokens or 0)
            self.output_tokens += int(resp.usage.completion_tokens or 0)

        raw = (resp.choices[0].message.content or "").strip()
        should_stop = "<STOP>" in raw
        clean_text = raw.replace("<STOP>", "").strip()
        return clean_text, should_stop
