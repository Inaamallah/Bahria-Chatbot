"""Step 4 of the chatbot (guide §8.4): a small AI model reads the question and returns JSON.

It gives retrieval an English rewrite of the question (the text the searches use), the campus the
student named and the intent. The key is read from `.env` (GEMINI_API_KEY, backup GROQ_API_KEY). With
no key, or when every call fails, the question is searched as typed and the reason is reported:
retrieval still works, only the rewrite and the campus guess are missing.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Optional

import httpx

from ingestion import settings

INSTRUCTIONS = """You prepare a student's question for a search of Bahria University web pages.
Return only JSON with these keys:
  "english_question": the question rewritten as one clear English question (translate Urdu or Roman Urdu; keep programme names and codes such as "BS (CS)" exactly),
  "campus": one of {campuses} or null. Only when the student names a campus or its city,
  "intents": a list of any of: fees, dates, admission, programmes, faculty, contact, policy, other,
  "in_scope": false only if the question has nothing to do with Bahria University.
Earlier turns of the conversation, when given, only resolve words like "and in Lahore?"."""


@dataclass
class Understood:
    english_question: str
    campus: Optional[str] = None
    intents: list[str] = field(default_factory=list)
    in_scope: bool = True
    model: Optional[str] = None              # None: no AI was used
    note: Optional[str] = None               # why the AI was not used, when it was not


def _json_from(text: str) -> dict:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    return json.loads(text)


def _ask_gemini(question: str, history: list[str], model: str, key: str) -> dict:
    prompt = INSTRUCTIONS.format(campuses=", ".join(settings.CAMPUS_CODES))
    body = {"systemInstruction": {"parts": [{"text": prompt}]},
            "contents": [{"role": "user", "parts": [{"text": "\n".join([*history[-3:], question])}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}
    r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                   headers={"x-goog-api-key": key}, json=body, timeout=settings.UNDERSTAND_TIMEOUT_SECONDS)
    r.raise_for_status()
    return _json_from(r.json()["candidates"][0]["content"]["parts"][0]["text"])


def _ask_groq(question: str, history: list[str], model: str, key: str) -> dict:
    prompt = INSTRUCTIONS.format(campuses=", ".join(settings.CAMPUS_CODES))
    body = {"model": model, "temperature": 0, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": prompt},
                         {"role": "user", "content": "\n".join([*history[-3:], question])}]}
    r = httpx.post("https://api.groq.com/openai/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
                   json=body, timeout=settings.UNDERSTAND_TIMEOUT_SECONDS)
    r.raise_for_status()
    return _json_from(r.json()["choices"][0]["message"]["content"])


def understand(question: str, history: Optional[list[str]] = None) -> Understood:
    """The question understood, or the question as typed when no AI call worked."""
    history = history or []
    chain = [("GEMINI_API_KEY", m, _ask_gemini) for m in settings.UNDERSTAND_GEMINI_MODELS] + \
            [("GROQ_API_KEY", m, _ask_groq) for m in settings.UNDERSTAND_GROQ_MODELS]
    problems: list[str] = []
    for env_name, model, call in chain:
        key = os.environ.get(env_name, "").strip()
        if not key:
            problems.append(f"{env_name} not set")
            continue
        try:
            data = call(question, history, model, key)
            campus = data.get("campus")
            return Understood(
                english_question=(data.get("english_question") or question).strip(),
                campus=campus if campus in settings.CAMPUS_CODES else None,
                intents=[str(i) for i in data.get("intents") or []],
                in_scope=bool(data.get("in_scope", True)), model=model)
        except Exception as e:  # noqa: BLE001 - any failure moves on to the next model
            problems.append(f"{model}: {type(e).__name__}")
    return Understood(english_question=question, note="; ".join(dict.fromkeys(problems)) or "no AI model configured")
