#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Materialize the raw Olist CSVs into a local DuckDB database (schema: raw).

This is the ingestion boundary: later SQL/dbt models only read typed raw tables,
never the CSV strings directly. The operation is idempotent and verifies row counts.

Usage:
    python scripts/build_raw_db.py
    python scripts/build_raw_db.py --db-path data/olist.duckdb
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = PROJECT_ROOT / "data" / "olist.duckdb"
DEFAULT_RAW = PROJECT_ROOT / "data" / "raw"

TABLES = {
    "orders": "olist_orders_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-path", type=Path, default=DEFAULT_DB)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW)
    args = parser.parse_args()

    missing = [f for f in TABLES.values() if not (args.raw_dir / f).exists()]
    if missing:
        print("Missing raw files:", ", ".join(missing), file=sys.stderr)
        print("Run: python scripts/download_olist.py", file=sys.stderr)
        return 1

    args.db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(args.db_path))
    con.execute("CREATE SCHEMA IF NOT EXISTS raw")
    expected = json_counts(args.raw_dir)
    print(f"Building raw schema in {args.db_path}")
    for table, filename in TABLES.items():
        path = str((args.raw_dir / filename).resolve()).replace("'", "''")
        source = f"read_csv_auto('{path}', header=true, sample_size=-1)"
        con.execute(f"CREATE OR REPLACE TABLE raw.{table} AS SELECT * FROM {source}")
        actual = con.execute(f"SELECT COUNT(*) FROM raw.{table}").fetchone()[0]
        if actual != expected[table]:
            print(f"Row count mismatch for {table}: expected {expected[table]}, got {actual}", file=sys.stderr)
            return 1
        print(f"  raw.{table:<20} {actual:>10,} rows")
    con.close()
    print("Raw database built successfully.")
    return 0


def json_counts(raw_dir: Path) -> dict[str, int]:
    """Read expected row counts from the manifest written by download_olist.py."""
    import json

    manifest = raw_dir / "_source.json"
    if not manifest.exists():
        raise FileNotFoundError(f"{manifest} not found; run download_olist.py first")
    files = json.loads(manifest.read_text(encoding="utf-8"))["csv_files"]
    rows_by_file = {f["file"]: f["rows"] for f in files}
    return {table: int(rows_by_file[filename]) for table, filename in TABLES.items()}


if __name__ == "__main__":
    raise SystemExit(main())
