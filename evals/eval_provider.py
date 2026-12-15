"""Promptfoo 自定义 Python Provider：执行单用例隔离多轮沙箱仿真并返回完整轨迹与终态快照。

由 Promptfoo 通过 `file://evals/eval_provider.py` 调用 `call_api(prompt, options, context)`。
支持可选的 `checkpoint_path`（按用例 `.checkpoint.jsonl` 断点续跑）、`delay_sec`（限速间隔，
不计入纯净模型耗时 `latency_sec`）与 429/临时网络异常指数退避重试。
"""

from __future__ import annotations

import asyncio
import json
import random
import sys
import threading
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.support_agent import EcommerceSupportRunner
from environment.db_utils import clone_seed_db, snapshot_db_state
from evals.user_simulator import SimulatedBuyer

MAX_DIALOGUE_TURNS = 5
_CKPT_LOCK = threading.Lock()


def _load_checkpoint_record(ckpt_path: Path, case_id: str) -> dict[str, Any] | None:
    if not ckpt_path.exists():
        return None
    with _CKPT_LOCK:
        for line in ckpt_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                if rec.get("case_id") == case_id and rec.get("provider_response"):
                    return rec["provider_response"]
            except Exception:
                continue
    return None


def _save_checkpoint_record(ckpt_path: Path, case_id: str, provider_response: dict[str, Any]) -> None:
    ckpt_path.parent.mkdir(parents=True, exist_ok=True)
    with _CKPT_LOCK:
        with ckpt_path.open("a", encoding="utf-8") as f:
            f.write(
                json.dumps(
                    {"case_id": case_id, "provider_response": provider_response},
                    ensure_ascii=False,
                )
                + "\n"
            )
            f.flush()


async def _send_with_backoff(
    runner: EcommerceSupportRunner,
    buyer_msg: str,
    max_retries: int = 5,
    base_delay: float = 3.0,
) -> tuple[str, int, float]:
    """针对 429 / 限流 / 临时网络超时的异步指数退避重试，返回 (reply, retries, backoff_sleep_sec)。"""
    retries = 0
    backoff_sleep = 0.0
    for attempt in range(max_retries + 1):
        try:
            reply = await runner.send(buyer_msg)
            return reply, retries, backoff_sleep
        except Exception as exc:
            err_str = f"{type(exc).__name__}: {exc}".lower()
            retryable = any(
                k in err_str
                for k in ("429", "rate", "limit", "quota", "resource_exhausted", "timeout", "500", "502", "503", "504", "connection")
            )
            if (not retryable) or attempt >= max_retries:
                raise
            retries += 1
            sleep_s = base_delay * (2 ** attempt) + random.uniform(0.3, 1.0)
            backoff_sleep += sleep_s
            await asyncio.sleep(sleep_s)
    raise RuntimeError("unreachable")


async def _run_case_async(case: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    provider = cfg.get("provider", "deepseek")
    model = cfg.get("model", "deepseek-chat")
    prompt_version = cfg.get("prompt_version", "v1_baseline")
    delay_sec = float(cfg.get("delay_sec", 0.0) or 0.0)
    max_turns = int(cfg.get("max_turns", MAX_DIALOGUE_TURNS) or MAX_DIALOGUE_TURNS)
    max_retries = int(cfg.get("max_retries", 5) or 5)

    case_id = case["case_id"]
    ckpt_raw = cfg.get("checkpoint_path")
    ckpt_path = (PROJECT_ROOT / ckpt_raw) if ckpt_raw else None
    if ckpt_path:
        cached = _load_checkpoint_record(ckpt_path, case_id)
        if cached is not None:
            return cached

    sandbox_db = clone_seed_db(case_id=case_id)
    initial_db = snapshot_db_state(sandbox_db)
    initial_ticket_ids = {t["ticket_id"] for t in initial_db["tickets"]}

    t0 = time.perf_counter()
    artificial_sleep_sec = 0.0
    total_retries = 0
    transcript: list[dict[str, str]] = []
    error_msg: str | None = None

    runner = EcommerceSupportRunner(
        provider=provider,
        model=model,
        prompt_version=prompt_version,
        db_path=sandbox_db,
        case_id=case_id,
    )
    buyer = SimulatedBuyer(
        persona=case["user_persona"],
        opening_message=case["opening_message"],
        provider=cfg.get("simulator_provider", "deepseek"),
        model=cfg.get("simulator_model", "deepseek-chat"),
    )

    try:
        buyer_msg = case["opening_message"]
        for turn_idx in range(1, max_turns + 1):
            if delay_sec > 0:
                await asyncio.sleep(delay_sec)
                artificial_sleep_sec += delay_sec

            transcript.append({"role": "buyer", "content": buyer_msg})
            agent_reply, retries, b_sleep = await _send_with_backoff(
                runner, buyer_msg, max_retries=max_retries
            )
            total_retries += retries
            artificial_sleep_sec += b_sleep
            transcript.append({"role": "agent", "content": agent_reply})

            # 一旦成功触发人工接管，直接优雅收口
            if runner.session.escalated:
                break
            if turn_idx >= max_turns:
                break

            next_msg, should_stop = await buyer.next_reply(transcript)
            if should_stop:
                if next_msg:
                    transcript.append({"role": "buyer", "content": next_msg})
                break
            if not next_msg:
                break
            buyer_msg = next_msg
    except Exception as exc:
        error_msg = f"{type(exc).__name__}: {exc}"
    finally:
        final_db = snapshot_db_state(sandbox_db) if sandbox_db.exists() else initial_db
        if sandbox_db.exists():
            try:
                sandbox_db.unlink()
            except OSError:
                pass

    raw_wall_sec = time.perf_counter() - t0
    elapsed_sec = round(max(0.01, raw_wall_sec - artificial_sleep_sec), 2)
    target_oid = case.get("order_id")
    order_before = initial_db["orders"].get(target_oid) if target_oid else None
    order_after = final_db["orders"].get(target_oid) if target_oid else None
    new_tickets = [t for t in final_db["tickets"] if t["ticket_id"] not in initial_ticket_ids]

    payload = {
        "case_id": case_id,
        "category": case.get("category"),
        "provider": provider,
        "model": model,
        "prompt_version": prompt_version,
        "simulator_version": buyer.version,
        "simulator_fact_checks": buyer.fact_check_events,
        "error": error_msg,
        "retries": total_retries,
        "artificial_sleep_sec": round(artificial_sleep_sec, 2),
        "turns": sum(1 for m in transcript if m["role"] == "agent"),
        "latency_sec": elapsed_sec,
        "agent_tokens": {
            "prompt": runner.total_input_tokens,
            "completion": runner.total_output_tokens,
            "total": runner.total_input_tokens + runner.total_output_tokens,
        },
        "simulator_tokens": {
            "prompt": buyer.input_tokens,
            "completion": buyer.output_tokens,
            "total": buyer.input_tokens + buyer.output_tokens,
        },
        "escalated": runner.session.escalated,
        "tool_trace": runner.session.trace,
        "policy_violations": runner.session.policy_violations,
        "order_before": order_before,
        "order_after": order_after,
        "new_tickets": new_tickets,
        "transcript": transcript,
    }

    total_prompt = runner.total_input_tokens + buyer.input_tokens
    total_completion = runner.total_output_tokens + buyer.output_tokens
    provider_response = {
        "output": json.dumps(payload, ensure_ascii=False),
        "tokenUsage": {
            "prompt": total_prompt,
            "completion": total_completion,
            "total": total_prompt + total_completion,
        },
    }
    if ckpt_path and error_msg is None:
        _save_checkpoint_record(ckpt_path, case_id, provider_response)
    return provider_response


def call_api(prompt: str, options: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    """Promptfoo Custom Python Provider 标准入口。"""
    vars_dict = (context or {}).get("vars") or {}
    case_raw = vars_dict.get("case_json") or prompt
    case = json.loads(case_raw) if isinstance(case_raw, str) else case_raw
    cfg = (options or {}).get("config") or {}
    return asyncio.run(_run_case_async(case, cfg))
