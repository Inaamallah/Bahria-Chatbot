"""A Groq model as the DeepEval judge (DeepEval calls OpenAI by default).

DeepEval sends a prompt and, for most steps, a pydantic class the answer must fit. The model is
asked for JSON (Groq's json_object mode) and the answer is checked against that class. Calls are
retried when Groq says 429 (too many requests) or has a server error, waiting as long as Groq asks.
A 413 (request over the token limit) is raised to the caller, which retries with shorter chunks.
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Optional

import httpx
from deepeval.models import DeepEvalBaseLLM
from pydantic import BaseModel

from ingestion import settings

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def json_from(text: str) -> dict:
    """The JSON object in a model answer, also when it is wrapped in ``` fences or extra words."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        found = re.search(r"\{.*\}", text, re.S)
        if not found:
            raise
        return json.loads(found.group(0))


class GroqJudge(DeepEvalBaseLLM):
    def __init__(self, model: Optional[str] = None, key: Optional[str] = None, transport: Optional[httpx.BaseTransport] = None):
        self.key = key or os.environ.get("GROQ_API_KEY", "")
        if not self.key:
            raise RuntimeError("GROQ_API_KEY is not set (put it in ../.env)")
        self.transport = transport
        self.calls = 0
        super().__init__(model or settings.EVAL_JUDGE_MODEL)

    def load_model(self):
        return httpx.Client(transport=self.transport, timeout=settings.EVAL_JUDGE_TIMEOUT_SECONDS)

    def get_model_name(self) -> str:
        return f"groq:{self.name}"

    def _ask(self, prompt: str, want_json: bool) -> str:
        body = {"model": self.name, "temperature": 0,
                "messages": [{"role": "user", "content": prompt}]}
        if want_json:
            body["response_format"] = {"type": "json_object"}
        for attempt in range(1, settings.EVAL_JUDGE_RETRIES + 1):
            try:
                r = self.model.post(GROQ_URL, headers={"Authorization": f"Bearer {self.key}"}, json=body)
            except httpx.TransportError:
                if attempt == settings.EVAL_JUDGE_RETRIES:
                    raise
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                if attempt == settings.EVAL_JUDGE_RETRIES:
                    r.raise_for_status()
                try:
                    wait = float(r.headers.get("retry-after", ""))
                except ValueError:
                    wait = 2 ** attempt
                time.sleep(min(wait, 120))
                continue
            r.raise_for_status()
            self.calls += 1
            return r.json()["choices"][0]["message"]["content"]
        raise RuntimeError("unreachable")

    def generate(self, prompt: str, schema: Optional[type[BaseModel]] = None, **kwargs):
        text = self._ask(prompt, want_json=True)
        return schema.model_validate(json_from(text)) if schema else text

    async def a_generate(self, prompt: str, schema: Optional[type[BaseModel]] = None, **kwargs):
        return self.generate(prompt, schema=schema)

    def supports_json_mode(self) -> bool:
        return True

    def supports_structured_outputs(self) -> bool:
        return True
