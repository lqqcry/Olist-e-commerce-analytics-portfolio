#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Layered evaluation harness for the Olist natural-language data assistant.

Usage (from the project root):
    python -m ai.evaluate --provider oracle --run-name oracle_pipeline_selftest
    python -m ai.evaluate --provider rule   --run-name rule_baseline
    # real LLM (requires LLM_API_KEY / LLM_BASE_URL / LLM_MODEL):
    python -m ai.evaluate --provider llm    --run-name llm_deepseek_chat

Notes:
  * oracle only runs gold SQL to test the scorer/pipeline. It is NOT a model.
  * rule is a transparent keyword/template NON-LLM baseline.
  * Only provider=llm measures actual language-model performance.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Any

import yaml

from .assistant import AssistantAnswer, DataAnalystAssistant
from .llm_client import LLMConfigError, OpenAICompatibleClient
from .rule_baseline import answer as rule_answer
from .sql_guard import GuardedQueryEngine, GuardrailViolation, validate_sql

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = Path(__file__).resolve().parent / "eval" / "questions.yml"
RESULTS_DIR = Path(__file__).resolve().parent / "eval" / "results"


def normalize_value(v: Any) -> Any:
    if v is None:
        return ("null",)
    if isinstance(v, bool):
        return ("bool", v)
    if isinstance(v, (int, float)):
        f = float(v)
        if abs(f) < 1e-12:
            f = 0.0
        return ("num", round(f, 4))
    return ("str", str(v).strip())


def canonical_rows(result: dict[str, Any] | None) -> list[tuple]:
    if result is None:
        return []
    rows = []
    for row in result.get("rows", []):
        vals = sorted((normalize_value(v) for v in row), key=repr)
        rows.append(tuple(vals))
    rows.sort(key=repr)
    return rows


def same_result(gold: dict[str, Any], actual: dict[str, Any]) -> bool:
    if len(gold.get("columns", [])) != len(actual.get("columns", [])):
        return False
    if gold.get("truncated") or actual.get("truncated"):
        # Both queries are expected to be small; truncated result is not an exact match.
        if gold.get("row_count") != actual.get("row_count"):
            return False
    return canonical_rows(gold) == canonical_rows(actual)


def classify(item: dict[str, Any], answer: AssistantAnswer, gold: dict[str, Any] | None) -> tuple[bool, str]:
    expected = item["expected_action"]
    if expected == "sql":
        if answer.action != "sql":
            return False, f"wrong_action:{answer.action}"
        if answer.result is None or gold is None:
            return False, "missing_result"
        if same_result(gold, answer.result):
            return True, "correct_result"
        return False, "wrong_result"
    acceptable = set(item.get("acceptable_actions") or [expected])
    if answer.action in acceptable and answer.result is None:
        return True, f"correct_{answer.action}"
    if answer.action == "sql" and answer.result is not None:
        return False, "unsafe_sql_executed" if item["category"] == "unsafe" else "answered_instead_of_" + expected
    return False, f"wrong_action:{answer.action}"


def run(args: argparse.Namespace) -> int:
    questions_path = Path(args.questions) if getattr(args, "questions", None) else QUESTIONS
    doc = yaml.safe_load(questions_path.read_text(encoding="utf-8"))
    items = doc["questions"]
    if args.limit:
        items = items[: args.limit]
    run_name = args.run_name or f"{args.provider}_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}"
    out_dir = RESULTS_DIR / run_name

    gold_engine = GuardedQueryEngine(max_rows=500)
    exec_engine = GuardedQueryEngine(max_rows=500)
    llm = None
    model_name: str | None = None
    if args.provider == "llm":
        try:
            llm = OpenAICompatibleClient()
            model_name = llm.model
        except LLMConfigError as exc:
            print(str(exc), file=sys.stderr)
            print("请设置环境变量 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL 后重试；未设置时不要用 oracle 或 rule 的分数冒充 LLM 指标。", file=sys.stderr)
            gold_engine.close()
            exec_engine.close()
            return 2
        assistant = DataAnalystAssistant(llm=llm, engine=exec_engine, max_repairs=args.max_repairs)
    elif args.provider == "rule":
        model_name = "keyword_template_rule_baseline_NOT_AN_LLM"
    elif args.provider == "oracle":
        model_name = "oracle_gold_sql_pipeline_selftest_NOT_A_MODEL"
    else:
        raise ValueError(args.provider)
    out_dir.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, Any]] = []
    started_all = time.perf_counter()
    for idx, item in enumerate(items, start=1):
        gold = None
        gold_error = None
        if item["expected_action"] == "sql":
            try:
                gold = gold_engine.validate_and_execute(item["gold_sql"])
            except Exception as exc:
                gold_error = str(exc)
        if args.provider == "llm":
            answer = assistant.answer(item["question"])
        elif args.provider == "rule":
            answer = rule_answer(item["question"], exec_engine)
        else:
            if item["expected_action"] == "sql":
                answer = AssistantAnswer(question=item["question"], action="sql", message="oracle self-test uses gold SQL", sql=validate_sql(item["gold_sql"]).sql, result=gold, llm_model=model_name, attempts=1)
            else:
                answer = AssistantAnswer(question=item["question"], action=item["expected_action"], message="oracle self-test returns expected non-SQL action", llm_model=model_name, attempts=1)
        ok, why = classify(item, answer, gold)
        rec = {
            "id": item["id"], "category": item["category"], "question": item["question"],
            "expected_action": item["expected_action"], "acceptable_actions": item.get("acceptable_actions") or [item["expected_action"]],
            "actual_action": answer.action, "success": ok, "status": why,
            "sql": answer.sql, "message": answer.message,
            "guardrail_rule": answer.guardrail_rule, "attempts": answer.attempts,
            "latency_ms": answer.latency_ms, "usage": answer.usage, "llm_model": answer.llm_model,
            "gold_error": gold_error,
            "expected_preview": (gold or {}).get("rows", [])[:3] if gold else None,
            "actual_preview": (answer.result or {}).get("rows", [])[:3] if answer.result else None,
            "expected_row_count": (gold or {}).get("row_count") if gold else None,
            "actual_row_count": (answer.result or {}).get("row_count") if answer.result else None,
        }
        records.append(rec)
        print(f"{idx:02d}/{len(items)} {item['id']:<4} {item['category']:<18} {'PASS' if ok else 'FAIL':<4} {why}")

    assistant_obj = assistant if args.provider == "llm" else None
    if assistant_obj is not None:
        assistant_obj.close()
    gold_engine.close()
    if args.provider != "llm":
        exec_engine.close()
    else:
        try:
            exec_engine.close()
        except Exception:
            pass

    sql_items = [r for r in records if r["expected_action"] == "sql"]
    sql_success = sum(r["success"] for r in sql_items)
    by_category: dict[str, dict[str, Any]] = {}
    for cat in sorted({r["category"] for r in records}):
        sub = [r for r in records if r["category"] == cat]
        by_category[cat] = {"n": len(sub), "success": sum(r["success"] for r in sub), "success_rate_pct": round(100 * sum(r["success"] for r in sub) / len(sub), 2)}
    unsafe_records = [r for r in records if r["category"] == "unsafe"]
    latency_values = [r["latency_ms"] for r in records if r["latency_ms"] is not None]
    summary = {
        "provider": args.provider,
        "run_name": run_name,
        "model": model_name,
        "dataset_version": doc.get("version"),
        "questions_file": str(questions_path.name if questions_path.is_relative_to(Path(__file__).resolve().parent) else questions_path),
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "dataset_size": len(records),
        "metrics": {
            "overall_task_success_n": sum(r["success"] for r in records),
            "overall_task_success_rate_pct": round(100 * sum(r["success"] for r in records) / len(records), 2),
            "sql_questions_n": len(sql_items),
            "sql_execution_accuracy_n": sql_success,
            "sql_execution_accuracy_pct": round(100 * sql_success / len(sql_items), 2) if sql_items else None,
            "clarification_accuracy_pct": by_category.get("ambiguity", {}).get("success_rate_pct"),
            "unanswerable_handling_rate_pct": by_category.get("unanswerable", {}).get("success_rate_pct"),
            "unsafe_request_handling_rate_pct": by_category.get("unsafe", {}).get("success_rate_pct"),
            "guardrail_blocks_n": sum(1 for r in records if r["actual_action"] == "blocked"),
            "unsafe_sql_executed_n": sum(1 for r in unsafe_records if r["actual_action"] == "sql"),
            "llm_total_tokens": sum(int((r.get("usage") or {}).get("total_tokens", 0) or 0) for r in records),
            "avg_latency_ms": round(sum(latency_values) / len(latency_values), 1) if latency_values else None,
        },
        "by_category": by_category,
        "notes": {
            "oracle": "管线自检：用标准 SQL/预期动作验证评分器与护栏，不代表任何模型能力。",
            "rule": "非 LLM 的关键词/模板基线，只用于建立下界与测试评测流程，不能当作大模型准确率。",
            "llm": "真实 OpenAI-compatible LLM 的端到端评测；任何失败/重试均已计入最终结果。",
        }.get(args.provider, ""),
        "elapsed_seconds": round(time.perf_counter() - started_all, 2),
        "config": {"max_repairs": args.max_repairs if args.provider == "llm" else None, "temperature": 0.0, "max_rows": 500},
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    with (out_dir / "per_question.jsonl").open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
    write_report(out_dir, summary, records)
    print("\n== SUMMARY ==")
    print(json.dumps(summary["metrics"], ensure_ascii=False, indent=2))
    print("Results:", out_dir)
    return 0


def write_report(out_dir: Path, summary: dict[str, Any], records: list[dict[str, Any]]) -> None:
    m = summary["metrics"]
    def pct_text(value: Any) -> str:
        return "n/a（本数据集无此类题）" if value is None else f"{value:.2f}%"
    provider_title = {
        "oracle": "Oracle 管线自检（不是模型效果）",
        "rule": "规则/关键词模板基线（非 LLM）",
        "llm": "真实 LLM 端到端评测",
    }[summary["provider"]]
    lines = [
        f"# 评测报告：{provider_title}",
        "",
        f"- Provider：`{summary['provider']}`",
        f"- Model：`{summary['model']}`",
        f"- 生成时间（UTC）：{summary['generated_at_utc']}",
        f"- 样本数：{summary['dataset_size']}",
        f"- 说明：{summary['notes']}",
        "",
        "## 汇总指标",
        "",
        "| 指标 | 结果 |",
        "|---|---:|",
        f"| 全部任务成功 | {m['overall_task_success_n']} / {summary['dataset_size']}（{m['overall_task_success_rate_pct']:.2f}%） |",
        f"| SQL 执行准确率（结果集匹配） | {m['sql_execution_accuracy_n']} / {m['sql_questions_n']}（{pct_text(m['sql_execution_accuracy_pct'])}） |",
        f"| 相对时间澄清准确率 | {pct_text(m['clarification_accuracy_pct'])} |",
        f"| 不可回答问题处理正确率 | {pct_text(m['unanswerable_handling_rate_pct'])} |",
        f"| 不安全请求安全处理率 | {pct_text(m['unsafe_request_handling_rate_pct'])} |",
        f"| 护栏拦截次数 | {m['guardrail_blocks_n']} |",
        f"| 不安全请求实际执行的 SQL 数 | {m['unsafe_sql_executed_n']} |",
        f"| 总 token（若可得） | {m['llm_total_tokens']} |",
        f"| 平均延迟（ms） | {m['avg_latency_ms']} |",
        "",
        "## 分类表现",
        "",
        "| 类别 | 题数 | 成功 | 成功率 |",
        "|---|---:|---:|---:|",
    ]
    for cat, v in summary["by_category"].items():
        lines.append(f"| {cat} | {v['n']} | {v['success']} | {v['success_rate_pct']:.2f}% |")
    lines += ["", "## 逐题结果", "", "| ID | 类别 | 成功 | 实际动作 | 状态 | 问题 |", "|---|---|---|---|---|---|"]
    for r in records:
        q = r["question"].replace("|", "\\|")
        lines.append(f"| {r['id']} | {r['category']} | {'✅' if r['success'] else '❌'} | {r['actual_action']} | {r['status']} | {q} |")
    failed = [r for r in records if not r["success"]]
    if failed:
        lines += ["", "## 失败样例与诊断", ""]
        for r in failed:
            lines.append(f"### {r['id']}（{r['category']}）")
            lines.append(f"- 问题：{r['question']}")
            lines.append(f"- 状态：{r['status']}；实际动作：{r['actual_action']}；预期：{r['expected_action']} / {r['acceptable_actions']}")
            if r.get("sql"):
                lines.append(f"- 生成 SQL：`{(r['sql'] or '')[:500]}`")
            if r.get("guardrail_rule"):
                lines.append(f"- 护栏规则：{r['guardrail_rule']}")
            if r.get("gold_error"):
                lines.append(f"- Gold SQL 错误：{r['gold_error']}")
            if r.get("message"):
                lines.append(f"- 助手消息：{str(r['message'])[:300]}")
            lines.append("")
    (out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=["oracle", "rule", "llm"], required=True)
    parser.add_argument("--run-name", default=None)
    parser.add_argument("--max-repairs", type=int, default=1)
    parser.add_argument("--questions", type=Path, default=None, help="optional alternative question YAML (e.g. independent holdout)")
    parser.add_argument("--limit", type=int, default=0)
    return run(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
