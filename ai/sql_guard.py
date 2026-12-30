#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SQL validation and guarded execution for the AI analyst.

Defense in depth:
  1. Separate least-privilege database (data/ai_sandbox.duckdb) opened READ_ONLY.
     It contains only three curated semantic tables, never raw/staging tables.
  2. AST validation with sqlglot: exactly one SELECT statement; only allowlisted
     semantic tables/CTEs; reject DDL/DML/PRAGMA/ATTACH/COPY and file/network/
     introspection functions.
  3. Wrapped outer LIMIT, fetch cap, timeout via DuckDB cursor interrupt.

This is a portfolio-grade layered guardrail, not a formal proof of safety.
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, asdict
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import sqlglot
from sqlglot import exp

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "ai_sandbox.duckdb"

ALLOWED_TABLES = {("semantic", "orders"), ("semantic", "order_items"), ("semantic", "customers")}

FORBIDDEN_NODE_NAMES = {
    "Insert", "Update", "Delete", "Merge", "Drop", "Create", "Alter", "TruncateTable",
    "Command", "Copy", "Attach", "Detach", "Pragma", "Set", "Use", "Transaction",
    "Commit", "Rollback", "Grant", "Revoke", "LoadData", "Install", "Export", "Call",
    "Execute", "Prepare", "Fetch", "Show", "Describe", "Analyze", "Vacuum", "Refresh",
}

DANGEROUS_FUNCTION_PARTS = (
    "read_csv", "read_parquet", "read_json", "read_ndjson", "read_text", "read_blob",
    "parquet_scan", "csv_scan", "json_scan", "iceberg_scan", "delta_scan", "glob",
    "duckdb_", "sqlite_", "postgres_scan", "mysql_scan", "httpfs", "getenv",
    "current_setting", "which_secret", "load_extension", "install_extension",
    "readfile", "read_file", "write_file", "system", "shell", "execute", "query",
)


@dataclass
class ValidationResult:
    ok: bool
    sql: str | None
    reason: str | None
    rule: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class GuardrailViolation(Exception):
    def __init__(self, reason: str, rule: str = "guardrail"):
        super().__init__(reason)
        self.reason = reason
        self.rule = rule


def validate_sql(sql: str) -> ValidationResult:
    """Validate LLM-generated SQL. Returns canonical SQL if allowed."""
    if not isinstance(sql, str) or not sql.strip():
        return ValidationResult(False, None, "SQL 为空", "empty")
    text = sql.strip()
    if "\x00" in text:
        return ValidationResult(False, None, "SQL 包含非法控制字符", "control_char")
    try:
        statements = sqlglot.parse(text, read="duckdb")
    except Exception as exc:  # parse error
        return ValidationResult(False, None, f"SQL 语法无法解析: {str(exc)[:160]}", "parse_error")
    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        return ValidationResult(False, None, "只允许单条 SQL 语句，检测到多条或空语句", "multiple_statements")
    root = statements[0]
    if not isinstance(root, exp.Select):
        return ValidationResult(False, None, f"只允许 SELECT 查询，检测到 {type(root).__name__}", "not_select")
    if root.args.get("into") is not None:
        return ValidationResult(False, None, "不允许 SELECT INTO", "select_into")
    for node in root.walk():
        node_name = type(node).__name__
        if node_name in FORBIDDEN_NODE_NAMES:
            return ValidationResult(False, None, f"禁止的操作类型: {node_name}", "forbidden_operation")

    # CTE names are local aliases, not external tables.
    cte_names = {cte.alias_or_name.lower() for cte in root.find_all(exp.CTE)}
    tables = list(root.find_all(exp.Table))
    if not tables:
        return ValidationResult(False, None, "查询必须读取只读语义层的表", "no_table")
    for table in tables:
        if isinstance(table.this, exp.Func):
            return ValidationResult(False, None, "不允许在 FROM 中使用表函数", "table_function")
        name = table.name.lower()
        db = (table.db or "").lower()
        catalog = (table.catalog or "").lower()
        if name in cte_names and not db and not catalog:
            continue
        if catalog or (db, name) not in ALLOWED_TABLES:
            shown = ".".join(x for x in (catalog, db, name) if x)
            return ValidationResult(False, None, f"表 {shown or name} 不在只读语义层白名单内（仅允许 semantic.orders / semantic.order_items / semantic.customers）", "table_not_allowed")

    for func in root.find_all(exp.Func):
        fname = func.name.lower() if isinstance(func, exp.Anonymous) else type(func).__name__.lower()
        if isinstance(func, exp.Anonymous):
            fname = str(func.name).lower()
        else:
            try:
                fname = func.sql_name().lower()
            except Exception:
                pass
        if any(part in fname for part in DANGEROUS_FUNCTION_PARTS):
            return ValidationResult(False, None, f"禁止调用函数 {fname}", "dangerous_function")
    # File readers can also appear as typed funcs; check textual names defensively.
    lowered = text.lower()
    if any(tok in lowered for tok in ("read_csv", "read_parquet", "read_json", "parquet_scan", "glob(", "attach ", "detach ", "pragma ", "copy ", "install ", "load ", "httpfs", "load_extension")):
        return ValidationResult(False, None, "SQL 包含被禁止的文件/网络/管理操作", "dangerous_keyword")

    canonical = root.sql(dialect="duckdb")
    return ValidationResult(True, canonical, None, None)


def _json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


class GuardedQueryEngine:
    """Executes validated SELECTs against the READ_ONLY semantic DuckDB file."""

    def __init__(self, db_path: Path | str | None = None, max_rows: int = 200, timeout_seconds: float = 10.0):
        self.db_path = Path(db_path or os.environ.get("AI_SANDBOX_DB", DEFAULT_DB))
        self.max_rows = max_rows
        self.timeout_seconds = timeout_seconds
        if not self.db_path.exists():
            raise FileNotFoundError(f"AI sandbox database not found: {self.db_path}. Run scripts/build_ai_sandbox.py")
        self._con = duckdb.connect(str(self.db_path), read_only=True)
        self._lock = threading.Lock()

    def close(self) -> None:
        self._con.close()

    def execute_validated(self, validation: ValidationResult) -> dict[str, Any]:
        if not validation.ok or not validation.sql:
            raise GuardrailViolation(validation.reason or "SQL 未通过校验", validation.rule or "validation")
        wrapped = f"SELECT * FROM ({validation.sql}) AS _guarded_result LIMIT {self.max_rows + 1}"
        started = time.perf_counter()
        with self._lock:
            cursor = self._con.cursor()
            timed_out = {"hit": False}

            def interrupt() -> None:
                timed_out["hit"] = True
                try:
                    cursor.interrupt()
                except Exception:
                    pass

            timer = threading.Timer(self.timeout_seconds, interrupt)
            timer.daemon = True
            timer.start()
            try:
                cursor.execute(wrapped)
                columns = [d[0] for d in cursor.description or []]
                raw = cursor.fetchmany(self.max_rows + 1)
            except Exception as exc:
                elapsed = time.perf_counter() - started
                if timed_out["hit"]:
                    raise GuardrailViolation(f"查询超过 {self.timeout_seconds:.0f} 秒超时限制", "timeout") from exc
                raise GuardrailViolation(f"查询执行失败: {str(exc)[:220]}", "execution_error") from exc
            finally:
                timer.cancel()
                try:
                    cursor.close()
                except Exception:
                    pass
        elapsed = time.perf_counter() - started
        truncated = len(raw) > self.max_rows
        rows = [[_json_safe(v) for v in row] for row in raw[: self.max_rows]]
        return {"columns": columns, "rows": rows, "row_count": len(rows), "truncated": truncated, "elapsed_ms": round(elapsed * 1000, 1)}

    def validate_and_execute(self, sql: str) -> dict[str, Any]:
        validation = validate_sql(sql)
        if not validation.ok:
            raise GuardrailViolation(validation.reason or "SQL 未通过校验", validation.rule or "validation")
        result = self.execute_validated(validation)
        result["sql"] = validation.sql
        return result
