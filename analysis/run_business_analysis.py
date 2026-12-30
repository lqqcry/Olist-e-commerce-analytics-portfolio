#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reproduce the descriptive business analyses, tables, and report figures.

Reads only the marts built by dbt (data/olist.duckdb, read-only) and writes:
  reports/figures/*.png
  reports/tables/*.csv
  reports/metrics/business_kpis.json

Usage:
    python analysis/run_business_analysis.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "olist.duckdb"
FIG = ROOT / "reports" / "figures"
TAB = ROOT / "reports" / "tables"
MET = ROOT / "reports" / "metrics"
for d in (FIG, TAB, MET):
    d.mkdir(parents=True, exist_ok=True)

NAVY, TEAL, AMBER, RED, GREY, LIGHT = "#1f3a5f", "#2a9d8f", "#e9a23b", "#c94c4c", "#8d99ae", "#e8eef5"
plt.rcParams.update({
    "figure.dpi": 130,
    "savefig.dpi": 160,
    "font.family": "DejaVu Sans",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.titleweight": "bold",
    "axes.labelsize": 10,
    "axes.titlesize": 12,
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
    "axes.grid": True,
    "grid.alpha": 0.18,
    "grid.linestyle": "--",
})

con = duckdb.connect(str(DB), read_only=True)


def q(sql: str) -> pd.DataFrame:
    return con.execute(sql).fetchdf()


def save(fig, name: str) -> None:
    fig.tight_layout()
    fig.savefig(FIG / name, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# ---------------------------------------------------------------- descriptive tables
monthly = q("""
SELECT
    CAST(DATE_TRUNC('month', purchase_date) AS DATE) AS month,
    SUM(delivered_orders_n) AS delivered_orders,
    SUM(units_n) AS units,
    SUM(gmv_brl)::DOUBLE AS gmv_brl,
    SUM(freight_brl)::DOUBLE AS freight_brl,
    ROUND(SUM(gmv_brl) / SUM(delivered_orders_n), 2)::DOUBLE AS aov_brl,
    SUM(late_orders_n) AS late_orders,
    SUM(timing_measured_orders_n) AS timing_orders,
    ROUND(100.0 * SUM(late_orders_n) / SUM(timing_measured_orders_n), 2)::DOUBLE AS late_rate_pct,
    ROUND(SUM(reviewed_orders_n * avg_review_score) / SUM(reviewed_orders_n), 3)::DOUBLE AS avg_review_score,
    ROUND(100.0 * SUM(low_review_orders_n) / SUM(reviewed_orders_n), 2)::DOUBLE AS low_review_rate_pct
FROM marts.mart_daily_operations
WHERE purchase_date >= DATE '2017-01-01'
GROUP BY 1
HAVING SUM(delivered_orders_n) >= 100          -- guard against tiny/sparse partial months
ORDER BY 1
""")
monthly.to_csv(TAB / "monthly_operations.csv", index=False)

categories = q("""
SELECT category_display, orders_n, units_n, products_n, sellers_n, gmv_brl::DOUBLE AS gmv_brl,
       freight_brl::DOUBLE AS freight_brl, avg_item_price_brl::DOUBLE AS avg_item_price_brl,
       gmv_share_pct::DOUBLE AS gmv_share_pct
FROM marts.mart_category_performance ORDER BY gmv_brl DESC
""")
categories.to_csv(TAB / "category_performance.csv", index=False)

overall = q("""
SELECT
    SUM(delivered_orders_n) AS delivered_orders,
    SUM(units_n) AS units,
    SUM(gmv_brl)::DOUBLE AS gmv_brl,
    SUM(freight_brl)::DOUBLE AS freight_brl,
    ROUND(SUM(gmv_brl) / SUM(delivered_orders_n), 2)::DOUBLE AS aov_brl,
    SUM(late_orders_n) AS late_orders,
    SUM(timing_measured_orders_n) AS timing_orders,
    ROUND(100.0 * SUM(late_orders_n) / SUM(timing_measured_orders_n), 2)::DOUBLE AS late_rate_pct,
    SUM(reviewed_orders_n) AS reviewed_orders,
    ROUND(SUM(reviewed_orders_n * avg_review_score) / SUM(reviewed_orders_n), 3)::DOUBLE AS avg_review_score,
    ROUND(100.0 * SUM(low_review_orders_n) / SUM(reviewed_orders_n), 2)::DOUBLE AS low_review_rate_pct
FROM marts.mart_daily_operations
""").iloc[0].to_dict()

late_rows = q("""
SELECT is_late_delivery, COUNT(*) AS delivered_orders, COUNT(latest_review_score) AS reviewed_orders,
       ROUND(AVG(latest_review_score), 3)::DOUBLE AS avg_review_score,
       ROUND(100.0 * COUNT(*) FILTER (WHERE latest_review_score <= 2) / NULLIF(COUNT(latest_review_score), 0), 2)::DOUBLE AS low_review_rate_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE latest_review_score = 1) / NULLIF(COUNT(latest_review_score), 0), 2)::DOUBLE AS one_star_rate_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE latest_review_score = 5) / NULLIF(COUNT(latest_review_score), 0), 2)::DOUBLE AS five_star_rate_pct,
       ROUND(SUM(gmv_brl), 2)::DOUBLE AS gmv_brl
FROM marts.fct_orders
WHERE order_status = 'delivered' AND is_late_delivery IS NOT NULL
GROUP BY 1 ORDER BY 1
""")
late_rows.to_csv(TAB / "late_vs_ontime_reviews.csv", index=False)

severity = q("""
WITH x AS (
    SELECT
        CASE
            WHEN is_late_delivery = false THEN '0_on_time_or_early'
            WHEN delivery_days_vs_estimate <= 3 THEN '1_late_1_3d'
            WHEN delivery_days_vs_estimate <= 7 THEN '2_late_4_7d'
            WHEN delivery_days_vs_estimate <= 14 THEN '3_late_8_14d'
            ELSE '4_late_15d_plus'
        END AS bucket,
        CASE
            WHEN is_late_delivery = false THEN 0
            WHEN delivery_days_vs_estimate <= 3 THEN 1
            WHEN delivery_days_vs_estimate <= 7 THEN 2
            WHEN delivery_days_vs_estimate <= 14 THEN 3
            ELSE 4
        END AS sort_order,
        delivery_days_vs_estimate,
        latest_review_score
    FROM marts.fct_orders
    WHERE order_status = 'delivered' AND is_valid_delivery_timing
)
SELECT bucket, sort_order, COUNT(*) AS delivered_orders, COUNT(latest_review_score) AS reviewed_orders,
       ROUND(AVG(latest_review_score), 3)::DOUBLE AS avg_review_score,
       ROUND(100.0 * COUNT(*) FILTER (WHERE latest_review_score <= 2) / NULLIF(COUNT(latest_review_score), 0), 2)::DOUBLE AS low_review_rate_pct,
       ROUND(AVG(delivery_days_vs_estimate), 1)::DOUBLE AS avg_days_vs_estimate
FROM x GROUP BY bucket, sort_order ORDER BY sort_order
""")
severity.to_csv(TAB / "late_severity_vs_reviews.csv", index=False)

states = q("""
SELECT customer_state, COUNT(*) AS delivered_orders,
       SUM(CAST(is_late_delivery AS INTEGER)) AS late_orders,
       ROUND(100.0 * AVG(CAST(is_late_delivery AS INTEGER)), 2)::DOUBLE AS late_rate_pct,
       ROUND(SUM(CASE WHEN is_late_delivery THEN gmv_brl ELSE 0 END), 2)::DOUBLE AS late_gmv_brl,
       ROUND(AVG(delivery_days_estimated), 1)::DOUBLE AS avg_estimated_days,
       ROUND(100.0 * COUNT(*) FILTER (WHERE latest_review_score <= 2) / NULLIF(COUNT(latest_review_score), 0), 2)::DOUBLE AS low_review_rate_pct
FROM marts.fct_orders
WHERE order_status = 'delivered' AND is_valid_delivery_timing
  AND purchase_date BETWEEN DATE '2017-01-01' AND DATE '2018-08-29'
GROUP BY customer_state ORDER BY late_orders DESC
""")
states.to_csv(TAB / "state_delivery_hotspots.csv", index=False)

rfm = q("""
WITH agg AS (
    SELECT customer_unique_id,
           DATEDIFF('day', MAX(purchase_date), DATE '2018-08-29') AS recency_days,
           COUNT(*) AS frequency,
           SUM(gmv_brl) AS monetary_brl
    FROM marts.fct_orders
    WHERE order_status = 'delivered'
    GROUP BY customer_unique_id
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
           CASE
               WHEN m_score = 5 AND r_score <= 2 THEN '高价值沉睡客户'
               WHEN m_score = 5 AND f_score >= 2 THEN '高价值复购客户'
               WHEN m_score = 5 THEN '高价值低频客户'
               WHEN r_score >= 4 THEN '近期普通客户'
               WHEN r_score <= 2 THEN '沉睡普通客户'
               ELSE '一般活跃普通客户'
           END AS segment
    FROM scored
)
SELECT segment, COUNT(*) AS customers,
       ROUND(AVG(recency_days), 1)::DOUBLE AS avg_recency_days,
       ROUND(AVG(frequency), 2)::DOUBLE AS avg_orders,
       ROUND(AVG(monetary_brl), 2)::DOUBLE AS avg_monetary_brl,
       ROUND(SUM(monetary_brl), 2)::DOUBLE AS total_gmv_brl,
       ROUND(100.0 * SUM(monetary_brl) / SUM(SUM(monetary_brl)) OVER (), 2)::DOUBLE AS gmv_share_pct,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)::DOUBLE AS customer_share_pct
FROM segmented
GROUP BY segment
ORDER BY total_gmv_brl DESC
""")
rfm.to_csv(TAB / "rfm_segments.csv", index=False, encoding="utf-8-sig")

repeat_summary = q("""
WITH c AS (
    SELECT customer_unique_id, COUNT(*) AS delivered_orders, SUM(gmv_brl) AS customer_gmv
    FROM marts.fct_orders WHERE order_status = 'delivered' GROUP BY 1
)
SELECT COUNT(*) AS delivered_customers,
       SUM(CASE WHEN delivered_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
       ROUND(100.0 * SUM(CASE WHEN delivered_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2)::DOUBLE AS repeat_customer_rate_pct,
       ROUND(100.0 * SUM(CASE WHEN delivered_orders >= 2 THEN customer_gmv ELSE 0 END) / SUM(customer_gmv), 2)::DOUBLE AS repeat_customer_gmv_share_pct,
       ROUND(AVG(CASE WHEN delivered_orders >= 2 THEN customer_gmv END), 2)::DOUBLE AS avg_repeat_customer_gmv,
       ROUND(AVG(CASE WHEN delivered_orders = 1 THEN customer_gmv END), 2)::DOUBLE AS avg_onetime_customer_gmv
FROM c
""").iloc[0].to_dict()

concentration = q("""
WITH agg AS (
    SELECT customer_unique_id, SUM(gmv_brl) AS monetary_brl
    FROM marts.fct_orders WHERE order_status = 'delivered' GROUP BY 1
), scored AS (
    SELECT *, GREATEST(1, CAST(CEIL(PERCENT_RANK() OVER (ORDER BY monetary_brl) * 5) AS INTEGER)) AS m_score FROM agg
)
SELECT COUNT(*) FILTER (WHERE m_score = 5) AS top20_customers,
       ROUND(100.0 * SUM(monetary_brl) FILTER (WHERE m_score = 5) / SUM(monetary_brl), 2)::DOUBLE AS top20_gmv_share_pct
FROM scored
""").iloc[0].to_dict()

# ---------------------------------------------------------------- figures
x = np.arange(len(monthly))
labels = pd.to_datetime(monthly["month"]).dt.strftime("%Y-%m")

# Fig 1: monthly GMV and orders
fig, ax = plt.subplots(figsize=(10, 4.3))
ax.bar(x, monthly["gmv_brl"] / 1000, color=NAVY, alpha=0.9, label="Delivered GMV (BRL thousand)")
ax.set_ylabel("GMV (BRL thousand)")
ax.set_xticks(x, labels, rotation=45, ha="right")
ax2 = ax.twinx()
ax2.plot(x, monthly["delivered_orders"], color=AMBER, marker="o", lw=2, label="Delivered orders")
ax2.set_ylabel("Delivered orders")
ax2.grid(False)
ax2.spines["top"].set_visible(False)
ax.set_title("Delivered GMV and orders by purchase month (Jan 2017 - Aug 2018)")
handles = ax.get_legend_handles_labels()[0] + ax2.get_legend_handles_labels()[0]
labs = ax.get_legend_handles_labels()[1] + ax2.get_legend_handles_labels()[1]
ax.legend(handles, labs, loc="upper left", frameon=False)
save(fig, "fig01_monthly_gmv_orders.png")

# Fig 2: monthly late rate
fig, ax = plt.subplots(figsize=(10, 3.7))
ax.plot(x, monthly["late_rate_pct"], color=RED, marker="o", lw=2)
ax.fill_between(x, monthly["late_rate_pct"], color=RED, alpha=0.08)
ax.axhline(overall["late_rate_pct"], color=GREY, ls="--", lw=1, label=f"Overall {overall['late_rate_pct']:.2f}%")
ax.set_xticks(x, labels, rotation=45, ha="right")
ax.set_ylabel("Late delivery rate (%)")
ax.set_title("Late delivery rate by purchase month")
for ym in ["2017-11", "2018-02", "2018-03"]:
    i = int(np.where(labels == ym)[0][0])
    ax.annotate(f"{monthly['late_rate_pct'].iloc[i]:.1f}%", (i, monthly["late_rate_pct"].iloc[i]),
                xytext=(0, 9), textcoords="offset points", ha="center", color=RED, fontsize=9, fontweight="bold")
ax.legend(frameon=False, loc="upper left")
save(fig, "fig02_monthly_late_rate.png")

# Fig 3: late vs on-time satisfaction
late = late_rows.set_index("is_late_delivery")
fig, axes = plt.subplots(1, 2, figsize=(9, 3.8))
vals = [late.loc[False, "low_review_rate_pct"], late.loc[True, "low_review_rate_pct"]]
bars = axes[0].bar(["On time / early", "Late"], vals, color=[TEAL, RED], width=0.58)
for b, v in zip(bars, vals):
    axes[0].text(b.get_x() + b.get_width() / 2, v + 1.3, f"{v:.1f}%", ha="center", fontweight="bold")
axes[0].set_ylim(0, 65)
axes[0].set_ylabel("Low-review rate (1-2 stars, %)")
axes[0].set_title("Low-review rate (orders with reviews)")
vals = [late.loc[False, "avg_review_score"], late.loc[True, "avg_review_score"]]
bars = axes[1].bar(["On time / early", "Late"], vals, color=[TEAL, RED], width=0.58)
for b, v in zip(bars, vals):
    axes[1].text(b.get_x() + b.get_width() / 2, v + 0.12, f"{v:.2f}", ha="center", fontweight="bold")
axes[1].set_ylim(0, 5.4)
axes[1].set_ylabel("Average review score (1-5)")
axes[1].set_title("Average review score")
fig.suptitle("Delivery timing and customer satisfaction", fontsize=13, fontweight="bold", y=1.02)
save(fig, "fig03_delivery_review_relationship.png")

# Fig 4: dose-response by days late
short = ["On time / early", "1-3d late", "4-7d late", "8-14d late", "15d+ late"]
colors = [TEAL, "#f2c14e", "#ed9b40", "#d95f4b", RED]
fig, ax = plt.subplots(figsize=(8.4, 4))
bars = ax.bar(short, severity["low_review_rate_pct"], color=colors)
for b, v, n in zip(bars, severity["low_review_rate_pct"], severity["reviewed_orders"]):
    ax.text(b.get_x() + b.get_width() / 2, v + 1.8, f"{v:.1f}%\n(n={int(n):,})", ha="center", fontsize=8.5)
ax.set_ylim(0, 100)
ax.set_ylabel("Low-review rate (1-2 stars, %)")
ax.set_title("The longer the delay, the higher the low-review rate")
save(fig, "fig04_delay_severity_dose_response.png")

# Fig 5: state hotspot bubble chart
fig, ax = plt.subplots(figsize=(9.2, 5.4))
s = states.copy()
size = np.sqrt(s["late_gmv_brl"]) * 0.13
sc = ax.scatter(s["late_rate_pct"], s["delivered_orders"], s=size, color=RED, alpha=0.35, edgecolors=RED, linewidths=1.1)
for _, r in s.iterrows():
    if r["late_orders"] >= 140 or r["late_rate_pct"] >= 19:
        ax.annotate(r["customer_state"], (r["late_rate_pct"], r["delivered_orders"]),
                    xytext=(5, 4), textcoords="offset points", fontsize=9, fontweight="bold", color=NAVY)
ax.axvline(float(overall["late_rate_pct"]), color=GREY, ls="--", lw=1)
ax.set_yscale("log")
ax.set_xlabel("Late delivery rate (%)")
ax.set_ylabel("Delivered orders (log scale)")
ax.set_title("Delivery-delay hotspots: volume vs late rate by customer state\n(bubble size ~ late-order GMV; dashed line = overall late rate 8.11%)")
save(fig, "fig05_state_delivery_hotspots.png")

# Fig 6: RFM segments: share of customers vs share of GMV
mapping = {
    "高价值沉睡客户": "High-value dormant",
    "高价值复购客户": "High-value repeat",
    "高价值低频客户": "High-value low-frequency",
    "近期普通客户": "Recent regular",
    "沉睡普通客户": "Dormant regular",
    "一般活跃普通客户": "Active regular",
}
rf = rfm.copy()
rf["label_en"] = rf["segment"].map(mapping)
rf = rf.sort_values("gmv_share_pct")
fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2), sharey=True)
colors = [RED if "High-value" in s else GREY for s in rf["label_en"]]
axes[0].barh(rf["label_en"], rf["customer_share_pct"], color=colors)
axes[1].barh(rf["label_en"], rf["gmv_share_pct"], color=colors)
for ax, col, title in [(axes[0], "customer_share_pct", "Share of customers (%)"), (axes[1], "gmv_share_pct", "Share of GMV (%)")]:
    for i, v in enumerate(rf[col]):
        ax.text(v + 0.6, i, f"{v:.1f}%", va="center", fontsize=8.5)
    ax.set_xlim(0, max(rf[col]) * 1.23)
    ax.set_title(title)
fig.suptitle("RFM segments (delivered orders, snapshot 2018-08-29)", fontsize=13, fontweight="bold", y=1.02)
save(fig, "fig06_rfm_segments.png")

# Fig 7: first-order lateness and 180-day repeat (numbers from repeat_model)
repeat_pct = json.loads((ROOT / "reports" / "model_results" / "repeat_purchase_model.json").read_text(encoding="utf-8"))
fig, ax = plt.subplots(figsize=(6.2, 3.8))
vals = [repeat_pct["ontime_repeat_pct"], repeat_pct["late_repeat_pct"]]
bars = ax.bar(["On-time first order", "Late first order"], vals, color=[TEAL, RED], width=0.55)
for b, v in zip(bars, vals):
    ax.text(b.get_x() + b.get_width() / 2, v + 0.07, f"{v:.2f}%", ha="center", fontweight="bold")
ax.set_ylim(0, 3.6)
ax.set_ylabel("180-day repeat purchase rate (%)")
ax.set_title("First-order lateness and 180-day repeat purchase\n(exploratory observational cohort, n=55,518; adjusted OR 0.95, 95% CI 0.77-1.17)")
save(fig, "fig07_repeat_purchase_cohort.png")

business = {
    "overall_delivered": overall,
    "late_buckets": late_rows.to_dict(orient="records"),
    "repeat_customers": repeat_summary,
    "monetary_concentration": concentration,
    "top5_categories": categories.head(5).to_dict(orient="records"),
    "late_gmv": q("""
        SELECT COUNT(*) AS late_orders, ROUND(SUM(gmv_brl), 2)::DOUBLE AS late_gmv_brl,
               ROUND(SUM(gmv_brl) / (SELECT SUM(gmv_brl) FROM marts.fct_orders WHERE order_status='delivered') * 100, 2)::DOUBLE AS pct_of_delivered_gmv
        FROM marts.fct_orders WHERE order_status='delivered' AND is_late_delivery
    """).iloc[0].to_dict(),
}
(MET / "business_kpis.json").write_text(json.dumps(business, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

print("Descriptive analysis complete.")
print(json.dumps(business, ensure_ascii=False, indent=1, default=str)[:2500])
