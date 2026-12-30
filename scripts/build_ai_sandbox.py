#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the least-privilege semantic database used by the AI assistant.

The assistant never connects to data/olist.duckdb (which also contains raw data).
It only opens data/ai_sandbox.duckdb in READ_ONLY mode, containing three curated,
delivered-only tables with pseudonymized high-cardinality identifiers.

Usage:
    python scripts/build_ai_sandbox.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "data" / "olist.duckdb"
DEFAULT_TARGET = ROOT / "data" / "ai_sandbox.duckdb"
SNAPSHOT = "2018-08-29"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    args = parser.parse_args()
    if not args.source.exists():
        print(f"Source database not found: {args.source}", file=sys.stderr)
        return 1
    if args.target.exists():
        args.target.unlink()
    args.target.parent.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(str(args.target))
    con.execute(f"ATTACH '{str(args.source).replace(chr(39), chr(39)*2)}' AS src (READ_ONLY)")
    con.execute("CREATE SCHEMA semantic")

    con.execute(f"""
        CREATE TABLE semantic.orders AS
        WITH primary_cat AS (
            SELECT order_id, arg_max(category_display, item_price_brl) AS primary_category
            FROM src.marts.fct_order_items WHERE order_status='delivered' GROUP BY order_id
        )
        SELECT
            md5(o.order_id)                                      AS order_key,
            md5(o.customer_unique_id)                            AS customer_key,
            o.purchase_date                                      AS purchase_date,
            CAST(DATE_TRUNC('month', o.purchase_date) AS DATE)   AS purchase_month,
            o.customer_state                                     AS customer_state,
            COALESCE(pc.primary_category, 'unknown')             AS primary_category,
            CAST(o.gmv_brl AS DOUBLE)                            AS gmv_brl,
            CAST(o.freight_brl AS DOUBLE)                        AS freight_brl,
            CAST(o.item_count AS INTEGER)                        AS item_count,
            CAST(o.seller_count AS INTEGER)                      AS seller_count,
            CAST(o.max_payment_installments AS INTEGER)          AS max_installments,
            (o.latest_review_score IS NOT NULL)                  AS was_reviewed,
            CAST(o.latest_review_score AS INTEGER)               AS review_score,
            CASE WHEN o.latest_review_score IS NOT NULL
                 THEN (o.latest_review_score <= 2) END           AS is_low_review,
            o.is_valid_delivery_timing                           AS is_valid_delivery_timing,
            o.is_late_delivery                                   AS is_late_delivery,
            CAST(o.delivery_days_actual AS DOUBLE)               AS delivery_days_actual,
            CAST(o.delivery_days_estimated AS DOUBLE)            AS delivery_days_estimated,
            CAST(o.delivery_days_vs_estimate AS DOUBLE)          AS delivery_days_vs_estimate
        FROM src.marts.fct_orders o
        LEFT JOIN primary_cat pc USING (order_id)
        WHERE o.order_status = 'delivered'
    """)

    con.execute("""
        CREATE TABLE semantic.order_items AS
        SELECT md5(i.order_id)                                   AS order_key,
               md5(i.seller_id)                                  AS seller_key,
               i.purchase_date                                   AS purchase_date,
               i.purchase_month                                  AS purchase_month,
               i.category_display                                AS product_category,
               i.seller_state                                    AS seller_state,
               CAST(i.item_price_brl AS DOUBLE)                  AS item_price_brl,
               CAST(i.freight_value_brl AS DOUBLE)               AS freight_value_brl
        FROM src.marts.fct_order_items i
        WHERE i.order_status = 'delivered'
    """)

    con.execute(f"""
        CREATE TABLE semantic.customers AS
        WITH agg AS (
            SELECT customer_unique_id, COUNT(*) AS orders_n, SUM(gmv_brl) AS gmv_brl,
                   MIN(purchase_date) AS first_order_date, MAX(purchase_date) AS last_order_date
            FROM src.marts.fct_orders WHERE order_status='delivered' GROUP BY customer_unique_id
        ),
        scored AS (
            SELECT *,
                   DATEDIFF('day', last_order_date, DATE '{SNAPSHOT}') AS recency_days,
                   GREATEST(1, CAST(CEIL(PERCENT_RANK() OVER (ORDER BY DATEDIFF('day', last_order_date, DATE '{SNAPSHOT}') DESC) * 5) AS INTEGER)) AS r_score,
                   GREATEST(1, CAST(CEIL(PERCENT_RANK() OVER (ORDER BY orders_n) * 5) AS INTEGER)) AS f_score,
                   GREATEST(1, CAST(CEIL(PERCENT_RANK() OVER (ORDER BY gmv_brl) * 5) AS INTEGER)) AS m_score
            FROM agg
        ),
        segmented AS (
            SELECT *,
                   CASE WHEN m_score=5 AND r_score<=2 THEN 'high_value_dormant'
                        WHEN m_score=5 AND f_score>=2 THEN 'high_value_repeat'
                        WHEN m_score=5 THEN 'high_value_low_frequency'
                        WHEN r_score>=4 THEN 'recent_regular'
                        WHEN r_score<=2 THEN 'dormant_regular'
                        ELSE 'active_regular' END AS segment_code,
                   CASE WHEN m_score=5 AND r_score<=2 THEN '高价值沉睡客户'
                        WHEN m_score=5 AND f_score>=2 THEN '高价值复购客户'
                        WHEN m_score=5 THEN '高价值低频客户'
                        WHEN r_score>=4 THEN '近期普通客户'
                        WHEN r_score<=2 THEN '沉睡普通客户'
                        ELSE '一般活跃普通客户' END AS segment_name
            FROM scored
        )
        SELECT md5(s.customer_unique_id)                         AS customer_key,
               c.primary_state                                  AS primary_state,
               s.first_order_date, s.last_order_date,
               CAST(s.orders_n AS INTEGER)                      AS delivered_orders_n,
               ROUND(s.gmv_brl, 2)::DOUBLE                      AS gmv_brl,
               ROUND(s.gmv_brl / s.orders_n, 2)::DOUBLE         AS avg_order_value_brl,
               CAST(s.recency_days AS INTEGER)                  AS recency_days,
               CAST(s.r_score AS INTEGER)                       AS r_score,
               CAST(s.f_score AS INTEGER)                       AS f_score,
               CAST(s.m_score AS INTEGER)                       AS m_score,
               (s.m_score = 5)                                  AS is_high_value,
               (s.orders_n >= 2)                                AS is_repeat_buyer,
               s.segment_code, s.segment_name
        FROM segmented s
        LEFT JOIN src.marts.dim_customers c ON c.customer_key = s.customer_unique_id
    """)

    expected = {"orders": 96478, "order_items": 110197, "customers": 93358}
    actual = {t: con.execute(f"SELECT COUNT(*) FROM semantic.{t}").fetchone()[0] for t in expected}
    if actual != expected:
        print(f"Row-count check failed: expected {expected}, got {actual}", file=sys.stderr)
        return 1
    con.close()
    print(f"Built least-privilege semantic database: {args.target}")
    print(f"  semantic.orders      {actual['orders']:>9,} rows (delivered, pseudonymized keys)")
    print(f"  semantic.order_items {actual['order_items']:>9,} rows (delivered line items)")
    print(f"  semantic.customers   {actual['customers']:>9,} rows (delivered buyers, RFM fields)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
