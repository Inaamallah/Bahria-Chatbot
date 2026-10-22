"""Claude Code (headless `claude -p`) as the DeepEval judge; the same job as groq_judge.py.

Each DeepEval prompt goes to one `claude -p` run on this computer, using the Claude login of the
person running it (no API key). The run has every tool turned off (`--tools ""`), a short judge-only
system prompt, no saved session, and starts in an empty temporary folder, so it can only read the
prompt and answer it. Calls are independent processes, so several questions can be judged at once.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from typing import Optional

from deepeval.models import DeepEvalBaseLLM
from pydantic import BaseModel, ValidationError

from groq_judge import json_from
from ingestion import settings

SYSTEM_PROMPT = ("You are a strict evaluation judge. Follow the instructions in the message exactly and "
                 "reply with the JSON object they ask for and nothing else: no markdown fences, no comments.")


class UsageLimitReached(RuntimeError):
    """Claude Code says the plan's usage limit is reached; retrying now will not help."""


class ClaudeCodeJudge(DeepEvalBaseLLM):
    def __init__(self, model: Optional[str] = None, command: Optional[list[str]] = None):
        found = shutil.which("claude")
        self.command = command or ([found] if found else None)
        if not self.command:
            raise RuntimeError("the `claude` command was not found (install Claude Code and log in)")
        self.calls = 0
        self.workdir = tempfile.mkdtemp(prefix="claude-judge-")
        super().__init__(model or settings.EVAL_CLAUDE_MODEL)

    def load_model(self):
        return None

    def get_model_name(self) -> str:
        return f"claude:{self.name}"

    def _ask(self, prompt: str) -> str:
        args = [*self.command, "-p", "--model", self.name, "--output-format", "json", "--tools", "",
                "--no-session-persistence", "--system-prompt", SYSTEM_PROMPT]
        last = ""
        for attempt in range(1, settings.EVAL_CLAUDE_RETRIES + 1):
            try:
                done = subprocess.run(args, input=prompt, capture_output=True, text=True, encoding="utf-8",
                                      cwd=self.workdir, timeout=settings.EVAL_CLAUDE_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                last = "timed out"
                continue
            try:
                out = json.loads(done.stdout)
            except json.JSONDecodeError:
                out = {"is_error": True, "result": (done.stdout or done.stderr)[:500]}
            text = str(out.get("result", ""))
            if not out.get("is_error") and done.returncode == 0:
                self.calls += 1
                return text
            last = text or done.stderr[:500]
            if "usage limit" in last.lower() or "limit reached" in last.lower():
                raise UsageLimitReached(last[:300])
            time.sleep(min(2 ** attempt, 60))
        raise RuntimeError(f"claude -p failed {settings.EVAL_CLAUDE_RETRIES} times: {last[:300]}")

    def generate(self, prompt: str, schema: Optional[type[BaseModel]] = None, **kwargs):
        """The answer, checked against `schema`; a broken JSON answer (an unescaped quote in a reason,
        a missing field) is asked again, up to settings.EVAL_CLAUDE_RETRIES times."""
        for attempt in range(1, settings.EVAL_CLAUDE_RETRIES + 1):
            text = self._ask(prompt)
            if not schema:
                return text
            try:
                return schema.model_validate(json_from(text))
            except (ValueError, ValidationError):
                if attempt == settings.EVAL_CLAUDE_RETRIES:
                    raise

    async def a_generate(self, prompt: str, schema: Optional[type[BaseModel]] = None, **kwargs):
        return self.generate(prompt, schema=schema)

    def supports_json_mode(self) -> bool:
        return True

    def supports_structured_outputs(self) -> bool:
        return True
