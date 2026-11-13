"""The RAG pipeline joins understand -> search -> generate; each step is faked here (no database, no network)."""
from __future__ import annotations

from types import SimpleNamespace

from ingestion import rag_pipeline
from ingestion.retrieve.understand_question import Understood


def _fake_steps(monkeypatch, calls: dict, guessed_campus="KHI"):
    def understand(question, history):
        calls["understand"] = (question, history)
        return Understood(english_question="fee of BS CS", campus=guessed_campus, model="fake")

    def search(db, question, campus, keep, rerank):
        calls["search"] = (question, campus, keep, rerank)
        return [SimpleNamespace(chunk_id="c1")], ["a note"]

    def generate_answer(question, hits, understood, history, client=None):
        calls["generate"] = (question, [h.chunk_id for h in hits], understood.english_question, history)
        return SimpleNamespace(text="The fee is 100 [S1].")

    monkeypatch.setattr(rag_pipeline, "understand", understand)
    monkeypatch.setattr(rag_pipeline, "search", search)
    monkeypatch.setattr(rag_pipeline, "generate_answer", generate_answer)


def test_the_steps_run_in_order_with_each_others_results(monkeypatch):
    calls: dict = {}
    _fake_steps(monkeypatch, calls)
    result = rag_pipeline.answer_question(None, "BS CS ki fee?", history=["earlier turn"], rerank=True, top=5)
    assert calls["understand"] == ("BS CS ki fee?", ["earlier turn"])
    assert calls["search"] == ("fee of BS CS", "KHI", 5, True)          # the English rewrite and guessed campus are searched
    assert calls["generate"] == ("BS CS ki fee?", ["c1"], "fee of BS CS", ["earlier turn"])   # reply uses the typed question
    assert result.answer.text == "The fee is 100 [S1]." and result.campus == "KHI" and result.notes == ["a note"]
    assert set(result.seconds) == {"understand", "search", "generate"}


def test_a_given_campus_wins_over_the_guessed_one(monkeypatch):
    calls: dict = {}
    _fake_steps(monkeypatch, calls)
    assert rag_pipeline.answer_question(None, "fee?", campus="LHR").campus == "LHR"
    assert calls["search"][1] == "LHR"


def test_without_ai_the_question_is_searched_as_typed_and_nothing_is_generated(monkeypatch):
    calls: dict = {}
    _fake_steps(monkeypatch, calls)
    result = rag_pipeline.answer_question(None, "fee of BS CS?", use_ai=False)
    assert "understand" not in calls and "generate" not in calls
    assert calls["search"][0] == "fee of BS CS?" and result.answer is None and result.campus is None


def test_rewrite_off_searches_as_typed_but_still_generates(monkeypatch):
    calls: dict = {}
    _fake_steps(monkeypatch, calls)
    result = rag_pipeline.answer_question(None, "BS CS ki fee?", rewrite=False)
    assert "understand" not in calls and calls["search"][0] == "BS CS ki fee?"
    assert calls["generate"][2] == "BS CS ki fee?" and result.answer.text == "The fee is 100 [S1]."


def test_generate_false_stops_after_retrieval(monkeypatch):
    calls: dict = {}
    _fake_steps(monkeypatch, calls)
    result = rag_pipeline.answer_question(None, "fee?", generate=False)
    assert "generate" not in calls and result.answer is None and len(result.hits) == 1
