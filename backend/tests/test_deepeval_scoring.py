"""eval/evaluate_with_deepeval.py with a fake Groq (httpx.MockTransport), so no network is used."""
import json
import sys
from pathlib import Path

import httpx
import pytest

pytest.importorskip("deepeval")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))

import evaluate_with_deepeval as ev  # noqa: E402
from groq_judge import GroqJudge, json_from  # noqa: E402


def fake_groq(verdict: str, seen: list):
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        if len(seen) == 1:
            return httpx.Response(429, headers={"retry-after": "0"})
        answer = {"verdicts": [{"verdict": verdict, "reason": "fake"}], "reason": "fake reason"}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})
    return httpx.MockTransport(handle)


RESULT = {"id": "q_x", "question": "What is the fee?", "question_type": "factual", "status": "approved",
          "expected_answer": "The fee is Rs 100.",
          "retrieved": [{"rank": 1, "chunk_id": "a#c1", "text": "Fee: Rs 100"},
                        {"rank": 2, "chunk_id": "b#c1", "text": "Library hours"}]}


def test_all_yes_gives_full_scores_and_retries_429():
    seen = []
    judge = GroqJudge(key="test", transport=fake_groq("yes", seen))
    row = ev.score_question(RESULT, judge)
    assert row["contextual_recall"]["score"] == 1.0
    assert row["contextual_precision"]["score"] == 1.0
    assert seen[0]["model"] == judge.name and seen[0]["response_format"] == {"type": "json_object"}


def test_all_no_gives_zero():
    judge = GroqJudge(key="test", transport=fake_groq("no", []))
    row = ev.score_question(RESULT, judge)
    assert row["contextual_recall"]["score"] == 0.0
    assert row["contextual_precision"]["score"] == 0.0


def test_no_chunks_scores_zero_without_calls():
    seen = []
    row = ev.score_question({**RESULT, "retrieved": []}, GroqJudge(key="test", transport=fake_groq("yes", seen)))
    assert row["contextual_recall"]["score"] == 0.0 and not seen


def test_report_files(tmp_path):
    rows = [ev.score_question(RESULT, GroqJudge(key="test", transport=fake_groq("yes", [])))]
    path = tmp_path / "retrieval-results-x.json"
    out_json, out_md = ev.write_report(path, {"run": {}}, rows, "groq:test", 0.5)
    assert json.loads(out_json.read_text(encoding="utf-8"))["overall"]["contextual_recall"]["mean"] == 1.0
    assert "| all | 1 |" in out_md.read_text(encoding="utf-8")


def test_json_from_fenced_answer():
    assert json_from('```json\n{"a": 1}\n```') == {"a": 1}


def test_too_large_request_is_retried_with_shorter_chunks(monkeypatch):
    from ingestion import settings
    monkeypatch.setattr(settings, "EVAL_CONTEXT_STEPS_CHARS", (20,))
    sizes = []

    def handle(request: httpx.Request) -> httpx.Response:
        prompt = json.loads(request.content)["messages"][0]["content"]
        sizes.append(len(prompt))
        if "Library hours" in prompt:          # the full second chunk: pretend it is over the limit
            return httpx.Response(413, text="Request too large")
        answer = {"verdicts": [{"verdict": "yes", "reason": "fake"}], "reason": "fake"}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})

    row = ev.score_question(RESULT, GroqJudge(key="test", transport=httpx.MockTransport(handle)))
    assert row["contextual_recall"]["score"] == 1.0
    assert row["contextual_recall"]["context_cut_to"] == 20


def test_trimmed_shares_the_budget():
    assert [len(t) for t in ev.trimmed(["a" * 3, "b" * 100, "c" * 100], 63)] == [3, 30, 30]


def fake_gemini(verdict: str, seen: list, first: httpx.Response | None = None):
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if first is not None and len(seen) == 1:
            return first
        answer = {"verdicts": [{"verdict": verdict, "reason": "fake"}], "reason": "fake reason"}
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"text": "thinking...", "thought": True}, {"text": json.dumps(answer)}]}}]})
    return httpx.MockTransport(handle)


def test_gemini_judge_scores_and_retries_per_minute_429():
    from gemini_judge import GeminiJudge
    seen = []
    busy = httpx.Response(429, text='{"error": {"details": [{"retryDelay": "0s", "quotaId": "PerMinute"}]}}')
    judge = GeminiJudge(key="test", transport=fake_gemini("yes", seen, busy))
    row = ev.score_question(RESULT, judge)
    assert row["contextual_recall"]["score"] == 1.0 and row["contextual_precision"]["score"] == 1.0
    assert judge.name in str(seen[0].url) and seen[0].headers["x-goog-api-key"] == "test"


def test_gemini_daily_limit_is_reported_not_retried():
    from gemini_judge import GeminiJudge
    seen = []
    done = httpx.Response(429, text='{"error": {"details": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}}')
    row = ev.score_question(RESULT, GeminiJudge(key="test", transport=fake_gemini("yes", seen, done)))
    assert "DailyLimitReached" in row["contextual_recall"]["error"] and len(seen) >= 1


def test_each_judge_has_its_own_files(tmp_path):
    path = tmp_path / "retrieval-results-x.json"
    assert ev.output_stem(path, "groq") == "retrieval-results-x.deepeval"
    assert ev.output_stem(path, "gemini") == "retrieval-results-x.deepeval-gemini"


def fake_claude_command(tmp_path, verdict: str, is_error: bool = False):
    """A stand-in for `claude -p`: a tiny Python script printing Claude Code's JSON output."""
    answer = json.dumps({"verdicts": [{"verdict": verdict, "reason": "fake"}], "reason": "fake reason"})
    script = tmp_path / "fake_claude.py"
    script.write_text("import json, sys\nsys.stdin.read()\n"
                      f"print(json.dumps({{'is_error': {is_error}, 'result': {answer!r}}}))\n", encoding="utf-8")
    return [sys.executable, str(script)]


def test_claude_code_judge_scores(tmp_path):
    from claude_judge import ClaudeCodeJudge
    judge = ClaudeCodeJudge(command=fake_claude_command(tmp_path, "yes"))
    row = ev.score_question(RESULT, judge)
    assert row["contextual_recall"]["score"] == 1.0 and row["contextual_precision"]["score"] == 1.0
    assert judge.calls >= 2 and judge.get_model_name() == "claude:" + judge.name


def test_claude_code_usage_limit_is_reported(tmp_path, monkeypatch):
    from claude_judge import ClaudeCodeJudge
    script = tmp_path / "limit.py"
    script.write_text("import json\nprint(json.dumps({'is_error': True, 'result': 'Claude usage limit reached'}))\n", encoding="utf-8")
    row = ev.score_question(RESULT, ClaudeCodeJudge(command=[sys.executable, str(script)]))
    assert "UsageLimitReached" in row["contextual_recall"]["error"]


def test_report_compares_with_other_judge(tmp_path):
    path = tmp_path / "retrieval-results-x.json"
    rows = [ev.score_question(RESULT, GroqJudge(key="test", transport=fake_groq("yes", [])))]
    other = {**rows[0], "contextual_recall": {"score": 0.0}, "contextual_precision": {"score": 0.0}}
    path.with_name(ev.output_stem(path, "groq") + "-progress.jsonl").write_text(json.dumps(other) + "\n", encoding="utf-8")
    _, out_md = ev.write_report(path, {"run": {}}, rows, "claude:sonnet", 0.5, "claude")
    text = out_md.read_text(encoding="utf-8")
    assert "### claude vs groq (1 questions)" in text and "**q_x**" in text


def test_claude_code_broken_json_is_asked_again(tmp_path):
    from claude_judge import ClaudeCodeJudge
    good = json.dumps({"verdicts": [{"verdict": "yes", "reason": "fake"}], "reason": "fake"})
    counter = tmp_path / "n.txt"
    script = tmp_path / "flaky.py"
    script.write_text(
        "import json, sys, pathlib\nsys.stdin.read()\n"
        f"c = pathlib.Path({str(counter)!r}); n = int(c.read_text()) if c.exists() else 0; c.write_text(str(n + 1))\n"
        f"print(json.dumps({{'is_error': False, 'result': '{{\"verdicts\": [{{\"verdict\": \"yes\" \"reason\"}}]}}' if n == 0 else {good!r}}}))\n",
        encoding="utf-8")
    row = ev.score_question(RESULT, ClaudeCodeJudge(command=[sys.executable, str(script)]))
    assert row["contextual_recall"]["score"] == 1.0
