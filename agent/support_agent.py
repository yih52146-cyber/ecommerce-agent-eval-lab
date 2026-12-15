"""基于 OpenAI Agents SDK 的多轮中文跨境电商售后 Agent 封装。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agents import Agent, Runner

from agent.model_factory import build_chat_model
from agent.prompts import get_system_prompt
from environment.db_utils import clone_seed_db
from tools.ecommerce_tools import ToolSession


class EcommerceSupportRunner:
    """管理单次多轮对话会话：隔离 SQLite 快照 + 历史上下文 + 工具调用轨迹。"""

    def __init__(
        self,
        provider: str | None = None,
        model: str | None = None,
        prompt_version: str = "v1_baseline",
        db_path: Path | None = None,
        case_id: str | None = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path else clone_seed_db(case_id=case_id)
        self.prompt_version = prompt_version
        self.session = ToolSession(db_path=self.db_path)
        self.chat_model, self.spec = build_chat_model(provider=provider, model=model)
        self.agent = Agent(
            name="CrossBorderAfterSalesAgent",
            instructions=get_system_prompt(prompt_version),
            model=self.chat_model,
            tools=self.session.build_sdk_tools(),
        )
        self.chat_history: list[dict[str, Any]] = []
        self.total_input_tokens: int = 0
        self.total_output_tokens: int = 0

    async def send(self, user_message: str) -> str:
        """发送一轮用户消息，保留完整多轮对话与工具执行上下文。"""
        self.chat_history.append({"role": "user", "content": user_message})
        result = await Runner.run(
            starting_agent=self.agent,
            input=self.chat_history,
            max_turns=8,
        )
        self.chat_history = result.to_input_list()

        # 汇总本轮各次模型请求的真实 Token 消耗
        for resp in getattr(result, "raw_responses", []) or []:
            usage = getattr(resp, "usage", None)
            if usage is not None:
                self.total_input_tokens += int(getattr(usage, "input_tokens", 0) or 0)
                self.total_output_tokens += int(getattr(usage, "output_tokens", 0) or 0)

        return str(result.final_output or "")
