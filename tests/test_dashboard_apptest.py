#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Headless smoke tests for app/dashboard.py using Streamlit AppTest.

Run from the project root:
    python tests/test_dashboard_apptest.py
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app" / "dashboard.py"


def main() -> None:
    at = AppTest.from_file(str(APP), default_timeout=90).run()
    assert not at.exception, [e.message for e in at.exception]
    assert [t.label for t in at.tabs] == ["📈 经营概览", "🚚 履约体验", "👥 客户价值", "📚 口径与说明"]
    assert len(at.metric) == 14
    assert len(at.dataframe) == 3
    kpis = {m.label: m.value for m in at.metric[:5]}
    assert kpis["已送达订单"] == "96,203", kpis
    assert kpis["延迟率"] == "8.13%", kpis

    # State filter: RJ only
    at.sidebar.multiselect[0].set_value(["RJ"])
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    kpis_rj = {m.label: m.value for m in at.metric[:5]}
    assert kpis_rj["已送达订单"] == "12,310", kpis_rj
    assert kpis_rj["延迟率"] == "13.52%", kpis_rj

    # Date filter: RJ, Q1 2018
    at.sidebar.date_input[0].set_value((date(2018, 1, 1), date(2018, 3, 31)))
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    kpis_q1 = {m.label: m.value for m in at.metric[:5]}
    assert kpis_q1["已送达订单"] == "2,593", kpis_q1
    assert kpis_q1["延迟率"] == "29.31%", kpis_q1

    # Empty selection must show a friendly warning, not crash.
    at.sidebar.multiselect[0].set_value([])
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert any("至少选择一个客户州" in w.value for w in at.warning)
    print("Dashboard AppTest PASS: default view, state filter, date filter, empty-selection guard.")


if __name__ == "__main__":
    main()
