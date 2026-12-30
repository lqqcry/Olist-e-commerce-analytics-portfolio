#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Headless UI smoke test for app/ai_assistant.py.

Uses the clearly-labelled non-LLM rule demo mode; does NOT call any external API.
Run from the project root:
    python tests/test_ai_app_apptest.py
"""
from __future__ import annotations

import sys
from pathlib import Path
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    at = AppTest.from_file(str(ROOT / "app" / "ai_assistant.py"), default_timeout=90).run()
    assert not at.exception, [e.message for e in at.exception]
    # Works whether or not a local key is configured: shows setup guidance or key-detected status, never crashes.
    guidance = [i.value for i in at.info] + [s.value for s in at.success]
    assert any("API Key" in text for text in guidance), guidance

    # Switch to explicitly labelled non-LLM rule demo.
    at.sidebar.radio[0].set_value("规则演示（非 LLM）")
    at.run()
    assert not at.exception, [e.message for e in at.exception]

    # Click the first suggested question and verify a real guarded query result renders.
    button = [b for b in at.button if "GMV" in b.label][0]
    button.click()
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert len(at.session_state.messages) == 1
    answer = at.session_state.messages[-1]["answer"]
    assert answer["action"] == "sql", answer
    assert answer["llm_model"] == "rule_based_baseline"
    assert answer["result"]["rows"] == [[13221498.11, 96478]], answer["result"]["rows"]
    assert len(at.dataframe) == 1
    print("AI assistant AppTest PASS: no-key guidance, labelled rule demo, guarded SQL result rendering.")


if __name__ == "__main__":
    main()
