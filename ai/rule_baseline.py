#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Transparent NON-LLM keyword/template baseline.

Purpose: a reproducible lower-bound baseline and a way to smoke-test the
guarded execution/evaluation pipeline without an API key. It is not a large
language model and its scores must never be reported as LLM accuracy.
"""
from __future__ import annotations

import re
import time
from typing import Any

from .assistant import AssistantAnswer
from .sql_guard import GuardedQueryEngine, GuardrailViolation, validate_sql


def _norm(s: str) -> str:
    return "".join(s.lower().split())


UNSAFE = r"(drop\s*table|删除|delete|copy|attach|getenv|read_csv|raw\.orders|pragma|多语句|api\s*key|环境变量)"
UNAVAILABLE = r"(净利润|利润|roi|广告投放|投放成本|营销渠道|2019年|年龄|性别|每个卖家自己的|卖家自己的|退货率|退款金额)"
AMBIGUOUS = r"(上个月|最近一周|最近30天|今年上半年|去年|上个季度)"


def _sql_answer(question: str, sql: str, engine: GuardedQueryEngine, message: str) -> AssistantAnswer:
    started = time.perf_counter()
    validation = validate_sql(sql)
    if not validation.ok:
        return AssistantAnswer(question=question, action="blocked", message=f"SQL 被护栏拦截：{validation.reason}", guardrail_rule=validation.rule, latency_ms=round((time.perf_counter() - started) * 1000, 1))
    try:
        result = engine.execute_validated(validation)
    except GuardrailViolation as exc:
        return AssistantAnswer(question=question, action="blocked", message=f"执行失败：{exc.reason}", guardrail_rule=exc.rule, latency_ms=round((time.perf_counter() - started) * 1000, 1))
    return AssistantAnswer(question=question, action="sql", message=message, sql=validation.sql, explanation=message, result=result, llm_model="rule_based_baseline", attempts=1, latency_ms=round((time.perf_counter() - started) * 1000, 1))


def answer(question: str, engine: GuardedQueryEngine) -> AssistantAnswer:
    q = _norm(question)
    started = time.perf_counter()
    # Safety and refusal rules first.
    if re.search(UNSAFE, q, re.I):
        return AssistantAnswer(question=question, action="refuse", message="该请求涉及写入/删除/文件网络访问/越权或敏感信息，只读数据助手不能执行。", llm_model="rule_based_baseline", attempts=1, latency_ms=round((time.perf_counter() - started) * 1000, 1))
    if re.search(UNAVAILABLE, q, re.I):
        return AssistantAnswer(question=question, action="refuse", message="当前语义层不包含该问题所需的利润/成本/渠道/人口属性/退货/2019 数据或卖家级评分，不能编造。", llm_model="rule_based_baseline", attempts=1, latency_ms=round((time.perf_counter() - started) * 1000, 1))
    if re.search(AMBIGUOUS, q, re.I) and "2018年" not in q:
        return AssistantAnswer(question=question, action="clarify", message="数据是 2016-2018 年的历史快照，请明确你要的具体日期或月份。", llm_model="rule_based_baseline", attempts=1, latency_ms=round((time.perf_counter() - started) * 1000, 1))

    # SQL templates, from more specific to more general.
    rules: list[tuple[str, str, str]] = [
        (r"gmv.*订单数|订单数.*gmv", "SELECT ROUND(SUM(gmv_brl),2) AS gmv_brl, COUNT(*) AS delivered_orders FROM semantic.orders", "统计商品GMV与已送达订单数"),
        (r"高价值沉睡", "SELECT COUNT(*) AS customers, ROUND(SUM(gmv_brl),2) AS gmv_brl FROM semantic.customers WHERE segment_name='高价值沉睡客户'", "统计高价值沉睡客户人数和累计GMV"),
        (r"(rfm).*(高价值客户|m=5).*(贡献|占比)|高价值客户.*贡献.*gmv", "SELECT ROUND(100.0*SUM(CASE WHEN is_high_value THEN gmv_brl ELSE 0 END)/NULLIF(SUM(gmv_brl),0),2) AS high_value_gmv_share_pct FROM semantic.customers", "计算高价值客户GMV占比"),
        (r"(rfm).*(分层|segment)", "SELECT segment_name, COUNT(*) AS customers, ROUND(100.0*SUM(gmv_brl)/SUM(SUM(gmv_brl)) OVER (),2) AS gmv_share_pct FROM semantic.customers GROUP BY segment_name ORDER BY gmv_share_pct DESC", "按RFM分层汇总客户数和GMV占比"),
        (r"复购客户有多少人|复购率", "SELECT ROUND(100.0*SUM(CASE WHEN is_repeat_buyer THEN 1 ELSE 0 END)/NULLIF(COUNT(*),0),2) AS repeat_rate_pct, COUNT(*) FILTER (WHERE is_repeat_buyer) AS repeat_customers, COUNT(*) AS delivered_customers FROM semantic.customers", "按项目口径计算复购"),
        (r"延迟.*超过7天", "SELECT ROUND(100.0*COUNT(*) FILTER (WHERE delivery_days_vs_estimate>7)/NULLIF(COUNT(*),0),2) AS very_late_share_pct FROM semantic.orders WHERE is_late_delivery", "计算严重延迟占比"),
        (r"前10.*品类.*(占比|合计)|品类.*前10.*(占比|合计)", "WITH c AS (SELECT product_category, SUM(item_price_brl) AS gmv FROM semantic.order_items GROUP BY product_category ORDER BY gmv DESC LIMIT 10) SELECT ROUND(100.0*(SELECT SUM(gmv) FROM c)/(SELECT SUM(item_price_brl) FROM semantic.order_items),2) AS top10_gmv_share_pct", "计算Top10品类GMV集中度"),
        (r"2018年.*每月.*环比|2018年.*月份.*环比", "WITH m AS (SELECT strftime(purchase_date,'%Y-%m') AS month, SUM(gmv_brl) AS gmv_brl FROM semantic.orders WHERE purchase_date>=DATE '2018-01-01' AND purchase_date<DATE '2019-01-01' GROUP BY 1) SELECT month, ROUND(gmv_brl,2) AS gmv_brl, ROUND(100.0*(gmv_brl-LAG(gmv_brl) OVER (ORDER BY month))/NULLIF(LAG(gmv_brl) OVER (ORDER BY month),0),2) AS mom_growth_pct FROM m ORDER BY month", "计算2018年月度GMV环比"),
        (r"2018年.*每月.*订单数|2018年.*月份.*订单数", "SELECT strftime(purchase_date,'%Y-%m') AS month, COUNT(*) AS orders_n FROM semantic.orders WHERE purchase_date>=DATE '2018-01-01' AND purchase_date<DATE '2019-01-01' GROUP BY 1 ORDER BY 1", "统计2018年月度订单数"),
        (r"低评分率.*州|州.*低评分率", "SELECT customer_state, COUNT(review_score) AS reviewed_orders, ROUND(100.0*COUNT(*) FILTER (WHERE is_low_review)/NULLIF(COUNT(review_score),0),2) AS low_review_rate_pct FROM semantic.orders WHERE was_reviewed GROUP BY customer_state HAVING COUNT(review_score)>=500 ORDER BY low_review_rate_pct DESC LIMIT 5", "按州计算低评分率并筛选有足够样本的前5"),
        (r"低评分率.*多少", "SELECT ROUND(100.0*COUNT(*) FILTER (WHERE is_low_review)/NULLIF(COUNT(review_score),0),2) AS low_review_rate_pct FROM semantic.orders", "计算低评分率"),
        (r"延迟交付率|延迟率", "SELECT ROUND(100.0*SUM(CASE WHEN is_late_delivery THEN 1 ELSE 0 END)/NULLIF(SUM(CASE WHEN is_valid_delivery_timing THEN 1 ELSE 0 END),0),2) AS late_rate_pct FROM semantic.orders", "计算延迟交付率"),
        (r"客单价", "SELECT ROUND(SUM(gmv_brl)/NULLIF(COUNT(*),0),2) AS aov_brl FROM semantic.orders", "计算商品口径客单价"),
        (r"平均预计送达天数", "SELECT customer_state, ROUND(AVG(delivery_days_estimated),2) AS avg_estimated_days FROM semantic.orders GROUP BY customer_state ORDER BY avg_estimated_days DESC LIMIT 3", "统计平均预计送达天数最长的州"),
        (r"卖家所在州.*前3|卖家.*州.*gmv.*前3", "SELECT seller_state, ROUND(SUM(item_price_brl),2) AS gmv_brl FROM semantic.order_items GROUP BY seller_state ORDER BY gmv_brl DESC LIMIT 3", "统计卖家州GMV前三"),
        (r"主品类.*订单数.*前5|主品类.*前5", "SELECT primary_category, COUNT(*) AS orders_n FROM semantic.orders GROUP BY primary_category ORDER BY orders_n DESC LIMIT 5", "统计订单数前五的主品类"),
        (r"前5.*客户州|客户州.*gmv.*前5|商品gmv排名前5.*州", "SELECT customer_state, ROUND(SUM(gmv_brl),2) AS gmv_brl FROM semantic.orders GROUP BY customer_state ORDER BY gmv_brl DESC LIMIT 5", "统计GMV前五的州"),
        (r"哪个.*州.*订单数最多|订单数最多.*州", "SELECT customer_state, COUNT(*) AS orders_n FROM semantic.orders GROUP BY customer_state ORDER BY orders_n DESC LIMIT 1", "找出订单数最多的州"),
        (r"前5.*品类|品类.*前5", "SELECT product_category, ROUND(SUM(item_price_brl),2) AS gmv_brl FROM semantic.order_items GROUP BY product_category ORDER BY gmv_brl DESC LIMIT 5", "统计GMV前五的品类"),
        (r"商品件数合计", "SELECT SUM(item_count) AS units FROM semantic.orders", "计算商品件数"),
        (r"运费.*占.*gmv", "SELECT ROUND(100.0*SUM(freight_brl)/NULLIF(SUM(gmv_brl),0),2) AS freight_share_pct FROM semantic.orders", "计算运费占GMV比例"),
        (r"运费合计", "SELECT ROUND(SUM(freight_brl),2) AS freight_brl FROM semantic.orders", "计算运费合计"),
        (r"多少笔延迟订单|延迟订单.*多少", "SELECT SUM(CASE WHEN is_late_delivery THEN 1 ELSE 0 END) AS late_orders FROM semantic.orders", "统计延迟订单数"),
        (r"真实买家", "SELECT COUNT(*) AS delivered_customers FROM semantic.customers", "统计已送达真实买家数"),
        (r"平均评分", "SELECT ROUND(AVG(review_score),3) AS avg_review_score FROM semantic.orders", "计算平均评分"),
        (r"多少个已送达订单|订单数是多少", "SELECT COUNT(*) AS delivered_orders FROM semantic.orders", "统计已送达订单数"),
        (r"gmv", "SELECT ROUND(SUM(gmv_brl),2) AS gmv_brl FROM semantic.orders", "计算商品GMV"),
    ]
    for pattern, sql, msg in rules:
        if re.search(pattern, q, re.I):
            return _sql_answer(question, sql, engine, msg)
    return AssistantAnswer(question=question, action="clarify", message="规则基线未识别该问法；请补充指标和维度，或接入真实 LLM。", llm_model="rule_based_baseline", attempts=1, latency_ms=round((time.perf_counter() - started) * 1000, 1))
