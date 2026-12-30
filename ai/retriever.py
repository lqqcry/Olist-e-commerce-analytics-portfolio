#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic metric-definition retrieval and few-shot selection.

This is intentionally lightweight and auditable (keyword + character-bigram
overlap), not an embedding vector database. Its job is to put the approved
metric definitions and similar validated SQL examples into the LLM context.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

SEMANTIC_DIR = Path(__file__).resolve().parent / "semantic"


def _norm(text: str) -> str:
    return "".join(text.lower().split())


def _bigrams(text: str) -> set[str]:
    t = _norm(text)
    return {t[i:i + 2] for i in range(max(len(t) - 1, 0))}


@dataclass
class RetrievalResult:
    metric_keys: list[str]
    metrics: list[dict[str, Any]]
    examples: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {"metric_keys": self.metric_keys, "metrics": self.metrics, "examples": self.examples}


class MetricRetriever:
    def __init__(self, semantic_dir: Path | str | None = None):
        self.semantic_dir = Path(semantic_dir or SEMANTIC_DIR)
        self.catalog = yaml.safe_load((self.semantic_dir / "metrics.yml").read_text(encoding="utf-8"))
        self.examples_doc = yaml.safe_load((self.semantic_dir / "examples.yml").read_text(encoding="utf-8"))
        self.examples = self.examples_doc.get("examples", [])

    def retrieve(self, question: str, k_metrics: int = 4, k_examples: int = 3) -> RetrievalResult:
        q = _norm(question)
        scored: list[tuple[float, str]] = []
        for key, meta in self.catalog["metrics"].items():
            score = 0.0
            for kw in meta.get("keywords", []):
                k = _norm(str(kw))
                if k and k in q:
                    score += 10.0 + len(k)
            label = _norm(meta.get("label", ""))
            if label and label in q:
                score += 5.0
            if score > 0:
                scored.append((score, key))
        scored.sort(key=lambda x: (-x[0], x[1]))
        chosen = [k for _, k in scored[:k_metrics]]
        if not chosen:
            chosen = ["gmv", "delivered_orders", "late_rate", "avg_review"]
        metrics = [{"key": k, **self.catalog["metrics"][k]} for k in chosen]

        qgrams = _bigrams(question)
        ex_scored: list[tuple[float, int, dict[str, Any]]] = []
        chosen_set = set(chosen)
        for idx, ex in enumerate(self.examples):
            egrams = _bigrams(ex["question"])
            union = qgrams | egrams
            sim = len(qgrams & egrams) / len(union) if union else 0.0
            tag_overlap = len(chosen_set & set(ex.get("tags", [])))
            score = sim * 10.0 + tag_overlap * 1.5
            ex_scored.append((score, idx, ex))
        ex_scored.sort(key=lambda x: (-x[0], x[1]))
        examples = [ex for score, _, ex in ex_scored[:k_examples] if score > 0]
        if not examples:
            examples = [self.examples[0]] if self.examples else []
        return RetrievalResult(chosen, metrics, examples)

    def schema_prompt(self) -> str:
        """Compact schema block for the LLM system prompt."""
        lines = ["可用表（只允许 semantic schema）："]
        for table_name, table in self.catalog["tables"].items():
            lines.append(f"\n### {table_name}\n{table['description']}\n字段：")
            for col, desc in table["columns"].items():
                lines.append(f"- {col}: {desc}")
        return "\n".join(lines)

    def rules_text(self) -> str:
        return "\n".join(f"- {r}" for r in self.catalog["hard_rules"])

    def not_available_text(self) -> str:
        return "\n".join(f"- {r}" for r in self.catalog["not_available"])

    def format_retrieved(self, result: RetrievalResult) -> str:
        lines = ["## 与本问题相关的已批准指标口径"]
        for m in result.metrics:
            lines.append(
                f"\n### {m['label']}（{m['key']}）\n"
                f"- 表：{m['table']}\n- 定义：{m['definition']}\n- 口径表达式参考：{m['expression']}"
            )
        lines.append("\n## 相似问题与已验证 SQL 示例（仅作风格/口径参考；不要照抄不相关条件）")
        for i, ex in enumerate(result.examples, start=1):
            lines.append(f"\n示例 {i}\n问：{ex['question']}\nSQL：\n```sql\n{ex['sql']}\n```")
        return "\n".join(lines)
