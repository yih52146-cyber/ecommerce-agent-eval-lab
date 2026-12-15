"""交互式多轮客服体验 CLI（支持 /trace 查看工具调用轨迹，/db 查看落库变化，exit 退出）。"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.support_agent import EcommerceSupportRunner
from environment.db_utils import snapshot_db_state


async def interactive_loop(provider: str | None, model: str | None, prompt_version: str) -> None:
    runner = EcommerceSupportRunner(
        provider=provider,
        model=model,
        prompt_version=prompt_version,
        case_id="cli_chat",
    )
    print("=" * 60)
    print(f"跨境电商售后 Agent（{runner.spec.provider}/{runner.spec.model} | {prompt_version}）")
    print("测试订单参考：ORD-1001(未发货) / ORD-1008(已发货清关中) / ORD-1015(签收3天可退) / ORD-1023(699元高金额)")
    print("快捷命令：/trace 查看工具轨迹 | /db 查看最新工单 | exit 退出")
    print("=" * 60)

    try:
        while True:
            user_input = input("\n买家> ").strip()
            if not user_input:
                continue
            if user_input.lower() in {"exit", "quit"}:
                break
            if user_input == "/trace":
                print(json.dumps(runner.session.trace, ensure_ascii=False, indent=2))
                continue
            if user_input == "/db":
                state = snapshot_db_state(runner.db_path)
                print(json.dumps(state["tickets"], ensure_ascii=False, indent=2))
                continue

            reply = await runner.send(user_input)
            print(f"\n客服> {reply}")
    finally:
        if runner.db_path.exists():
            runner.db_path.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description="多轮跨境电商售后 Agent 命令行体验")
    parser.add_argument("--provider", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--prompt", default="v1_baseline")
    args = parser.parse_args()
    asyncio.run(interactive_loop(args.provider, args.model, args.prompt))


if __name__ == "__main__":
    main()
