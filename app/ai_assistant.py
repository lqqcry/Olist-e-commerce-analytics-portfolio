#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Olist 自然语言数据分析助手（Streamlit）。

运行：
    streamlit run app/ai_assistant.py

真实回答需要 OpenAI-compatible LLM API Key（环境变量 LLM_API_KEY，或在侧边栏临时输入）。
无 Key 时可切换到“规则演示（非 LLM）”测试界面；该模式不是大模型，不得用于宣传模型效果。
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

from ai.assistant import DataAnalystAssistant, AssistantAnswer  # noqa: E402
from ai.llm_client import OpenAICompatibleClient, LLMConfigError, load_project_env, save_project_env, _looks_like_placeholder  # noqa: E402
from ai.rule_baseline import answer as rule_answer  # noqa: E402
from ai.sql_guard import GuardedQueryEngine  # noqa: E402

NAVY, TEAL, AMBER, RED = "#1f3a5f", "#2a9d8f", "#e9a23b", "#c94c4c"

st.set_page_config(page_title="Olist AI 数据分析助手", page_icon="🤖", layout="wide", initial_sidebar_state="expanded")
st.markdown(
    """
    <style>
    .block-container { padding-top: 1.4rem; max-width: 1320px; }
    .hero { background: linear-gradient(120deg,#1f3a5f 0%,#2b5c78 55%,#2a9d8f 100%);
        color:#fff; padding:24px 28px; border-radius:16px; margin-bottom:16px; }
    .hero h1 { color:#fff; margin:0; font-size:1.85rem; }
    .hero p { color:#dbe8f3; margin:8px 0 0 0; }
    .badge { display:inline-block; padding:3px 10px; border-radius:999px; background:#eef4fb; color:#1f3a5f; font-size:.8rem; margin-right:6px; }
    .footer { color:#738196; font-size:.82rem; margin-top:20px; }
    [data-testid="stMetric"] { background:#fff; border:1px solid #e3e9f0; border-radius:12px; padding:14px; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def get_engine() -> GuardedQueryEngine:
    return GuardedQueryEngine()


def env_key() -> str:
    load_project_env()
    value = os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
    return "" if _looks_like_placeholder(value) else value


def answer_to_message(ans: AssistantAnswer, provider: str) -> dict:
    return {
        "action": ans.action,
        "message": ans.message,
        "sql": ans.sql,
        "result": ans.result,
        "retrieved_metric_keys": ans.retrieved_metric_keys,
        "guardrail_rule": ans.guardrail_rule,
        "llm_model": ans.llm_model,
        "provider": provider,
        "attempts": ans.attempts,
        "latency_ms": ans.latency_ms,
        "usage": ans.usage,
    }


def render_result(result: dict) -> None:
    df = pd.DataFrame(result["rows"], columns=result["columns"])
    st.dataframe(df, hide_index=True, width="stretch")
    if result.get("truncated"):
        st.caption(f"结果超过安全上限，仅显示前 {len(df)} 行；请缩小问题范围或增加聚合。")
    # Lightweight automatic chart for multi-row, non-scalar results.
    if len(df) > 1 and 2 <= len(df.columns) <= 6 and len(df) <= 80:
        numeric_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
        non_numeric = [c for c in df.columns if c not in numeric_cols]
        if numeric_cols:
            x_col = non_numeric[0] if non_numeric else df.columns[0]
            y_col = numeric_cols[-1]
            x = df[x_col].astype(str)
            is_time = x.str.match(r"^\d{4}-\d{2}(-\d{2})?$").all()
            fig = go.Figure()
            if is_time:
                fig.add_trace(go.Scatter(x=x, y=df[y_col], mode="lines+markers", line=dict(color=TEAL, width=2.5), marker=dict(size=7), name=y_col))
            else:
                fig.add_trace(go.Bar(x=x, y=df[y_col], marker_color=NAVY, name=y_col))
            fig.update_layout(title=f"{y_col} by {x_col}", template="plotly_white", height=340, margin=dict(l=10, r=10, t=48, b=10), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=dict(family="Arial, Microsoft YaHei, sans-serif", color="#24364b"), yaxis=dict(gridcolor="#e8edf3", zeroline=False), xaxis=dict(showgrid=False))
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def render_assistant(msg: dict) -> None:
    action = msg["action"]
    if action == "sql":
        st.markdown(msg.get("message") or "查询成功。")
        st.code(msg.get("sql") or "", language="sql")
        if msg.get("result"):
            render_result(msg["result"])
            st.caption(f"耗时 {msg['result'].get('elapsed_ms', 0):.1f} ms · 返回 {msg['result'].get('row_count', 0)} 行 · 只读语义层实际查询结果")
        if msg.get("retrieved_metric_keys"):
            with st.expander("检索并遵循的指标口径"):
                st.write("、".join(msg["retrieved_metric_keys"]))
    elif action == "clarify":
        st.info("需要澄清：" + msg["message"])
    elif action == "refuse":
        st.warning("无法回答：" + msg["message"])
    elif action == "blocked":
        st.error("安全护栏拦截：" + msg["message"])
        if msg.get("sql"):
            st.code(msg["sql"], language="sql")
    else:
        st.error(msg.get("message") or "请求失败")


st.markdown(
    """
    <div class="hero">
      <h1>🤖 Olist AI 数据分析助手</h1>
      <p>用中文提问 → 检索指标口径 → 生成 SQL → 只读安全校验 → 查询语义层 → 表格 / 图表与解释</p>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown("## ⚙️ 运行设置")
    mode_label = st.radio("模式", ["真实 LLM（需 API Key）", "规则演示（非 LLM）"], index=0, help="规则演示是关键词模板，仅无 Key 时测试界面与护栏，不代表大模型效果。")
    provider = "llm" if mode_label.startswith("真实") else "rule"
    if provider == "llm":
        has_env = bool(env_key())
        st.caption("已从环境变量读取 API Key。" if has_env else "未检测到环境变量 LLM_API_KEY。可在下方临时输入（仅保存在当前会话内存，不写入文件）。")
        typed_key = st.text_input("LLM API Key（可选）", type="password", value="", placeholder="留空则使用环境变量")
        base_url = st.text_input("Base URL", value=os.environ.get("LLM_BASE_URL", "https://api.deepseek.com"))
        model = st.text_input("模型名", value=os.environ.get("LLM_MODEL", "deepseek-chat"))
        if st.button("保存 Key 到本地 .env（评测脚本可用）", width="stretch"):
            try:
                saved_path = save_project_env(typed_key.strip(), base_url.strip(), model.strip())
                st.success(f"已保存到本地 {saved_path.name}（已被 Git 忽略）。现在可直接提问，或回到对话运行评测。")
            except ValueError as exc:
                st.warning(str(exc))
    else:
        typed_key, base_url, model = "", "", "keyword_template_rule_baseline"
        st.markdown('<span class="badge">非 LLM</span><span class="badge">仅离线演示</span>', unsafe_allow_html=True)
        st.caption("规则模式按关键词匹配少量模板 SQL；复杂问题会失败或要求澄清。该模式分数不能当作 AI 准确率。")
    if st.button("清空对话", width="stretch"):
        st.session_state.messages = []
        st.rerun()
    st.divider()
    st.markdown("### 🛡️ 安全架构")
    st.markdown("- **最小权限库**：只连接 `data/ai_sandbox.duckdb` 只读，仅含 3 张已治理的 delivered 语义表，不含 raw/staging。\n- **AST 校验**：仅单条 SELECT；表白名单；拒绝 DDL/DML、PRAGMA、ATTACH、COPY、文件/网络/系统函数。\n- **执行限制**：外层 LIMIT 200、超时 10 秒、只读连接。\n- **口径约束**：每次检索已批准指标定义与相似示例；利润、ROI、退货、用户画像等无数据问题要求拒答。")
    st.divider()
    st.caption("数据：Olist 真实匿名公开数据（CC BY-NC-SA 4.0），仅供非商业学习与作品展示。金额 BRL；已送达口径；数据截止 2018-08-29。")

if "messages" not in st.session_state:
    st.session_state.messages = []
if "last_provider" not in st.session_state:
    st.session_state.last_provider = provider
if st.session_state.last_provider != provider:
    st.session_state.messages = []
    st.session_state.last_provider = provider

engine = get_engine()
api_key = typed_key.strip() or env_key()

sample_questions = [
    "整个数据期已送达订单的商品 GMV 和订单数是多少？",
    "按商品 GMV 排名前 5 的客户州是哪些？",
    "整体延迟交付率是多少？",
    "高价值沉睡客户有多少人？他们累计贡献了多少 GMV？",
]

if not st.session_state.messages:
    st.markdown("#### 试试这样问")
    cols = st.columns(2)
    for i, sq in enumerate(sample_questions):
        if cols[i % 2].button(sq, key=f"sample_{i}", width="stretch"):
            st.session_state.pending_question = sq
            st.rerun()
    if provider == "llm":
        if api_key:
            st.success("已检测到 API Key。直接在下方输入问题即可开始。")
        else:
            st.info("当前未配置 LLM API Key。请在左侧输入临时 Key，或设置环境变量 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL` 后启动。没有 Key 时也可切换到“规则演示（非 LLM）”体验完整界面与只读护栏。")
            st.code("$env:LLM_API_KEY='你的Key'\n$env:LLM_BASE_URL='https://api.deepseek.com'\n$env:LLM_MODEL='deepseek-chat'\nstreamlit run app/ai_assistant.py", language="powershell")

for m in st.session_state.messages:
    with st.chat_message("user"):
        st.markdown(m["question"])
    with st.chat_message("assistant"):
        render_assistant(m["answer"])
        tag = "真实 LLM" if m["answer"].get("provider") == "llm" else "非 LLM 规则演示"
        model_shown = m["answer"].get("llm_model") or ""
        st.caption(f"{tag} · {model_shown} · 第 {m['answer'].get('attempts', 0)} 次生成")

question = st.chat_input("用中文问一个 Olist 经营数据问题，例如：2018 年每月 GMV 环比增长率是多少？")
pending = st.session_state.pop("pending_question", None)
if pending:
    question = pending

if question:
    st.session_state.messages.append({"question": question, "answer": {"action": "clarify", "message": "正在分析…", "provider": provider}})
    # Avoid displaying the temporary placeholder in this run: replace after answer.
    with st.spinner("正在检索指标口径、生成并校验 SQL…"):
        try:
            if provider == "rule":
                ans = rule_answer(question, engine)
            else:
                if not api_key:
                    ans = AssistantAnswer(question=question, action="refuse", message="尚未配置 LLM API Key，无法调用真实模型。请在左侧输入 Key、设置环境变量，或切换到规则演示（非 LLM）。")
                else:
                    client = OpenAICompatibleClient(api_key=api_key, base_url=base_url.strip() or None, model=model.strip() or None)
                    assistant = DataAnalystAssistant(llm=client, engine=engine, max_repairs=1)
                    ans = assistant.answer(question)
        except LLMConfigError as exc:
            ans = AssistantAnswer(question=question, action="error", message=str(exc))
        except Exception as exc:  # UI boundary: keep app alive; never expose secrets.
            ans = AssistantAnswer(question=question, action="error", message=f"请求处理异常：{type(exc).__name__}: {str(exc)[:180]}")
    st.session_state.messages[-1]["answer"] = answer_to_message(ans, provider)
    st.rerun()

st.markdown('<div class="footer">Olist AI Analyst · 只读语义层 + AST 护栏 + 指标口径检索 · 结果均来自真实查询执行，不预置答案 · 观察性数据，不做因果或投资建议</div>', unsafe_allow_html=True)
