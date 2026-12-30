#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Profile the raw Olist CSVs with DuckDB and write a reproducible Markdown report.

Usage:
    python scripts/profile_raw.py
    python scripts/profile_raw.py --out docs/raw_profile.md

Requires: duckdb==2.0.1
This script only reads data/raw and writes the report; it never modifies raw files.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_OUT = PROJECT_ROOT / "docs" / "raw_profile.md"

TABLES = {
    "customers": "olist_customers_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}


def fmt(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        return f"{value:,.2f}" if abs(value) >= 1 else f"{value:.4f}"
    return str(value)


def md_table(columns: list[str], rows: list[tuple]) -> str:
    lines = ["| " + " | ".join(columns) + " |", "|" + "|".join("---" for _ in columns) + "|"]
    lines += ["| " + " | ".join(fmt(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    missing = [f for f in TABLES.values() if not (args.raw_dir / f).exists()]
    if missing:
        print("Missing raw files:", ", ".join(missing), file=sys.stderr)
        print("Run: python scripts/download_olist.py", file=sys.stderr)
        return 1

    con = duckdb.connect()
    for table, filename in TABLES.items():
        path = str((args.raw_dir / filename).resolve()).replace("'", "''")
        con.execute(f"CREATE VIEW {table} AS SELECT * FROM read_csv_auto('{path}', header=true)")

    def query(sql: str):
        cur = con.execute(sql)
        return [d[0] for d in cur.description], cur.fetchall()

    parts = [
        "# Olist 原始数据画像（自动生成）",
        "",
        "> 由 `scripts/profile_raw.py` 用 DuckDB 对 `data/raw` 实际计算生成；请勿手工改数字，重跑脚本即可复现。",
        "",
    ]
    manifest_path = args.raw_dir / "_source.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        parts += [
            "## 1. 数据来源与校验",
            "",
            f"- 数据集：{manifest.get('dataset')}",
            f"- 许可：{manifest.get('license')}",
            f"- 来源：{manifest.get('source_url')}",
            f"- 压缩包 SHA-256：`{manifest.get('archive_sha256')}`",
            f"- 原始数据准备时间（UTC）：{manifest.get('prepared_at_utc')}",
            f"- 画像生成时间（UTC）：{dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}",
            "",
        ]

    # Inventory
    inventory = []
    for table in TABLES:
        n = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        ncols = len(con.execute(f"DESCRIBE {table}").fetchall())
        inventory.append((table, n, ncols))
    parts += [
        "## 2. 原始表清单",
        "",
        md_table(["表（视图名）", "行数", "列数"], inventory),
        "",
        "## 3. 字段类型与空值",
        "",
    ]
    for table in TABLES:
        desc = con.execute(f"DESCRIBE {table}").fetchall()
        total = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        null_rows = []
        for name, dtype, *_ in desc:
            nn = con.execute(f'SELECT COUNT(*) FROM {table} WHERE "{name}" IS NULL').fetchone()[0]
            pct = 100.0 * nn / total if total else 0.0
            null_rows.append((name, dtype, nn, pct))
        parts += [f"### {table}", "", md_table(["字段", "DuckDB 推断类型", "空值数", "空值率%"], null_rows), ""]

    sections = []

    sections.append((
        "主键 / 候选键唯一性",
        """
        SELECT 'orders.order_id' key_name, COUNT(*) rows_n, COUNT(DISTINCT order_id) distinct_n FROM orders
        UNION ALL SELECT 'customers.customer_id', COUNT(*), COUNT(DISTINCT customer_id) FROM customers
        UNION ALL SELECT 'customers.customer_unique_id', COUNT(*), COUNT(DISTINCT customer_unique_id) FROM customers
        UNION ALL SELECT 'order_items(order_id, order_item_id)', COUNT(*), COUNT(DISTINCT (order_id, order_item_id)) FROM order_items
        UNION ALL SELECT 'order_payments(order_id, payment_sequential)', COUNT(*), COUNT(DISTINCT (order_id, payment_sequential)) FROM order_payments
        UNION ALL SELECT 'order_reviews.review_id', COUNT(*), COUNT(DISTINCT review_id) FROM order_reviews
        UNION ALL SELECT 'order_reviews.order_id', COUNT(*), COUNT(DISTINCT order_id) FROM order_reviews
        UNION ALL SELECT 'products.product_id', COUNT(*), COUNT(DISTINCT product_id) FROM products
        UNION ALL SELECT 'sellers.seller_id', COUNT(*), COUNT(DISTINCT seller_id) FROM sellers
        UNION ALL SELECT 'geolocation.zip_prefix', COUNT(*), COUNT(DISTINCT geolocation_zip_code_prefix) FROM geolocation
        UNION ALL SELECT 'geolocation(lat,lng)', COUNT(*), COUNT(DISTINCT (geolocation_lat, geolocation_lng)) FROM geolocation
        UNION ALL SELECT 'category_translation.category', COUNT(*), COUNT(DISTINCT product_category_name) FROM category_translation
        """,
    ))
    sections.append((
        "订单状态分布",
        """
        SELECT order_status, COUNT(*) orders_n,
               ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM orders), 2) pct
        FROM orders GROUP BY order_status ORDER BY orders_n DESC
        """,
    ))
    sections.append((
        "各状态订单的时间戳空值",
        """
        SELECT order_status, COUNT(*) orders_n,
               SUM(CASE WHEN order_approved_at IS NULL THEN 1 ELSE 0 END) null_approved,
               SUM(CASE WHEN order_delivered_carrier_date IS NULL THEN 1 ELSE 0 END) null_carrier,
               SUM(CASE WHEN order_delivered_customer_date IS NULL THEN 1 ELSE 0 END) null_delivered,
               SUM(CASE WHEN order_status='delivered' AND order_delivered_customer_date IS NULL THEN 1 ELSE 0 END) delivered_status_missing_date
        FROM orders GROUP BY order_status ORDER BY orders_n DESC
        """,
    ))
    sections.append((
        "参考完整性（孤儿行数，全部应为 0）",
        """
        SELECT 'orders.customer_id -> customers.customer_id' relationship, COUNT(*) orphan_rows
          FROM orders o LEFT JOIN customers c ON c.customer_id=o.customer_id WHERE c.customer_id IS NULL
        UNION ALL SELECT 'order_items.order_id -> orders.order_id', COUNT(*)
          FROM order_items i LEFT JOIN orders o ON o.order_id=i.order_id WHERE o.order_id IS NULL
        UNION ALL SELECT 'order_items.product_id -> products.product_id', COUNT(*)
          FROM order_items i LEFT JOIN products p ON p.product_id=i.product_id WHERE p.product_id IS NULL
        UNION ALL SELECT 'order_items.seller_id -> sellers.seller_id', COUNT(*)
          FROM order_items i LEFT JOIN sellers s ON s.seller_id=i.seller_id WHERE s.seller_id IS NULL
        UNION ALL SELECT 'order_payments.order_id -> orders.order_id', COUNT(*)
          FROM order_payments p LEFT JOIN orders o ON o.order_id=p.order_id WHERE o.order_id IS NULL
        UNION ALL SELECT 'order_reviews.order_id -> orders.order_id', COUNT(*)
          FROM order_reviews r LEFT JOIN orders o ON o.order_id=r.order_id WHERE o.order_id IS NULL
        """,
    ))
    sections.append((
        "订单子表覆盖情况",
        """
        SELECT (SELECT COUNT(*) FROM orders) orders_total,
               (SELECT COUNT(*) FROM orders o WHERE EXISTS (SELECT 1 FROM order_items i WHERE i.order_id=o.order_id)) orders_with_items,
               (SELECT COUNT(*) FROM orders o WHERE EXISTS (SELECT 1 FROM order_payments p WHERE p.order_id=o.order_id)) orders_with_payments,
               (SELECT COUNT(*) FROM orders o WHERE EXISTS (SELECT 1 FROM order_reviews r WHERE r.order_id=o.order_id)) orders_with_reviews
        """,
    ))
    sections.append((
        "评论重复模式（按订单聚合）",
        """
        WITH d AS (
            SELECT order_id, COUNT(*) n, COUNT(DISTINCT review_score) distinct_scores,
                   COUNT(DISTINCT review_id) distinct_review_ids
            FROM order_reviews GROUP BY order_id
        )
        SELECT n reviews_per_order, COUNT(*) orders_n,
               SUM(distinct_scores>1) orders_with_conflicting_scores,
               SUM(distinct_review_ids>1) orders_with_multiple_review_ids
        FROM d GROUP BY n ORDER BY n
        """,
    ))
    sections.append((
        "订单明细金额范围（商品售价 price 与运费 freight_value）",
        """
        SELECT COUNT(*) rows_n, MIN(price) min_price, MAX(price) max_price,
               SUM(CASE WHEN price<=0 THEN 1 ELSE 0 END) price_le0,
               MIN(freight_value) min_freight, MAX(freight_value) max_freight,
               SUM(CASE WHEN freight_value<0 THEN 1 ELSE 0 END) freight_lt0,
               SUM(CASE WHEN freight_value=0 THEN 1 ELSE 0 END) zero_freight_rows
        FROM order_items
        """,
    ))
    sections.append((
        "支付类型与金额范围",
        """
        SELECT payment_type, COUNT(*) rows_n, COUNT(DISTINCT order_id) orders_n,
               MIN(payment_value) min_val, MAX(payment_value) max_val,
               SUM(CASE WHEN payment_value<=0 THEN 1 ELSE 0 END) val_le0,
               MAX(payment_installments) max_installments
        FROM order_payments GROUP BY payment_type ORDER BY rows_n DESC
        """,
    ))
    sections.append((
        "订单级金额对账：支付合计 vs 商品售价+运费",
        """
        WITH it AS (
            SELECT order_id, SUM(price+freight_value) item_freight_sum
            FROM order_items GROUP BY order_id
        ), py AS (
            SELECT order_id, SUM(payment_value) payment_sum FROM order_payments GROUP BY order_id
        )
        SELECT COUNT(*) orders_in_both,
               SUM(ABS(it.item_freight_sum-py.payment_sum)<=0.01) equal_within_1_cent,
               SUM(py.payment_sum-it.item_freight_sum>0.01) payments_higher,
               SUM(py.payment_sum-it.item_freight_sum<-0.01) payments_lower,
               ROUND(MIN(py.payment_sum-it.item_freight_sum),2) min_diff,
               ROUND(MAX(py.payment_sum-it.item_freight_sum),2) max_diff,
               ROUND(AVG(ABS(py.payment_sum-it.item_freight_sum)),2) mean_abs_diff
        FROM it JOIN py USING(order_id)
        """,
    ))
    sections.append((
        "时间戳先后异常（全量订单，NULL 比较视为不满足）",
        """
        SELECT COUNT(*) orders_n,
               SUM(order_approved_at < order_purchase_timestamp) approved_before_purchase,
               SUM(order_delivered_carrier_date < order_purchase_timestamp) carrier_before_purchase,
               SUM(order_delivered_carrier_date < order_approved_at) carrier_before_approval,
               SUM(order_delivered_customer_date < order_purchase_timestamp) delivered_before_purchase,
               SUM(order_delivered_customer_date < order_delivered_carrier_date) delivered_before_carrier,
               SUM(order_estimated_delivery_date < order_purchase_timestamp) estimate_before_purchase
        FROM orders
        """,
    ))
    sections.append((
        "已送达且实际送达日期有效订单的时效概况",
        """
        SELECT COUNT(*) delivered_valid,
               SUM(CASE WHEN order_delivered_customer_date > order_estimated_delivery_date THEN 1 ELSE 0 END) late_n,
               ROUND(100.0*SUM(CASE WHEN order_delivered_customer_date > order_estimated_delivery_date THEN 1 ELSE 0 END)/COUNT(*),2) late_pct,
               ROUND(AVG(DATE_DIFF('hour', order_purchase_timestamp, order_delivered_customer_date)/24.0),2) avg_delivery_days,
               ROUND(AVG(DATE_DIFF('hour', order_estimated_delivery_date, order_delivered_customer_date)/24.0),2) avg_days_vs_estimate
        FROM orders
        WHERE order_status='delivered' AND order_delivered_customer_date IS NOT NULL
          AND order_estimated_delivery_date IS NOT NULL AND order_purchase_timestamp IS NOT NULL
        """,
    ))
    sections.append((
        "评论评分分布",
        """
        SELECT review_score, COUNT(*) rows_n,
               ROUND(100.0*COUNT(*)/(SELECT COUNT(*) FROM order_reviews),2) pct
        FROM order_reviews GROUP BY review_score ORDER BY review_score
        """,
    ))
    sections.append((
        "商品维度缺失与品类翻译缺口",
        """
        SELECT (SELECT COUNT(*) FROM products) products_n,
               (SELECT SUM(CASE WHEN product_category_name IS NULL THEN 1 ELSE 0 END) FROM products) missing_category_n,
               (SELECT COUNT(DISTINCT product_category_name) FROM products) distinct_nonnull_categories,
               (SELECT COUNT(*) FROM (SELECT DISTINCT product_category_name cat FROM products WHERE product_category_name IS NOT NULL EXCEPT SELECT product_category_name FROM category_translation)) categories_without_translation
        """,
    ))
    sections.append((
        "邮编地理位置表覆盖",
        """
        WITH g AS (SELECT DISTINCT geolocation_zip_code_prefix zip FROM geolocation)
        SELECT (SELECT COUNT(*) FROM g) geo_distinct_zips,
               (SELECT COUNT(DISTINCT customer_zip_code_prefix) FROM customers) customer_zips,
               (SELECT COUNT(DISTINCT c.customer_zip_code_prefix) FROM customers c JOIN g ON g.zip=c.customer_zip_code_prefix) customer_zips_matched,
               (SELECT COUNT(DISTINCT seller_zip_code_prefix) FROM sellers) seller_zips,
               (SELECT COUNT(DISTINCT s.seller_zip_code_prefix) FROM sellers s JOIN g ON g.zip=s.seller_zip_code_prefix) seller_zips_matched
        """,
    ))

    parts += ["## 4. 质量检查结果", ""]
    for i, (title, sql) in enumerate(sections, start=1):
        cols, rows = query(sql)
        parts += [f"### 4.{i} {title}", "", md_table(cols, rows), ""]

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(parts), encoding="utf-8")
    print(f"Wrote {args.out} ({len(parts)} lines, {len(sections)} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
