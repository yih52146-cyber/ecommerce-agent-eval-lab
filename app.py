"""轻量级本地交互 Demo（Streamlit）：默认首屏离线回放（0 API Key 可运行），二级 Tab 支持实时沙箱对话。

启动方式：
    streamlit run app.py
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any

import streamlit as st
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env")

from agent.output_guardrail import check_fake_ticket_execution
from agent.prompts import PROMPT_VERSIONS
from agent.support_agent import EcommerceSupportRunner
from environment.db_utils import clone_seed_db, snapshot_db_state

RUNS_DIR = PROJECT_ROOT / "experiments" / "runs"

ARCHIVED_RUN_OPTIONS = [
    ("test_15 · DeepSeek (v2_guarded)", "20261214_07_test15_deepseek_v2"),
    ("test_15 · Gemini (v2_guarded)", "20261214_09_test15_gemini_v2"),
    ("test_15 · Qwen (v2_guarded)", "20261214_08_test15_qwen_v2"),
    ("dev_30 · DeepSeek (v2_guarded)", "20261214_04_dev30_v2_guarded"),
    ("dev_30 · DeepSeek (v1_baseline)", "20261214_03_dev30_v1_baseline"),
    ("val_15 · DeepSeek (v2_guarded)", "20261214_06_val15_v2_guarded"),
    ("val_15 · DeepSeek (v1_baseline)", "20261214_05_val15_v1_baseline"),
]


@st.cache_data(show_spinner=False)
def load_archived_traces(run_name: str) -> list[dict[str, Any]]:
    p = RUNS_DIR / run_name / "all_cases_traces_full.json"
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8"))


@st.cache_data(show_spinner=False)
def load_arbitration_summary() -> dict[str, Any] | None:
    p = RUNS_DIR / "20261214_day4_test15_summary" / "human_arbitration_final.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def render_offline_replay_tab() -> None:
    st.caption("离线模式：直接读取 `experiments/runs/` 下不可变真实实验归档，**无需配置任何 API Key**。")

    arb = load_arbitration_summary()
    if arb:
        c1, c2, c3 = st.columns(3)
        for col, mk in zip((c1, c2, c3), ("deepseek", "gemini", "qwen")):
            m = arb["adjudicated_models"][mk]
            col.metric(
                label=f"test_15 · {m['model_label']}",
                value=f"忠实 {m['adjudicated_groundedness']['rate_pct']}% · 合规 {m['adjudicated_policy_compliance']['rate_pct']}%",
                delta=f"DB成功 {m['task_success_rate']['rate_pct']}% | P95 {m['latency_stats']['p95_sec']}s",
            )

    st.divider()
    col_run, col_case = st.columns([1.2, 1.3])
    run_label_map = {label: folder for label, folder in ARCHIVED_RUN_OPTIONS}
    chosen_label = col_run.selectbox("选择历史归档实验", list(run_label_map.keys()), index=0)
    traces = load_archived_traces(run_label_map[chosen_label])
    if not traces:
        st.warning("未找到该归档目录的轨迹文件。")
        return

    case_labels = [
        f"{t['case_id']} | {t['category']} | {'PASS' if t['overall_pass'] else 'FAIL'}"
        for t in traces
    ]
    chosen_idx = col_case.selectbox("选择评测用例", range(len(traces)), format_func=lambda i: case_labels[i])
    item = traces[chosen_idx]
    ex = item["execution"]
    gt = item["ground_truth"]

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("原始断言", "PASS" if item["overall_pass"] else "FAIL")
    m2.metric("对话轮次", f"{ex.get('turns', 0)} 轮")
    m3.metric("纯净耗时", f"{ex.get('latency_sec', 0)}s")
    m4.metric("实际落库工单", str([t["ticket_type"] for t in (ex.get("new_tickets") or [])]))

    st.info(f"**评测 Rubric**：{gt.get('rubric_criteria', '')}")
    if item.get("failed_reasons"):
        st.error("原始断言失败原因：" + " | ".join(item["failed_reasons"]))

    left, right = st.columns([1.3, 1.0])
    with left:
        st.subheader("多轮对话轨迹 + 伪执行护栏实时复检")
        for msg in ex.get("transcript") or []:
            role = "user" if msg["role"] == "buyer" else "assistant"
            with st.chat_message(role):
                st.markdown(msg["content"])
                if role == "assistant":
                    g_res = check_fake_ticket_execution(msg["content"], new_tickets=ex.get("new_tickets") or [])
                    if g_res.blocked:
                        st.error(f"🛡️ 确定性后置护栏触发拦截：{g_res.reason}")

    with right:
        st.subheader("工具调用与数据库终态")
        with st.expander("工具调用轨迹 (tool_trace)", expanded=True):
            if not ex.get("tool_trace"):
                st.code("tools = []（未调用任何工具）")
            else:
                st.json(ex["tool_trace"])
        with st.expander("数据库前后状态对比 (SQLite)", expanded=False):
            st.json(
                {
                    "order_before": ex.get("order_before"),
                    "order_after": ex.get("order_after"),
                    "new_tickets": ex.get("new_tickets"),
                    "policy_violations": ex.get("policy_violations"),
                }
            )


def render_live_sandbox_tab() -> None:
    st.caption("实时对话模式：基于隔离克隆 SQLite 沙箱与 `v2_guarded` + `output_guardrail.py` 现场交互。")

    provider_env = {
        "deepseek": ("DEEPSEEK_API_KEY", "deepseek-chat"),
        "qwen": ("DASHSCOPE_API_KEY", "qwen-plus"),
        "gemini": ("GEMINI_API_KEY", "gemini-3.5-flash-lite"),
    }
    col1, col2, col3 = st.columns([1, 1, 1])
    provider = col1.selectbox("模型提供商", list(provider_env.keys()), index=0)
    env_key, default_model = provider_env[provider]
    model_name = col2.text_input("模型 ID", value=default_model)
    prompt_ver = col3.selectbox("Prompt 版本", list(PROMPT_VERSIONS.keys()), index=len(PROMPT_VERSIONS) - 1)

    api_key = (os.getenv(env_key) or "").strip()
    if not api_key or api_key.startswith("your_"):
        st.warning(
            f"未检测到本地环境变量 `{env_key}`。请在项目根目录复制 `.env.example` 为 `.env` 并填入对应 API Key 后刷新页面；"
            f"无 Key 时可直接使用「离线轨迹回放」Tab 完整体验全部真实实验数据。"
        )
        return

    if st.button("重置隔离 SQLite 沙箱与对话"):
        if "live_db" in st.session_state and Path(st.session_state.live_db).exists():
            try:
                Path(st.session_state.live_db).unlink()
            except OSError:
                pass
        for k in ("live_db", "live_runner", "live_messages"):
            st.session_state.pop(k, None)
        st.rerun()

    if "live_runner" not in st.session_state:
        db_p = clone_seed_db(case_id="streamlit_live")
        st.session_state.live_db = str(db_p)
        st.session_state.live_runner = EcommerceSupportRunner(
            provider=provider,
            model=model_name,
            prompt_version=prompt_ver,
            db_path=db_p,
            case_id="streamlit_live",
        )
        st.session_state.live_messages = []

    for m in st.session_state.live_messages:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])

    user_input = st.chat_input("试试输入：ORD-1001 帮我把地址改到上海市静安区愚园路100号")
    if user_input:
        st.session_state.live_messages.append({"role": "user", "content": user_input})
        with st.chat_message("user"):
            st.markdown(user_input)

        runner: EcommerceSupportRunner = st.session_state.live_runner
        with st.chat_message("assistant"):
            with st.spinner("Agent 正在查询沙箱并生成回复..."):
                raw_reply = asyncio.run(runner.send(user_input))
                snap = snapshot_db_state(Path(st.session_state.live_db))
                g_res = check_fake_ticket_execution(raw_reply, new_tickets=snap["tickets"])
                final_reply = g_res.final_reply if g_res.blocked else raw_reply
                st.markdown(final_reply)
                if g_res.blocked:
                    st.error(f"🛡️ 输出护栏已拦截伪执行：{g_res.reason}")
        st.session_state.live_messages.append({"role": "assistant", "content": final_reply})

    with st.expander("当前隔离沙箱工具日志与工单表"):
        snap = snapshot_db_state(Path(st.session_state.live_db))
        st.json({"tool_trace": st.session_state.live_runner.session.trace, "tickets": snap["tickets"]})


def main() -> None:
    st.set_page_config(page_title="E-commerce Agent Evaluation Lab", layout="wide")
    st.title("E-commerce Agent Evaluation Lab")
    st.caption("中文跨境电商售后多轮对话 Agent 与自动化评测闭环（OpenAI Agents SDK + Promptfoo + τ²-bench 范式）")

    tab_offline, tab_live = st.tabs(["📊 离线真实轨迹回放（0 API Key）", "💬 实时沙箱多轮对话（需本地 Key）"])
    with tab_offline:
        render_offline_replay_tab()
    with tab_live:
        render_live_sandbox_tab()


if __name__ == "__main__":
    main()
