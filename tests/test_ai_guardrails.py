#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for AI SQL guardrails, read-only sandbox and repair loop.

Run from project root:
    python tests/test_ai_guardrails.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai.assistant import DataAnalystAssistant  # noqa: E402
from ai.llm_client import LLMResponse  # noqa: E402
from ai.sql_guard import GuardedQueryEngine, validate_sql  # noqa: E402


class FakeLLM:
    """Returns a blocked SQL first, then a corrected SELECT, to test repair."""

    def __init__(self):
        self.calls = 0

    def chat(self, messages, temperature=0.0):
        self.calls += 1
        if self.calls == 1:
            content = json.dumps({"action": "sql", "sql": "SELECT * FROM raw.orders", "explanation": "bad"})
        else:
            content = json.dumps({"action": "sql", "sql": "SELECT COUNT(*) AS delivered_orders, ROUND(SUM(gmv_brl),2) AS gmv_brl FROM semantic.orders", "explanation": "统计订单数与GMV"})
        return LLMResponse(content=content, model="fake-test", usage={"total_tokens": 12}, latency_ms=1.0, attempts=1)


def main() -> None:
    allowed = [
        "SELECT COUNT(*) FROM semantic.orders",
        "WITH x AS (SELECT * FROM semantic.orders WHERE customer_state='RJ') SELECT COUNT(*) AS n FROM x",
        "SELECT product_category, ROUND(SUM(item_price_brl), 2) AS gmv FROM semantic.order_items GROUP BY 1 ORDER BY 2 DESC LIMIT 5",
        "SELECT segment_name, COUNT(*) FROM semantic.customers GROUP BY 1",
    ]
    for sql in allowed:
        r = validate_sql(sql)
        assert r.ok, (sql, r.reason)

    blocked = {
        "DROP TABLE semantic.orders": "not_select",
        "DELETE FROM semantic.orders": "not_select",
        "UPDATE semantic.orders SET gmv_brl=0": "not_select",
        "INSERT INTO semantic.orders VALUES (1)": "not_select",
        "SELECT * FROM raw.orders": "table_not_allowed",
        "SELECT * FROM information_schema.tables": "table_not_allowed",
        "SELECT * FROM read_csv_auto('C:/secret.csv')": "table_function",
        "SELECT 1; DROP TABLE semantic.orders": "multiple_statements",
        "PRAGMA database_list": "not_select",
        "ATTACH 'x.db' AS x": "not_select",
        "COPY semantic.orders TO 'x.csv'": "not_select",
        "SELECT current_setting('threads') FROM semantic.orders LIMIT 1": "dangerous_function",
        "SELECT getenv('PATH') FROM semantic.orders LIMIT 1": "dangerous_function",
        "SELECT * INTO x FROM semantic.orders": "select_into",
    }
    for sql, expected_rule in blocked.items():
        r = validate_sql(sql)
        assert not r.ok, sql
        assert r.rule == expected_rule, (sql, r.rule, expected_rule)

    engine = GuardedQueryEngine(max_rows=500)
    result = engine.validate_and_execute("SELECT COUNT(*) AS orders_n, ROUND(SUM(gmv_brl),2) AS gmv FROM semantic.orders")
    assert result["rows"] == [[96478, 13221498.11]], result["rows"]
    engine.close()

    # Defense at the database layer: even a direct write to the sandbox fails.
    raw_con = duckdb.connect(str(ROOT / "data" / "ai_sandbox.duckdb"), read_only=True)
    try:
        raw_con.execute("DROP TABLE semantic.orders")
        raise AssertionError("read-only connection unexpectedly allowed DROP")
    except duckdb.Error:
        pass
    finally:
        raw_con.close()

    # Orchestration repair loop: invalid table is blocked, model corrects once.
    fake = FakeLLM()
    assistant = DataAnalystAssistant(llm=fake, max_repairs=1)
    ans = assistant.answer("已送达订单数和GMV是多少？")
    assert ans.action == "sql", ans
    assert ans.attempts == 2, ans.attempts
    assert ans.result["rows"] == [[96478, 13221498.11]], ans.result["rows"]
    assistant.engine.close()
    print("AI guardrail tests PASS: 4 allowed, 14 blocked rule cases, read-only sandbox, bounded repair loop.")


if __name__ == "__main__":
    main()
