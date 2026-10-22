"""A Gemini model (Google AI Studio) as the DeepEval judge; the same job as groq_judge.py.

The free tier counts requests per minute and per day, so calls are spaced by
settings.EVAL_GEMINI_SECONDS_BETWEEN_CALLS and a 429 is retried after the delay Google asks for.
Gemini reads very long texts, so the chunks are not cut.
"""
from __future__ import annotations

import os
import re
import time
from typing import Optional

import httpx
from deepeval.models import DeepEvalBaseLLM
from pydantic import BaseModel

from groq_judge import json_from
from ingestion import settings

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class DailyLimitReached(RuntimeError):
    """Google says the free daily quota is used up; retrying today will not help."""


class GeminiJudge(DeepEvalBaseLLM):
    def __init__(self, model: Optional[str] = None, key: Optional[str] = None, transport: Optional[httpx.BaseTransport] = None):
        self.key = key or os.environ.get("GEMINI_API_KEY", "")
        if not self.key:
            raise RuntimeError("GEMINI_API_KEY is not set (put it in ../.env; free key from Google AI Studio)")
        self.transport = transport
        self.calls = 0
        self._last_call = 0.0
        super().__init__(model or settings.EVAL_GEMINI_MODEL)

    def load_model(self):
        return httpx.Client(transport=self.transport, timeout=settings.EVAL_JUDGE_TIMEOUT_SECONDS)

    def get_model_name(self) -> str:
        return f"gemini:{self.name}"

    def _wait_turn(self) -> None:
        gap = settings.EVAL_GEMINI_SECONDS_BETWEEN_CALLS - (time.monotonic() - self._last_call)
        if gap > 0 and self.transport is None:
            time.sleep(gap)
        self._last_call = time.monotonic()

    def _ask(self, prompt: str) -> str:
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}
        for attempt in range(1, settings.EVAL_GEMINI_RETRIES + 1):
            self._wait_turn()
            try:
                r = self.model.post(GEMINI_URL.format(model=self.name), headers={"x-goog-api-key": self.key}, json=body)
            except httpx.TransportError:
                if attempt == settings.EVAL_GEMINI_RETRIES:
                    raise
                time.sleep(2 ** min(attempt, 6))
                continue
            if r.status_code == 429 and "PerDay" in r.text:
                raise DailyLimitReached(r.text[:300])
            if r.status_code == 429 or r.status_code >= 500:
                if attempt == settings.EVAL_GEMINI_RETRIES:
                    r.raise_for_status()
                asked = re.search(r'"retryDelay":\s*"(\d+(?:\.\d+)?)s"', r.text)
                wait = float(asked.group(1)) + 1 if asked else 2 ** min(attempt, 6)
                if self.transport is None:
                    time.sleep(min(wait, 120))
                continue
            r.raise_for_status()
            self.calls += 1
            parts = r.json()["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts if not p.get("thought"))
        raise RuntimeError("unreachable")

    def generate(self, prompt: str, schema: Optional[type[BaseModel]] = None, **kwargs):
        text = self._ask(prompt)
        return schema.model_validate(json_from(text)) if schema else text

    async def a_generate(self, prompt: str, schema: Optional[type[BaseModel]] = None, **kwargs):
        return self.generate(prompt, schema=schema)

    def supports_json_mode(self) -> bool:
        return True

    def supports_structured_outputs(self) -> bool:
        return True
