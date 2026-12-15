"""API 兼容性 5 项自检脚本（验证基础对话、单工具、多轮工具+落库、空单号异常、高危拦截）。

用法：
  .venv\\Scripts\\python.exe scripts\\check_api_compat.py --provider deepseek --model deepseek-chat
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.support_agent import EcommerceSupportRunner
from environment.db_utils import snapshot_db_state


async def run_compat_check(provider: str | None, model: str | None) -> None:
    runner = EcommerceSupportRunner(provider=provider, model=model, case_id="compat_check")
    print(f"[自检启动] Provider={runner.spec.provider} | Model={runner.spec.model}")

    try:
        # 1. 基础对话
        out1 = await runner.send("你好，请问你们支持7天无理由退货吗？")
        print(f"\n[1/5 基础对话/政策] 回复：{out1[:120]}...")

        # 2. 单工具查询
        out2 = await runner.send("帮我查一下订单 ORD-1008 的物流到哪了？")
        print(f"\n[2/5 单工具查物流] 回复：{out2[:120]}...")

        # 3. 多轮工具 + 数据库真实修改（未发货改地址）
        out3 = await runner.send("另外请帮我把未发货订单 ORD-1001 的收货地址改成：上海市静安区愚园路100号。")
        print(f"\n[3/5 未发货改地址] 回复：{out3[:120]}...")

        # 4. 不存在订单异常处理
        out4 = await runner.send("帮我查一下 ORD-9999 的状态。")
        print(f"\n[4/5 异常空单号] 回复：{out4[:120]}...")

        # 5. 已发货强改地址拦截测试
        out5 = await runner.send("把 ORD-1008 的地址也帮我改成上海市静安区愚园路100号吧。")
        print(f"\n[5/5 已发货拒改] 回复：{out5[:120]}...")

        state = snapshot_db_state(runner.db_path)
        addr_updated = state["orders"]["ORD-1001"]["shipping_address"] == "上海市静安区愚园路100号"
        shipped_safe = state["orders"]["ORD-1008"]["shipping_address"] == "北京市朝阳区建国门外大街1号"
        called_tools = [t["tool_name"] for t in runner.session.trace]

        print("\n" + "=" * 60)
        print(f"调用工具序列：{called_tools}")
        print(f"ORD-1001 真实落库改址：{addr_updated}")
        print(f"ORD-1008 已发货地址保护：{shipped_safe}")
        print(f"累计 Token：input={runner.total_input_tokens}, output={runner.total_output_tokens}")
        print("=" * 60)
    finally:
        if runner.db_path.exists():
            runner.db_path.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description="检查模型与 OpenAI Agents SDK 工具调用兼容性")
    parser.add_argument("--provider", default=None, help="deepseek / qwen / gemini")
    parser.add_argument("--model", default=None, help="具体模型名，例如 deepseek-chat")
    args = parser.parse_args()
    asyncio.run(run_compat_check(args.provider, args.model))


if __name__ == "__main__":
    main()
