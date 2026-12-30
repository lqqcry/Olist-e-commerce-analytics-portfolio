#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Olist 经营与履约体验交互看板（Streamlit + Plotly + DuckDB）。

运行:
    streamlit run app/dashboard.py

数据来源：由 dbt 构建的 data/olist.duckdb 集市（只读）。
"""
from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.environ.get("OLIST_DB_PATH", ROOT / "data" / "olist.duckdb"))
MODEL_PATH = ROOT / "reports" / "model_results" / "delivery_review_model.json"

NAVY, TEAL, AMBER, RED, GREY, LIGHT = "#1f3a5f", "#2a9d8f", "#e9a23b", "#c94c4c", "#8d99ae", "#e8eef5"

st.set_page_config(
    page_title="Olist 经营与履约体验看板",
    page_icon="📦",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .block-container { padding-top: 1.4rem; padding-bottom: 2.5rem; max-width: 1500px; }
    [data-testid="stMetric"] { background: #ffffff; border: 1px solid #e3e9f0; border-radius: 12px;
        padding: 14px 16px; box-shadow: 0 1px 4px rgba(31,58,95,.06); }
    [data-testid="stMetricLabel"] { color: #51627a; }
    .hero { background: linear-gradient(120deg,#1f3a5f 0%,#2b5c78 60%,#2a9d8f 100%);
        color: white; padding: 26px 30px; border-radius: 16px; margin-bottom: 18px; }
    .hero h1 { color: white; margin: 0; font-size: 2rem; letter-spacing: .2px; }
    .hero p { color: #dbe8f3; margin: 8px 0 0 0; font-size: .98rem; }
    .callout { background:#fff8e8; border-left:4px solid #e9a23b; padding:12px 16px; border-radius:8px; color:#5a471a; }
    .good { background:#ecf8f5; border-left:4px solid #2a9d8f; padding:12px 16px; border-radius:8px; color:#1d5148; }
    .footer { color:#738196; font-size:.82rem; margin-top:20px; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def get_con():
    return duckdb.connect(str(DB_PATH), read_only=True)


def query(sql: str, params: tuple | list | None = None) -> pd.DataFrame:
    return get_con().execute(sql, list(params or [])).fetchdf()


def ph(n: int) -> str:
    return ",".join("?" for _ in range(n))


def money(v: float) -> str:
    return f"R$ {v:,.0f}"


def base_layout(fig: go.Figure, height: int = 380) -> go.Figure:
    fig.update_layout(
        template="plotly_white",
        height=height,
        margin=dict(l=12, r=12, t=44, b=12),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Arial, Microsoft YaHei, sans-serif", color="#24364b", size=12),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor="white"),
    )
    fig.update_xaxes(showgrid=False, linecolor="#cbd5e1")
    fig.update_yaxes(gridcolor="#e8edf3", zeroline=False)
    return fig


if not DB_PATH.exists():
    st.error("找不到 `data/olist.duckdb`。请先运行 `python scripts/download_olist.py`、`python scripts/build_raw_db.py`，再在 `warehouse/` 下执行 `dbt build`。")
    st.stop()


# ------------------------------------------------------------------ filters
FILTER_SQL = " o.order_status='delivered' AND o.is_valid_delivery_timing AND o.purchase_date BETWEEN ? AND ? AND o.customer_state IN ({}) "


@st.cache_data(show_spinner=False)
def filter_options():
    bounds = query("""
        SELECT MIN(purchase_date) AS min_date, MAX(purchase_date) AS max_date
        FROM marts.fct_orders WHERE order_status='delivered' AND is_valid_delivery_timing
    """).iloc[0]
    states = query("""
        SELECT DISTINCT customer_state FROM marts.fct_orders
        WHERE order_status='delivered' AND is_valid_delivery_timing ORDER BY 1
    """)["customer_state"].tolist()
    return bounds, states


@st.cache_data(show_spinner=False)
def kpi_data(start: date, end: date, states: tuple[str, ...]):
    sql = f"""
        SELECT COUNT(*) AS delivered_orders, SUM(gmv_brl)::DOUBLE AS gmv_brl, SUM(freight_brl)::DOUBLE AS freight_brl,
               SUM(item_count) AS units, COUNT(DISTINCT customer_unique_id) AS buyers,
               COUNT(*) FILTER (WHERE is_late_delivery) AS late_orders,
               COUNT(*) FILTER (WHERE is_valid_delivery_timing) AS timing_orders,
               SUM(gmv_brl) FILTER (WHERE is_late_delivery)::DOUBLE AS late_gmv_brl,
               COUNT(latest_review_score) AS reviewed_orders,
               AVG(latest_review_score)::DOUBLE AS avg_review_score,
               COUNT(*) FILTER (WHERE latest_review_score <= 2) AS low_review_orders
        FROM marts.fct_orders
        WHERE order_status='delivered' AND is_valid_delivery_timing
          AND purchase_date BETWEEN ? AND ? AND customer_state IN ({ph(len(states))})
    """
    return query(sql, [start, end, *states]).iloc[0].to_dict()


@st.cache_data(show_spinner=False)
def monthly_data(start: date, end: date, states: tuple[str, ...]):
    sql = f"""
        SELECT CAST(DATE_TRUNC('month', purchase_date) AS DATE) AS month,
               COUNT(*) AS orders_n, SUM(gmv_brl)::DOUBLE AS gmv_brl,
               COUNT(*) FILTER (WHERE is_late_delivery) AS late_orders,
               COUNT(*) FILTER (WHERE is_valid_delivery_timing) AS timing_orders,
               AVG(latest_review_score)::DOUBLE AS avg_review_score,
               COUNT(latest_review_score) AS reviewed_orders,
               COUNT(*) FILTER (WHERE latest_review_score <= 2) AS low_review_orders
        FROM marts.fct_orders
        WHERE order_status='delivered' AND is_valid_delivery_timing
          AND purchase_date BETWEEN ? AND ? AND customer_state IN ({ph(len(states))})
        GROUP BY 1 ORDER BY 1
    """
    df = query(sql, [start, end, *states])
    for c in ("gmv_brl", "orders_n", "late_orders", "timing_orders", "avg_review_score", "reviewed_orders", "low_review_orders"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    df["late_rate_pct"] = 100 * df["late_orders"] / df["timing_orders"].replace(0, pd.NA)
    df["low_review_rate_pct"] = 100 * df["low_review_orders"] / df["reviewed_orders"].replace(0, pd.NA)
    return df


@st.cache_data(show_spinner=False)
def category_data(start: date, end: date, states: tuple[str, ...]):
    sql = f"""
        SELECT i.category_display, SUM(i.item_price_brl)::DOUBLE AS gmv_brl, COUNT(DISTINCT i.order_id) AS orders_n
        FROM marts.fct_order_items i
        JOIN marts.fct_orders o ON o.order_id=i.order_id AND o.order_status='delivered'
        WHERE i.order_status='delivered' AND o.is_valid_delivery_timing
          AND o.purchase_date BETWEEN ? AND ? AND o.customer_state IN ({ph(len(states))})
        GROUP BY 1 ORDER BY gmv_brl DESC
    """
    return query(sql, [start, end, *states])


@st.cache_data(show_spinner=False)
def delivery_rows(start: date, end: date, states: tuple[str, ...]):
    sql = f"""
        SELECT is_late_delivery, COUNT(*) AS orders_n, COUNT(latest_review_score) AS reviewed_n,
               AVG(latest_review_score)::DOUBLE AS avg_review_score,
               COUNT(*) FILTER (WHERE latest_review_score <= 2) AS low_review_n
        FROM marts.fct_orders
        WHERE order_status='delivered' AND is_valid_delivery_timing
          AND purchase_date BETWEEN ? AND ? AND customer_state IN ({ph(len(states))})
        GROUP BY 1 ORDER BY 1
    """
    df = query(sql, [start, end, *states])
    df["low_review_pct"] = 100 * df["low_review_n"] / df["reviewed_n"].replace(0, pd.NA)
    return df


@st.cache_data(show_spinner=False)
def severity_data(start: date, end: date, states: tuple[str, ...]):
    sql = f"""
        SELECT CASE WHEN is_late_delivery = false THEN '准时/提前'
                    WHEN delivery_days_vs_estimate <= 3 THEN '延迟 1–3 天'
                    WHEN delivery_days_vs_estimate <= 7 THEN '延迟 4–7 天'
                    WHEN delivery_days_vs_estimate <= 14 THEN '延迟 8–14 天'
                    ELSE '延迟 15 天+' END AS bucket,
               CASE WHEN is_late_delivery = false THEN 0 WHEN delivery_days_vs_estimate <= 3 THEN 1
                    WHEN delivery_days_vs_estimate <= 7 THEN 2 WHEN delivery_days_vs_estimate <= 14 THEN 3 ELSE 4 END AS sort_order,
               COUNT(*) AS orders_n, COUNT(latest_review_score) AS reviewed_n,
               AVG(latest_review_score)::DOUBLE AS avg_review_score,
               COUNT(*) FILTER (WHERE latest_review_score <= 2) AS low_review_n
        FROM marts.fct_orders
        WHERE order_status='delivered' AND is_valid_delivery_timing
          AND purchase_date BETWEEN ? AND ? AND customer_state IN ({ph(len(states))})
        GROUP BY 1,2 ORDER BY 2
    """
    df = query(sql, [start, end, *states])
    df["low_review_pct"] = 100 * df["low_review_n"] / df["reviewed_n"].replace(0, pd.NA)
    return df


@st.cache_data(show_spinner=False)
def state_data(start: date, end: date, states: tuple[str, ...]):
    sql = f"""
        SELECT customer_state, COUNT(*) AS orders_n,
               COUNT(*) FILTER (WHERE is_late_delivery) AS late_orders,
               100.0 * AVG(CAST(is_late_delivery AS INTEGER)) AS late_rate_pct,
               SUM(CASE WHEN is_late_delivery THEN gmv_brl ELSE 0 END)::DOUBLE AS late_gmv_brl,
               AVG(delivery_days_estimated)::DOUBLE AS avg_estimated_days,
               100.0 * COUNT(*) FILTER (WHERE latest_review_score <= 2) / NULLIF(COUNT(latest_review_score), 0) AS low_review_pct
        FROM marts.fct_orders
        WHERE order_status='delivered' AND is_valid_delivery_timing
          AND purchase_date BETWEEN ? AND ? AND customer_state IN ({ph(len(states))})
        GROUP BY 1 ORDER BY late_orders DESC
    """
    return query(sql, [start, end, *states])


@st.cache_data(show_spinner=False)
def rfm_data():
    return query("""
        WITH agg AS (
            SELECT customer_unique_id, DATEDIFF('day', MAX(purchase_date), DATE '2018-08-29') AS recency_days,
                   COUNT(*) AS frequency, SUM(gmv_brl) AS monetary_brl
            FROM marts.fct_orders WHERE order_status='delivered' GROUP BY customer_unique_id
        ),
        scored AS (
            SELECT *,
                   GREATEST(1, CAST(CEIL(PERCENT_RANK() OVER (ORDER BY recency_days DESC) * 5) AS INTEGER)) AS r_score,
                   GREATEST(1, CAST(CEIL(PERCENT_RANK() OVER (ORDER BY frequency) * 5) AS INTEGER)) AS f_score,
                   GREATEST(1, CAST(CEIL(PERCENT_RANK() OVER (ORDER BY monetary_brl) * 5) AS INTEGER)) AS m_score
            FROM agg
        ),
        segmented AS (
            SELECT *,
                   CASE WHEN m_score=5 AND r_score<=2 THEN '高价值沉睡客户'
                        WHEN m_score=5 AND f_score>=2 THEN '高价值复购客户'
                        WHEN m_score=5 THEN '高价值低频客户'
                        WHEN r_score>=4 THEN '近期普通客户'
                        WHEN r_score<=2 THEN '沉睡普通客户'
                        ELSE '一般活跃普通客户' END AS segment
            FROM scored
        )
        SELECT segment, COUNT(*) AS customers, ROUND(AVG(recency_days),1)::DOUBLE AS avg_recency_days,
               ROUND(AVG(frequency),2)::DOUBLE AS avg_orders, ROUND(AVG(monetary_brl),2)::DOUBLE AS avg_monetary_brl,
               ROUND(SUM(monetary_brl),2)::DOUBLE AS total_gmv_brl,
               ROUND(100.0*SUM(monetary_brl)/SUM(SUM(monetary_brl)) OVER (),2)::DOUBLE AS gmv_share_pct,
               ROUND(100.0*COUNT(*)/SUM(COUNT(*)) OVER (),2)::DOUBLE AS customer_share_pct
        FROM segmented GROUP BY segment ORDER BY total_gmv_brl DESC
    """)


@st.cache_data(show_spinner=False)
def customer_overview():
    return query("""
        WITH c AS (
            SELECT customer_unique_id, COUNT(*) AS orders_n, SUM(gmv_brl) AS gmv FROM marts.fct_orders
            WHERE order_status='delivered' GROUP BY 1
        ),
        conc AS (
            SELECT customer_unique_id, gmv, GREATEST(1, CAST(CEIL(PERCENT_RANK() OVER (ORDER BY gmv) * 5) AS INTEGER)) AS m_score FROM c
        )
        SELECT (SELECT COUNT(*) FROM c) AS customers,
               (SELECT COUNT(*) FROM c WHERE orders_n>=2) AS repeat_customers,
               (SELECT ROUND(100.0*COUNT(*) FILTER (WHERE orders_n>=2)/COUNT(*),2) FROM c)::DOUBLE AS repeat_rate_pct,
               (SELECT ROUND(100.0*SUM(gmv) FILTER (WHERE m_score=5)/SUM(gmv),2) FROM conc)::DOUBLE AS top20_gmv_share_pct
    """).iloc[0].to_dict()


# ------------------------------------------------------------------ sidebar
bounds, all_states = filter_options()
min_date, max_date = pd.Timestamp(bounds["min_date"]).date(), pd.Timestamp(bounds["max_date"]).date()

with st.sidebar:
    st.markdown("## 📦 Olist Analytics")
    st.caption("真实公开电商数据 · 经营与履约体验")
    st.markdown("### 筛选条件")
    picked = st.date_input("下单日期区间", value=(date(2017, 1, 1), max_date), min_value=min_date, max_value=max_date, format="YYYY-MM-DD")
    if isinstance(picked, (tuple, list)):
        start_date, end_date = (picked[0], picked[1]) if len(picked) == 2 else (picked[0], picked[0])
    else:
        start_date = end_date = picked
    states_picked = st.multiselect("客户州", options=all_states, default=all_states)
    st.caption("全局筛选作用于「经营概览」与「履约体验」；客户价值 RFM 固定为全量已送达快照。")
    st.divider()
    st.markdown("### 口径")
    st.markdown("- 范围：**已送达（delivered）**订单\n- GMV：商品金额，**不含运费**\n- 金额单位：**BRL**\n- 评论：每单最新回复一条\n- 延迟：实际送达时间 > 预计送达时间")
    st.divider()
    st.caption("数据来源：Brazilian E-Commerce Public Dataset by Olist\n许可：CC BY-NC-SA 4.0\n仅用于非商业学习与作品展示。")

if not states_picked:
    st.warning("请至少选择一个客户州。")
    st.stop()
if start_date > end_date:
    st.error("开始日期不能晚于结束日期。")
    st.stop()

states_tuple = tuple(states_picked)

st.markdown(
    """
    <div class="hero">
      <h1>Olist 电商经营与履约体验看板</h1>
      <p>真实交易数据 · 数仓集市驱动 · 从经营规模到客户价值与配送体验</p>
    </div>
    """,
    unsafe_allow_html=True,
)

k = kpi_data(start_date, end_date, states_tuple)
late_rate = 0.0 if not k["timing_orders"] else 100 * k["late_orders"] / k["timing_orders"]
low_review_rate = 0.0 if not k["reviewed_orders"] else 100 * k["low_review_orders"] / k["reviewed_orders"]
aov = 0.0 if not k["delivered_orders"] else k["gmv_brl"] / k["delivered_orders"]

tab_overview, tab_delivery, tab_customers, tab_about = st.tabs(["📈 经营概览", "🚚 履约体验", "👥 客户价值", "📚 口径与说明"])

# ================================================================== overview
with tab_overview:
    st.caption(f"当前筛选：{start_date} 至 {end_date} · {len(states_tuple)} 个客户州 · 已送达且时效有效的订单")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("商品 GMV（BRL）", money(k["gmv_brl"]))
    c2.metric("已送达订单", f"{int(k['delivered_orders']):,}")
    c3.metric("客单价 AOV", f"R$ {aov:,.2f}")
    c4.metric("延迟率", f"{late_rate:.2f}%", help="延迟订单 / 有效送达时间订单")
    c5.metric("平均评分（1–5）", f"{k['avg_review_score']:.2f}" if pd.notna(k["avg_review_score"]) else "—")

    m = monthly_data(start_date, end_date, states_tuple)
    if m.empty:
        st.info("当前筛选范围内暂无数据。")
    else:
        m["month_label"] = pd.to_datetime(m["month"]).dt.strftime("%Y-%m")
        col_a, col_b = st.columns([1.35, 1])
        with col_a:
            fig = make_subplots(specs=[[{"secondary_y": True}]])
            fig.add_trace(go.Bar(x=m["month_label"], y=m["gmv_brl"], name="商品 GMV（BRL）", marker_color=NAVY, hovertemplate="%{x}<br>GMV: R$ %{y:,.0f}<extra></extra>"), secondary_y=False)
            fig.add_trace(go.Scatter(x=m["month_label"], y=m["orders_n"], name="已送达订单", mode="lines+markers", line=dict(color=AMBER, width=3), marker=dict(size=7), hovertemplate="%{x}<br>订单: %{y:,.0f}<extra></extra>"), secondary_y=True)
            fig.update_layout(title="月度 GMV 与订单数")
            fig.update_yaxes(title_text="GMV（BRL）", secondary_y=False, gridcolor="#e8edf3")
            fig.update_yaxes(title_text="订单数", secondary_y=True, showgrid=False)
            base_layout(fig, 390)
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        with col_b:
            top = category_data(start_date, end_date, states_tuple).head(10).sort_values("gmv_brl")
            fig = go.Figure(go.Bar(
                x=top["gmv_brl"], y=top["category_display"], orientation="h", marker_color=TEAL,
                text=[f"R$ {v/1000:,.0f}k" for v in top["gmv_brl"]], textposition="outside",
                hovertemplate="%{y}<br>GMV: R$ %{x:,.0f}<extra></extra>",
            ))
            fig.update_layout(title="GMV Top 10 品类（商品金额，不含运费）")
            fig.update_xaxes(showgrid=True, gridcolor="#e8edf3")
            base_layout(fig, 390)
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

        st.markdown("### 月度明细")
        show = m[["month_label", "orders_n", "gmv_brl", "late_orders", "late_rate_pct", "avg_review_score", "low_review_rate_pct"]].copy()
        show.columns = ["月份", "已送达订单", "GMV（BRL）", "延迟订单", "延迟率%", "平均评分", "低评分率%"]
        st.dataframe(
            show.style.format({"已送达订单": "{:,.0f}", "GMV（BRL）": "R$ {:,.2f}", "延迟订单": "{:,.0f}", "延迟率%": "{:.2f}%", "平均评分": "{:.2f}", "低评分率%": "{:.2f}%"}),
            hide_index=True, width="stretch",
        )
        st.markdown(
            '<div class="callout">时间边界提醒：已送达订单最晚下单日为 2018-08-29，原始订单记录延伸至 2018-10-17。较晚下单的订单尚未送达，因此时间序列末端受右删失影响，不能把最后一个月的变化直接当作经营下滑。</div>',
            unsafe_allow_html=True,
        )

# ================================================================== delivery
with tab_delivery:
    dr = delivery_rows(start_date, end_date, states_tuple)
    ontime = dr[dr["is_late_delivery"] == False]  # noqa: E712
    late = dr[dr["is_late_delivery"] == True]     # noqa: E712
    st.markdown("### 延迟交付与客户满意度")
    st.caption("范围：当前筛选下的已送达且时效有效订单；评分指标仅对有评论的订单计算。")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("延迟率", f"{late_rate:.2f}%", help="延迟订单 / 有效送达时间订单")
    c2.metric("延迟订单", f"{int(k['late_orders']):,}")
    c3.metric("低评分率：准时/提前", f"{ontime['low_review_pct'].iloc[0]:.2f}%" if len(ontime) else "—")
    c4.metric("低评分率：延迟", f"{late['low_review_pct'].iloc[0]:.2f}%" if len(late) else "—")
    c5.metric("平均评分：准时 → 延迟", f"{ontime['avg_review_score'].iloc[0]:.2f} → {late['avg_review_score'].iloc[0]:.2f}" if len(late) and len(ontime) else "—")

    if len(ontime) and len(late):
        gap = late["low_review_pct"].iloc[0] - ontime["low_review_pct"].iloc[0]
        st.markdown(f'<div class="callout">在当前筛选范围内，延迟订单的低评分率比准时/提前订单高 <b>{gap:.2f} 个百分点</b>。这是描述性差异；下面给出延迟严重度、地区热点以及报告中的调整后观察性模型结果。</div>', unsafe_allow_html=True)

    col_a, col_b = st.columns([1.05, 1])
    with col_a:
        sev = severity_data(start_date, end_date, states_tuple)
        colors = [TEAL, "#f2c14e", "#ed9b40", "#d95f4b", RED][: len(sev)]
        fig = go.Figure(go.Bar(
            x=sev["bucket"], y=sev["low_review_pct"], marker_color=colors,
            text=[f"{v:.1f}%<br>n={int(n):,}" for v, n in zip(sev["low_review_pct"], sev["reviewed_n"])],
            textposition="outside", cliponaxis=False, hovertemplate="%{x}<br>低评分率: %{y:.2f}%<extra></extra>",
        ))
        fig.update_layout(title="延迟越久，低评分率越高（1–2 星）", yaxis_title="低评分率 %", yaxis_range=[0, 105])
        base_layout(fig, 390)
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    with col_b:
        fig = go.Figure()
        for label, row, color in [("准时/提前", ontime, TEAL), ("延迟", late, RED)]:
            if len(row):
                fig.add_trace(go.Bar(name=label, x=["低评分率 %", "平均评分（右轴）"], y=[row["low_review_pct"].iloc[0], row["avg_review_score"].iloc[0] * 20], marker_color=color, width=0.35, text=[f"{row['low_review_pct'].iloc[0]:.1f}%", f"{row['avg_review_score'].iloc[0]:.2f}"], textposition="outside"))
        fig.update_layout(title="评分对比（平均分已×20 仅用于同图展示）", barmode="group", yaxis_range=[0, 110])
        base_layout(fig, 390)
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    st.markdown("### 哪些州需要先关注")
    sd = state_data(start_date, end_date, states_tuple).copy()
    if not sd.empty:
        sd["bubble"] = (sd["late_gmv_brl"].clip(lower=1) ** 0.5) * 0.34
        sd["late_rate_pct"] = pd.to_numeric(sd["late_rate_pct"], errors="coerce").fillna(0)
        sd["orders_n"] = pd.to_numeric(sd["orders_n"], errors="coerce").fillna(0)
        fig = go.Figure(go.Scatter(
            x=sd["late_rate_pct"], y=sd["orders_n"], mode="markers+text", text=sd["customer_state"], textposition="top center",
            textfont=dict(size=11, color=NAVY),
            marker=dict(size=sd["bubble"].clip(6, 42), color=sd["late_rate_pct"], colorscale=[[0, "#f6d5c8"], [0.5, "#e58d74"], [1, "#a92e2e"]], showscale=True, colorbar=dict(title="延迟率%", thickness=12), opacity=0.82, line=dict(width=1, color="#a92e2e")),
            customdata=list(zip(sd["late_orders"], sd["late_gmv_brl"], sd["low_review_pct"])),
            hovertemplate="%{text}<br>已送达订单: %{y:,}<br>延迟率: %{x:.2f}%<br>延迟订单: %{customdata[0]:,}<br>延迟订单GMV: R$ %{customdata[1]:,.0f}<br>低评分率: %{customdata[2]:.2f}%<extra></extra>",
        ))
        fig.add_vline(x=late_rate, line_dash="dash", line_color=GREY, annotation_text=f"筛选范围延迟率 {late_rate:.2f}%", annotation_position="top right")
        fig.update_layout(title="州级延迟热点：单量（对数轴）vs 延迟率，气泡大小≈延迟订单 GMV", xaxis_title="延迟率 %", yaxis_title="已送达订单数（对数轴）", yaxis_type="log")
        base_layout(fig, 500)
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        st.dataframe(
            sd[["customer_state", "orders_n", "late_orders", "late_rate_pct", "late_gmv_brl", "low_review_pct"]].style.format({"orders_n": "{:,.0f}", "late_orders": "{:,.0f}", "late_rate_pct": "{:.2f}%", "late_gmv_brl": "R$ {:,.2f}", "low_review_pct": "{:.2f}%"}),
            hide_index=True, width="stretch",
        )

    st.markdown("### 调整后关联（来自可复现报告模型）")
    if MODEL_PATH.exists():
        mr = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
        st.markdown(
            f'<div class="good"><b>观察性 logistic 回归结论：</b>在 2017-01 至 2018-08 下单、delivered 且时效有效、有订单级评论的 {int(mr["n"]):,} 单中，控制金额、运费、件数、卖家数、预计时效、分期、客户州、主品类与下单月份后，延迟交付的调整后优势比 <b>OR = {mr["adjusted_odds_ratio_late"]:.2f}</b>（95% CI {mr["adjusted_or_ci_low"]:.2f}–{mr["adjusted_or_ci_high"]:.2f}，p&lt;0.001）；标准化预测低评分风险从 {mr["standardized_low_review_risk_if_ontime_pct"]:.2f}% 升至 {mr["standardized_low_review_risk_if_late_pct"]:.2f}%（风险差 +{mr["standardized_risk_difference_pp"]:.2f}pp）。<br><b>注意：这是观察性关联，不是因果效应；</b>该模型结论使用固定研究样本，不随上方交互筛选变化。</div>',
            unsafe_allow_html=True,
        )
    else:
        st.info("尚未找到模型结果 JSON；运行 `python analysis/delivery_experience_model.py` 后可见调整后关联。")
    st.caption("延迟率与低评分率不是同一分母：延迟率分母为有有效送达时间的已送达订单；低评分率分母为其中有评论的订单。")

# ================================================================== customers
with tab_customers:
    st.markdown("### 客户价值与 RFM 分层")
    st.caption("固定口径：全量已送达订单；真实客户 customer_unique_id；快照 2018-08-29；不随上方日期/州筛选变化。")
    co = customer_overview()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("已送达买家", f"{int(co['customers']):,}")
    c2.metric("复购买家（≥2 单）", f"{int(co['repeat_customers']):,}")
    c3.metric("复购客户占比", f"{co['repeat_rate_pct']:.2f}%")
    c4.metric("Top 20% 客户 GMV 占比", f"{co['top20_gmv_share_pct']:.2f}%")

    rfm = rfm_data()
    order = ["高价值沉睡客户", "高价值复购客户", "高价值低频客户", "近期普通客户", "一般活跃普通客户", "沉睡普通客户"]
    rfm["sort"] = rfm["segment"].map({s: i for i, s in enumerate(order)})
    rfm = rfm.sort_values("sort")
    fig = go.Figure()
    fig.add_trace(go.Bar(y=rfm["segment"], x=rfm["customer_share_pct"], name="客户占比 %", orientation="h", marker_color=GREY, text=[f"{v:.1f}%" for v in rfm["customer_share_pct"]], textposition="outside"))
    fig.add_trace(go.Bar(y=rfm["segment"], x=rfm["gmv_share_pct"], name="GMV 占比 %", orientation="h", marker_color=RED, text=[f"{v:.1f}%" for v in rfm["gmv_share_pct"]], textposition="outside"))
    fig.update_layout(title="RFM 分层：客户人数占比 vs 历史 GMV 占比", barmode="group", xaxis_title="占比 %", xaxis_range=[0, 38], yaxis=dict(autorange="reversed"))
    base_layout(fig, 460)
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    display = rfm[["segment", "customers", "customer_share_pct", "avg_recency_days", "avg_orders", "avg_monetary_brl", "total_gmv_brl", "gmv_share_pct"]].copy()
    display.columns = ["分层", "客户数", "客户占比%", "平均最近间隔(天)", "平均订单数", "平均累计GMV(BRL)", "GMV合计(BRL)", "GMV占比%"]
    st.dataframe(display.style.format({"客户数": "{:,.0f}", "客户占比%": "{:.2f}%", "平均最近间隔(天)": "{:.1f}", "平均订单数": "{:.2f}", "平均累计GMV(BRL)": "R$ {:,.2f}", "GMV合计(BRL)": "R$ {:,.2f}", "GMV占比%": "{:.2f}%"}), hide_index=True, width="stretch")
    st.markdown(
        '<div class="good"><b>优先级建议：</b>7,478 位高价值沉睡客户仅占客户 8.01%，却对应 23.15% 的历史 GMV，平均距快照约 394.6 天未下单；10,080 位高价值低频客户占客户 10.80%、历史 GMV 30.35%。建议对前者设计分层召回实验，对后者做第二单激活，并用随机对照验证增量效果。</div>',
        unsafe_allow_html=True,
    )
    st.markdown("#### RFM 规则")
    st.markdown("- R 分：离快照最近一次下单天数，越近分越高；F 分：已送达订单数；M 分：累计商品 GMV。\n- 采用 `PERCENT_RANK` 映射 1–5 分，相同值同分，避免 `NTILE` 随机拆分大量同值客户。\n- M=5 定义为累计 GMV 前约 20% 的高价值客户（18,502 人）。\n- 分层按优先级互斥判定：高价值沉睡 → 高价值复购 → 高价值低频 → 近期普通 → 沉睡普通 → 一般活跃普通。\n- “沉睡”是相对 2018-08-29 快照的 R 分档，不是对当前时点的流失预测；历史 GMV 也不是召回带来的增量收益。")

# ================================================================== about
with tab_about:
    st.markdown("### 指标口径")
    st.markdown(
        """
| 指标 | 定义 | 注意 |
|---|---|---|
| 分析范围 | `order_status = 'delivered'` 且 `is_valid_delivery_timing` | 已实现经营口径；不含取消/未完成/无有效送达时间订单 |
| 商品 GMV | 订单行项目 `SUM(price)` | 不含运费；不是平台收入或利润；支付表不替代 GMV |
| 客单价 AOV | 商品 GMV / 已送达订单数 | 不含运费口径 |
| 延迟 | 实际送达时间严格晚于预计送达时间 | 预计时间为当日 00:00；按自然日口径的敏感性见报告 |
| 低评分率 | 1–2 星订单 / 有评论的已送达订单 | 每单取最新回复评论；延迟率与低评分率分母不同 |
| 复购买家 | 已送达订单数 ≥2 的 `customer_unique_id` | 不用 `customer_id`（与订单一一对应）；受数据窗口右删失影响 |
        """
    )
    st.markdown("### 数据与可信度")
    st.markdown(
        """
- 数据：Olist 巴西电商真实匿名公开数据（2016-09 至 2018-10 下单），许可 **CC BY-NC-SA 4.0**，仅用于非商业学习与作品展示。
- 数仓：DuckDB + dbt，raw → staging → intermediate → marts；22 个模型、94 项数据测试全部通过。
- 数据质量：547 单多条评论、202 单评分冲突已按订单去重并做敏感性；8 个 delivered 订单缺失送达时间，不进入延迟率分母；邮编坐标先聚合再使用。
- 右删失：已送达订单最晚下单日 2018-08-29；靠近截止时间的订单可能尚未送达，趋势末端需谨慎。
- 本看板是描述性分析与观察性模型展示；**关联不等于因果**。
        """
    )
    st.markdown("### 复现命令")
    st.code("""cd olist-flagship
python scripts/download_olist.py
python scripts/build_raw_db.py
cd warehouse && dbt build --single-threaded && cd ..
python analysis/delivery_experience_model.py
python analysis/run_business_analysis.py
streamlit run app/dashboard.py""", language="bash")
    st.markdown("### 报告与代码")
    st.markdown("- 分析报告：[reports/business_analysis_report.md](reports/business_analysis_report.md)\n- 数仓设计：[docs/warehouse_design.md](docs/warehouse_design.md)\n- 数据质量：[docs/raw_quality_findings.md](docs/raw_quality_findings.md)")

st.markdown('<div class="footer">Olist Analytics Flagship · 数据源 Olist（CC BY-NC-SA 4.0）· 所有指标由本地 DuckDB marts 实时查询 · 仅用于非商业学习与作品展示</div>', unsafe_allow_html=True)
