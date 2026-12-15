"""多模型统一工厂：基于 OpenAIChatCompletionsModel 适配 DeepSeek / 阿里云百炼 / Google Gemini。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from openai import AsyncOpenAI

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class ProviderSpec:
    provider: str
    model: str
    base_url: str
    api_key: str


PROVIDER_DEFAULTS = {
    "deepseek": ("DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "https://api.deepseek.com", "deepseek-chat"),
    "qwen": (
        "DASHSCOPE_API_KEY",
        "DASHSCOPE_BASE_URL",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "qwen-plus",
    ),
    "gemini": (
        "GEMINI_API_KEY",
        "GEMINI_BASE_URL",
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        "gemini-3.5-flash-lite",
    ),
}


def resolve_provider_spec(provider: str | None = None, model: str | None = None) -> ProviderSpec:
    prov = (provider or os.getenv("DEFAULT_PROVIDER") or "deepseek").strip().lower()
    if prov not in PROVIDER_DEFAULTS:
        raise ValueError(f"不支持的模型提供商: {prov}，可选值: {list(PROVIDER_DEFAULTS.keys())}")
    key_env, url_env, default_url, default_model = PROVIDER_DEFAULTS[prov]
    api_key = (os.getenv(key_env) or "").strip()
    if not api_key or api_key.startswith("your_"):
        raise RuntimeError(
            f"未检测到有效的 {key_env}，请在项目根目录复制 .env.example 为 .env 并填入真实的 API Key。"
        )
    base_url = (os.getenv(url_env) or default_url).strip()
    chosen_model = (model or os.getenv("DEFAULT_MODEL") or default_model).strip()
    return ProviderSpec(provider=prov, model=chosen_model, base_url=base_url, api_key=api_key)


def build_chat_model(provider: str | None = None, model: str | None = None):
    """返回 OpenAI Agents SDK 专用的 OpenAIChatCompletionsModel，并关闭默认云端 Tracing。"""
    from agents import OpenAIChatCompletionsModel, set_tracing_disabled

    set_tracing_disabled(True)
    spec = resolve_provider_spec(provider=provider, model=model)
    client = AsyncOpenAI(base_url=spec.base_url, api_key=spec.api_key, timeout=60.0, max_retries=2)
    return OpenAIChatCompletionsModel(model=spec.model, openai_client=client), spec
