#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Adjusted association models and sensitivity checks for delivery experience.

Primary model (observational, NOT causal):
    Among delivered orders purchased 2017-01-01..2018-08-29 with valid delivery
    timing and an order-level review, estimate the association between late
    delivery and a low review (1-2 stars), adjusting for order value, freight,
    item count, seller count, estimated lead time, installments, customer state,
    primary category and purchase month (logistic regression, HC1 robust SE).

Secondary exploratory model:
    Among first delivered orders purchased 2017-01-01..2018-03-01 (so each can
    be followed for 180 days), estimate the association between first-order
    lateness and any subsequent delivered order within 180 days, with controls.

Requires: duckdb, pandas, numpy, statsmodels, matplotlib.
Writes model results and sensitivity tables under reports/.
"""
from __future__ import annotations

import json
import sys
import time
import warnings
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "olist.duckdb"
MET = ROOT / "reports" / "model_results"
TAB = ROOT / "reports" / "tables"
for d in (MET, TAB):
    d.mkdir(parents=True, exist_ok=True)

con = duckdb.connect(str(DB), read_only=True)


def q(sql: str) -> pd.DataFrame:
    return con.execute(sql).fetchdf()


def or_table(model, exposure: str) -> pd.DataFrame:
    ci = model.conf_int()
    out = pd.DataFrame({
        "term": model.params.index,
        "coef": model.params.values,
        "std_err": model.bse.values,
        "z_value": model.tvalues.values,
        "p_value": model.pvalues.values,
        "odds_ratio": np.exp(model.params.values),
        "ci_low": np.exp(ci[0].values),
        "ci_high": np.exp(ci[1].values),
    })
    return out


# ======================================================================
# 1. Primary model: late delivery -> low review
# ======================================================================
BASE_FILTER = """
    f.order_status = 'delivered'
    AND f.is_valid_delivery_timing
    AND f.purchase_date >= DATE '2017-01-01'
"""
sql = f"""
WITH primary_cat AS (
    SELECT order_id, arg_max(category_display, item_price_brl) AS primary_category
    FROM marts.fct_order_items
    WHERE order_status = 'delivered'
    GROUP BY order_id
)
SELECT
    f.order_id, f.purchase_date, f.purchase_month, f.customer_state,
    COALESCE(pc.primary_category, 'unknown') AS primary_category,
    CAST(f.is_late_delivery AS INTEGER) AS late,
    CAST((f.latest_review_score <= 2) AS INTEGER) AS low_review,
    f.latest_review_score,
    f.gmv_brl::DOUBLE AS gmv,
    f.freight_brl::DOUBLE AS freight,
    f.item_count, f.seller_count,
    f.delivery_days_estimated AS estimated_days,
    f.max_payment_installments AS max_installments,
    f.delivery_days_actual AS actual_days,
    f.delivery_days_vs_estimate AS days_vs_estimate
FROM marts.fct_orders f
LEFT JOIN primary_cat pc USING (order_id)
WHERE {BASE_FILTER} AND f.latest_review_score IS NOT NULL
"""
df = q(sql)
df["log_gmv"] = np.log(df["gmv"])
df["log_freight"] = np.log1p(df["freight"])
df["month_str"] = pd.to_datetime(df["purchase_date"]).dt.strftime("%Y-%m")
for col in ["customer_state", "primary_category", "month_str"]:
    df[col] = df[col].astype("category")

formula_review = (
    "low_review ~ late + log_gmv + log_freight + item_count + seller_count "
    "+ estimated_days + max_installments + C(customer_state) "
    "+ C(primary_category) + C(month_str)"
)
t0 = time.time()
model_review = smf.glm(formula_review, data=df, family=sm.families.Binomial()).fit(cov_type="HC1", maxiter=200)
fit_seconds = time.time() - t0

late = df[df["late"] == 1]
ontime = df[df["late"] == 0]
odds_crude = (late["low_review"].sum() / (len(late) - late["low_review"].sum())) / (
    ontime["low_review"].sum() / (len(ontime) - ontime["low_review"].sum())
)
ci = model_review.conf_int().loc["late"]
p0 = model_review.predict(df.assign(late=0))
p1 = model_review.predict(df.assign(late=1))
review_result = {
    "design": "cross-sectional observational logistic regression (GLM Binomial, HC1 robust SE)",
    "sample": "delivered orders purchased 2017-01-01..2018-08-29, valid timing, order-level review available",
    "n": int(len(df)),
    "late_orders_n": int(len(late)),
    "low_review_n": int(df["low_review"].sum()),
    "crude_ontime_low_review_pct": float(100 * ontime["low_review"].mean()),
    "crude_late_low_review_pct": float(100 * late["low_review"].mean()),
    "crude_risk_difference_pp": float(100 * (late["low_review"].mean() - ontime["low_review"].mean())),
    "crude_odds_ratio": float(odds_crude),
    "adjusted_odds_ratio_late": float(np.exp(model_review.params["late"])),
    "adjusted_or_ci_low": float(np.exp(ci[0])),
    "adjusted_or_ci_high": float(np.exp(ci[1])),
    "p_value_late": float(model_review.pvalues["late"]),
    "standardized_low_review_risk_if_ontime_pct": float(100 * p0.mean()),
    "standardized_low_review_risk_if_late_pct": float(100 * p1.mean()),
    "standardized_risk_difference_pp": float(100 * (p1.mean() - p0.mean())),
    "n_parameters": int(len(model_review.params)),
    "pseudo_r2_mcfadden": float(1 - model_review.deviance / model_review.null_deviance),
    "formula": formula_review,
    "controls": [
        "log(gmv)", "log1p(freight)", "item_count", "seller_count",
        "estimated_delivery_days", "max_payment_installments",
        "customer_state (fixed effects)", "primary_category (highest-value item category)",
        "purchase_month (fixed effects)",
    ],
    "fit_seconds": round(fit_seconds, 2),
    "causal_warning": "Observational association only. Residual confounding by seller/carrier/product quality, promotions, customer expectations and unmeasured factors is possible.",
}
(MET / "delivery_review_model.json").write_text(json.dumps(review_result, ensure_ascii=False, indent=2), encoding="utf-8")
or_table(model_review, "late").to_csv(TAB / "delivery_review_model_all_terms.csv", index=False)

# ======================================================================
# 2. Sensitivity checks for the primary association
# ======================================================================
late_def = q("""
WITH base AS (
    SELECT f.*,
           CASE WHEN CAST(delivered_to_customer_at AS DATE) > CAST(estimated_delivery_at AS DATE)
                THEN true ELSE false END AS late_by_calendar_date
    FROM marts.fct_orders f
    WHERE f.order_status = 'delivered' AND f.is_valid_delivery_timing
      AND f.purchase_date >= DATE '2017-01-01' AND f.latest_review_score IS NOT NULL
)
SELECT 'late_by_timestamp_primary' AS definition, is_late_delivery AS is_late,
       COUNT(*) AS reviewed_orders, ROUND(AVG(CASE WHEN latest_review_score<=2 THEN 1.0 ELSE 0 END)*100, 2) AS low_review_pct,
       ROUND(AVG(latest_review_score), 3) AS avg_review_score
FROM base GROUP BY 1, 2
UNION ALL
SELECT 'late_by_calendar_date', late_by_calendar_date, COUNT(*),
       ROUND(AVG(CASE WHEN latest_review_score<=2 THEN 1.0 ELSE 0 END)*100, 2), ROUND(AVG(latest_review_score), 3)
FROM base GROUP BY 1, 2
ORDER BY 1, 2
""")
late_def.to_csv(TAB / "sensitivity_late_definition.csv", index=False)

late_definition_counts = q("""
SELECT COUNT(*) AS valid_delivered_orders_2017_plus,
       SUM(CAST(delivered_to_customer_at > estimated_delivery_at AS INTEGER)) AS late_by_timestamp,
       SUM(CAST(CAST(delivered_to_customer_at AS DATE) > CAST(estimated_delivery_at AS DATE) AS INTEGER)) AS late_by_calendar_date,
       SUM(CAST(delivered_to_customer_at > estimated_delivery_at AND CAST(delivered_to_customer_at AS DATE) <= CAST(estimated_delivery_at AS DATE) AS INTEGER)) AS same_calendar_day_time_only_late
FROM marts.fct_orders
WHERE order_status='delivered' AND is_valid_delivery_timing AND purchase_date >= DATE '2017-01-01'
""").iloc[0].to_dict()

anomaly_sensitivity = q("""
WITH base AS (
    SELECT * FROM marts.fct_orders
    WHERE order_status='delivered' AND is_valid_delivery_timing
      AND purchase_date >= DATE '2017-01-01' AND latest_review_score IS NOT NULL
)
SELECT (is_carrier_before_purchase OR is_carrier_before_approval OR is_delivered_before_carrier) AS any_timestamp_anomaly,
       is_late_delivery, COUNT(*) AS reviewed_orders,
       ROUND(AVG(CASE WHEN latest_review_score<=2 THEN 1.0 ELSE 0 END)*100, 2) AS low_review_pct,
       ROUND(AVG(latest_review_score), 3) AS avg_review_score
FROM base GROUP BY 1, 2 ORDER BY 1, 2
""")
anomaly_sensitivity.to_csv(TAB / "sensitivity_time_anomaly_exclusion.csv", index=False)

review_rules = q("""
WITH ranked AS (
    SELECT r.order_id, r.review_score,
           ROW_NUMBER() OVER (PARTITION BY r.order_id ORDER BY r.review_answered_at DESC, r.review_created_at DESC, r.review_id DESC) AS rn_latest,
           ROW_NUMBER() OVER (PARTITION BY r.order_id ORDER BY r.review_created_at ASC, r.review_answered_at ASC, r.review_id ASC) AS rn_earliest,
           AVG(r.review_score) OVER (PARTITION BY r.order_id) AS avg_score
    FROM staging.stg_order_reviews r
),
o AS (
    SELECT order_id, is_late_delivery FROM marts.fct_orders
    WHERE order_status='delivered' AND is_valid_delivery_timing
      AND purchase_date >= DATE '2017-01-01'
)
SELECT 'latest_answered_primary' AS rule, o.is_late_delivery AS is_late, COUNT(*) AS reviewed_orders,
       ROUND(AVG(CASE WHEN ranked.review_score<=2 THEN 1.0 ELSE 0 END)*100, 2) AS low_review_pct,
       ROUND(AVG(ranked.review_score), 3) AS avg_review_score
FROM o JOIN ranked ON ranked.order_id=o.order_id AND rn_latest=1 GROUP BY 1, 2
UNION ALL
SELECT 'earliest_review', o.is_late_delivery, COUNT(*),
       ROUND(AVG(CASE WHEN ranked.review_score<=2 THEN 1.0 ELSE 0 END)*100, 2), ROUND(AVG(ranked.review_score), 3)
FROM o JOIN ranked ON ranked.order_id=o.order_id AND rn_earliest=1 GROUP BY 1, 2
UNION ALL
SELECT 'mean_of_all_reviews', o.is_late_delivery, COUNT(*),
       ROUND(AVG(CASE WHEN ranked.avg_score<=2 THEN 1.0 ELSE 0 END)*100, 2), ROUND(AVG(ranked.avg_score), 3)
FROM o JOIN ranked ON ranked.order_id=o.order_id AND rn_latest=1 GROUP BY 1, 2
UNION ALL
SELECT 'all_review_rows', o.is_late_delivery, COUNT(*),
       ROUND(AVG(CASE WHEN ranked.review_score<=2 THEN 1.0 ELSE 0 END)*100, 2), ROUND(AVG(ranked.review_score), 3)
FROM o JOIN ranked ON ranked.order_id=o.order_id GROUP BY 1, 2
ORDER BY 1, 2
""")
review_rules.to_csv(TAB / "sensitivity_review_deduplication.csv", index=False)

# ======================================================================
# 3. Secondary exploratory model: first-order lateness -> repeat
# ======================================================================
repeat_sql = """
WITH delivered AS (
    SELECT * FROM marts.fct_orders WHERE order_status = 'delivered'
),
primary_cat AS (
    SELECT order_id, arg_max(category_display, item_price_brl) AS primary_category
    FROM marts.fct_order_items WHERE order_status = 'delivered' GROUP BY order_id
),
ranked AS (
    SELECT d.*, ROW_NUMBER() OVER (PARTITION BY customer_unique_id ORDER BY purchased_at, order_id) AS rn
    FROM delivered d
),
first AS (
    SELECT * FROM ranked
    WHERE rn = 1 AND is_valid_delivery_timing
      AND purchase_date BETWEEN DATE '2017-01-01' AND DATE '2018-03-01'
)
SELECT
    f.order_id, f.customer_unique_id, f.purchase_date,
    COALESCE(pc.primary_category, 'unknown') AS primary_category,
    CAST(f.is_late_delivery AS INTEGER) AS late,
    CAST(EXISTS(
        SELECT 1 FROM delivered d2
        WHERE d2.customer_unique_id = f.customer_unique_id
          AND d2.purchased_at > f.purchased_at
          AND d2.purchased_at <= f.purchased_at + INTERVAL 180 DAY
    ) AS INTEGER) AS repeat_180d,
    f.gmv_brl::DOUBLE AS gmv, f.freight_brl::DOUBLE AS freight,
    f.item_count, f.seller_count, f.delivery_days_estimated AS estimated_days, f.customer_state
FROM first f LEFT JOIN primary_cat pc USING (order_id)
"""
rdf = q(repeat_sql)
rdf["log_gmv"] = np.log(rdf["gmv"])
rdf["log_freight"] = np.log1p(rdf["freight"])
rdf["month_str"] = pd.to_datetime(rdf["purchase_date"]).dt.strftime("%Y-%m")
for col in ["customer_state", "primary_category", "month_str"]:
    rdf[col] = rdf[col].astype("category")

repeat_models = {
    "base_adjusted": "repeat_180d ~ late + log_gmv + log_freight + item_count + seller_count + estimated_days + C(customer_state) + C(month_str)",
    "plus_primary_category": "repeat_180d ~ late + log_gmv + log_freight + item_count + seller_count + estimated_days + C(customer_state) + C(primary_category) + C(month_str)",
}
repeat_rows = []
repeat_json = {}
for name, formula in repeat_models.items():
    model = smf.glm(formula, data=rdf, family=sm.families.Binomial()).fit(cov_type="HC1", maxiter=200)
    ci = model.conf_int().loc["late"]
    row = {
        "model": name,
        "n": int(len(rdf)),
        "repeat_events": int(rdf["repeat_180d"].sum()),
        "n_parameters": int(len(model.params)),
        "late_coef": float(model.params["late"]),
        "late_std_err": float(model.bse["late"]),
        "adjusted_or": float(np.exp(model.params["late"])),
        "ci_low": float(np.exp(ci[0])),
        "ci_high": float(np.exp(ci[1])),
        "p_value": float(model.pvalues["late"]),
        "pseudo_r2_mcfadden": float(1 - model.deviance / model.null_deviance),
        "formula": formula,
    }
    repeat_rows.append(row)
    repeat_json[name] = row
pd.DataFrame(repeat_rows).to_csv(TAB / "repeat_purchase_model_results.csv", index=False)

late_grp = rdf[rdf["late"] == 1]
ontime_grp = rdf[rdf["late"] == 0]
p_late = late_grp["repeat_180d"].mean()
p_ontime = ontime_grp["repeat_180d"].mean()
repeat_json.update({
    "design": "exploratory observational logistic regression; first delivered order, 180-day follow-up",
    "sample": "first delivered order purchased 2017-01-01..2018-03-01 with valid delivery timing; follow-up available through max delivered purchase date 2018-08-29",
    "n": int(len(rdf)),
    "late_n": int(len(late_grp)),
    "ontime_n": int(len(ontime_grp)),
    "late_n_repeat": int(late_grp["repeat_180d"].sum()),
    "ontime_n_repeat": int(ontime_grp["repeat_180d"].sum()),
    "late_repeat_pct": float(100 * p_late),
    "ontime_repeat_pct": float(100 * p_ontime),
    "crude_risk_difference_pp": float(100 * (p_late - p_ontime)),
    "crude_odds_ratio": float((p_late / (1 - p_late)) / (p_ontime / (1 - p_ontime))),
    "causal_warning": "Exploratory observational association. Low event rate (2.8%) limits power; residual confounding and right-censoring considerations apply. A null association does not prove that delays do not affect repeat purchase.",
})
(MET / "repeat_purchase_model.json").write_text(json.dumps(repeat_json, ensure_ascii=False, indent=2), encoding="utf-8")

summary = {
    "primary_review_model": review_result,
    "repeat_models": repeat_rows,
    "late_definition_counts": late_definition_counts,
    "sensitivity_files": [
        "tables/sensitivity_late_definition.csv",
        "tables/sensitivity_time_anomaly_exclusion.csv",
        "tables/sensitivity_review_deduplication.csv",
    ],
}
(MET / "model_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print("Primary adjusted OR:", round(review_result["adjusted_odds_ratio_late"], 3),
      "95% CI", round(review_result["adjusted_or_ci_low"], 3), "-", round(review_result["adjusted_or_ci_high"], 3))
print("Standardized risk difference (pp):", round(review_result["standardized_risk_difference_pp"], 2))
print("Repeat base adjusted OR:", round(repeat_json["base_adjusted"]["adjusted_or"], 3),
      "95% CI", round(repeat_json["base_adjusted"]["ci_low"], 3), "-", round(repeat_json["base_adjusted"]["ci_high"], 3),
      "p=", round(repeat_json["base_adjusted"]["p_value"], 4))
print("Model outputs written under reports/.")
