"""Optional LLM narration over graph facts.

The LLM never sees the spreadsheet and never decides what is true. It receives
the facts produced by Relate traversals and recalculation, and rewrites the
deterministic answer in plainer language. Without an API key, or on any error,
the deterministic answer is returned unchanged.
"""
from __future__ import annotations

import json
import logging

import httpx

from . import config

log = logging.getLogger("formulagraph.llm")

SYSTEM = (
    "You are a financial-model auditor. Answer the user's question about a spreadsheet using ONLY the "
    "facts JSON, which was produced by traversing the workbook's dependency graph. Never invent cells, "
    "numbers, or causes that are not in the facts. Cite cells as Sheet!A1. Keep it under 140 words, "
    "use short paragraphs or a short list, and end with one concrete recommendation if the facts "
    "include risks."
)


def enabled() -> bool:
    return (config.LLM_PROVIDER == "openai" and bool(config.OPENAI_API_KEY)) or (
        config.LLM_PROVIDER == "gemini" and bool(config.GEMINI_API_KEY))


def provider_name() -> str | None:
    return config.LLM_PROVIDER if enabled() else None


def narrate(question: str, facts: dict, draft: str) -> str | None:
    if not enabled():
        return None
    prompt = (f"Question: {question}\n\nFacts (from graph traversal):\n"
              f"{json.dumps(facts, default=str)[:12000]}\n\nDraft answer:\n{draft}\n\n"
              "Rewrite the draft as the final answer.")
    try:
        if config.LLM_PROVIDER == "openai":
            return _openai(prompt)
        return _gemini(prompt)
    except Exception as e:  # network, quota, schema changes: fall back silently
        log.warning("LLM narration failed: %s", e)
        return None


def _openai(prompt: str) -> str:
    r = httpx.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
        json={"model": config.LLM_MODEL or "gpt-4o-mini", "temperature": 0.2,
              "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]},
        timeout=25,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()


def _gemini(prompt: str) -> str:
    model = config.LLM_MODEL or "gemini-2.5-flash"
    r = httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": config.GEMINI_API_KEY},
        json={"systemInstruction": {"parts": [{"text": SYSTEM}]},
              "contents": [{"role": "user", "parts": [{"text": prompt}]}],
              "generationConfig": {"temperature": 0.2}},
        timeout=25,
    )
    r.raise_for_status()
    parts = r.json()["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts).strip()
