#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimal OpenAI-compatible chat-completions client.

Configuration via environment variables (never commit secrets):
    LLM_API_KEY   required. Also accepts DEEPSEEK_API_KEY or OPENAI_API_KEY.
    LLM_BASE_URL  default https://api.deepseek.com
    LLM_MODEL     default deepseek-chat
    LLM_TIMEOUT   default 90 seconds
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

import requests

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER_MARKERS = ("replace_with", "your_real", "your-key", "your_key", "sk-your-key", "你的key", "你的真实key")


def _looks_like_placeholder(value: str) -> bool:
    low = value.strip().lower()
    return (not low) or len(low) < 12 or any(m in low for m in PLACEHOLDER_MARKERS)


def save_project_env(api_key: str, base_url: str, model: str, path: Path | str | None = None) -> Path:
    """Persist local-only credentials to git-ignored olist-flagship/.env.

    Never prints or logs the key. This is intended for a single-user local
    portfolio environment, not a hosted multi-tenant deployment.
    """
    if not api_key or _looks_like_placeholder(api_key):
        raise ValueError("API Key 为空或仍是占位符。")
    env_file = Path(path or os.environ.get("OLIST_ENV_FILE") or PROJECT_ROOT / ".env")
    lines = [
        "# Local credentials, ignored by Git. Do not commit or share this file.",
        f"LLM_API_KEY={api_key.strip()}",
        f"LLM_BASE_URL={(base_url or 'https://api.deepseek.com').strip()}",
        f"LLM_MODEL={(model or 'deepseek-chat').strip()}",
    ]
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.environ["LLM_API_KEY"] = api_key.strip()
    os.environ["LLM_BASE_URL"] = (base_url or "https://api.deepseek.com").strip()
    os.environ["LLM_MODEL"] = (model or "deepseek-chat").strip()
    return env_file


def load_project_env(path: Path | str | None = None) -> bool:
    """Load KEY=VALUE pairs from git-ignored olist-flagship/.env if present.

    Existing process environment variables take precedence. Values are never logged.
    """
    env_file = Path(path or os.environ.get("OLIST_ENV_FILE") or PROJECT_ROOT / ".env")
    if not env_file.exists():
        return False
    try:
        for raw in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key.lower().endswith("_api_key") and _looks_like_placeholder(value):
                continue
            if key and key not in os.environ:
                os.environ[key] = value
        return True
    except OSError:
        return False


class LLMConfigError(RuntimeError):
    pass


class LLMRequestError(RuntimeError):
    pass


@dataclass
class LLMResponse:
    content: str
    model: str
    usage: dict[str, Any]
    latency_ms: float
    attempts: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class OpenAICompatibleClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None, model: str | None = None, timeout: float | None = None, max_retries: int = 2):
        load_project_env()
        self.api_key = api_key or os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("OPENAI_API_KEY")
        if not self.api_key:
            raise LLMConfigError("未配置 LLM_API_KEY（或 DEEPSEEK_API_KEY / OPENAI_API_KEY）。")
        self.base_url = (base_url or os.environ.get("LLM_BASE_URL") or "https://api.deepseek.com").rstrip("/")
        self.model = model or os.environ.get("LLM_MODEL") or "deepseek-chat"
        self.timeout = float(timeout or os.environ.get("LLM_TIMEOUT", "90"))
        self.max_retries = max_retries
        self.endpoint = self.base_url if self.base_url.endswith("/chat/completions") else self.base_url + "/chat/completions"

    def chat(self, messages: list[dict[str, str]], temperature: float = 0.0) -> LLMResponse:
        payload = {"model": self.model, "messages": messages, "temperature": temperature, "stream": False}
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        started = time.perf_counter()
        last_error: str | None = None
        for attempt in range(1, self.max_retries + 2):
            try:
                response = requests.post(self.endpoint, headers=headers, json=payload, timeout=self.timeout)
            except requests.RequestException as exc:
                last_error = f"网络请求失败: {type(exc).__name__}"
                if attempt <= self.max_retries:
                    time.sleep(min(2 * attempt, 5))
                    continue
                raise LLMRequestError(last_error) from exc
            if response.status_code in (429, 500, 502, 503, 504) and attempt <= self.max_retries:
                time.sleep(min(2 * attempt, 5))
                last_error = f"HTTP {response.status_code}"
                continue
            if response.status_code >= 400:
                # Do not include response headers or keys. Truncate body defensively.
                raise LLMRequestError(f"LLM API 返回 HTTP {response.status_code}: {response.text[:300]}")
            try:
                data = response.json()
                content = data["choices"][0]["message"]["content"]
            except Exception as exc:
                raise LLMRequestError(f"无法解析 LLM 响应结构: {str(exc)[:160]}") from exc
            latency = (time.perf_counter() - started) * 1000
            return LLMResponse(content=content or "", model=data.get("model", self.model), usage=data.get("usage", {}) or {}, latency_ms=round(latency, 1), attempts=attempt)
        raise LLMRequestError(last_error or "LLM 请求失败")


def parse_json_object(text: str) -> dict[str, Any]:
    """Extract the first JSON object from a model response."""
    if not text or not text.strip():
        raise ValueError("empty model output")
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].lstrip()
    start = cleaned.find("{")
    if start < 0:
        raise ValueError("no JSON object found")
    obj, _ = json.JSONDecoder().raw_decode(cleaned[start:])
    if not isinstance(obj, dict):
        raise ValueError("JSON root is not an object")
    return obj
