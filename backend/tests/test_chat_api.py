"""The chat API (chat_api/server.py) with a fake database and a fake pipeline: no PostgreSQL, no models, no network."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from chat_api.server import create_app
from ingestion import settings
from ingestion.retrieve.understand_question import Understood


class FakeDatabase:
    def embedding_counts(self, model):
        return {"chunks": 10, "done": 9}

    def close(self):
        pass


def _result(question, campus):
    source = lambda n, chunk: SimpleNamespace(number=n, chunk_id=chunk, title=f"Page {n}", url=f"https://bahria.edu.pk/{n}",
                                              campus=campus, text="sent text")
    s1, s2 = source(1, "c1"), source(2, "c2")
    answer = SimpleNamespace(text="The fee is Rs. 100 [S1].", found_answer=True, fallback=False, model="fake",
                             sources=[s1, s2], cited=[s1])
    hits = [SimpleNamespace(chunk_id="c1", text="Fee   table " + "word " * 200), SimpleNamespace(chunk_id="c2", text="other")]
    return SimpleNamespace(question=question, understood=Understood(english_question="fee?", campus=campus, model="fake"),
                           campus=campus, hits=hits, answer=answer, notes=[], seconds={"search": 0.1})


@pytest.fixture
def calls():
    return {}


@pytest.fixture
def client(calls):
    def answer(db, question, campus=None, history=None, rerank=False):
        calls.update(db=db, question=question, campus=campus, history=history, rerank=rerank)
        return _result(question, campus)

    with TestClient(create_app(connect=FakeDatabase, warm_up=None, answer=answer, serve_frontend=False)) as c:
        yield c


def test_a_question_goes_through_the_pipeline_and_comes_back_with_its_sources(client, calls):
    r = client.post("/api/chat", json={"question": "  BS CS fee?  ", "campus": "khi",
                                       "history": [{"role": "user", "text": "hi"}, {"role": "assistant", "text": "hello"}]})
    assert r.status_code == 200
    body = r.json()
    assert calls["question"] == "BS CS fee?" and calls["campus"] == "KHI" and calls["rerank"] == settings.CHAT_API_RERANK
    assert calls["history"] == ["Student: hi", "Assistant: hello"]
    assert body["reply"]["text"] == "The fee is Rs. 100 [S1]."
    assert [s["cited"] for s in body["reply"]["sources"]] == [True, False]
    preview = body["reply"]["sources"][0]["preview"]
    assert preview.startswith("Fee table word") and len(preview) <= settings.CHAT_API_SOURCE_PREVIEW_CHARS + 2


def test_only_the_newest_messages_are_passed_on(client, calls):
    history = [{"role": "user", "text": f"q{i}"} for i in range(20)]
    client.post("/api/chat", json={"question": "and its duration?", "history": history})
    assert calls["history"] == [f"Student: q{i}" for i in range(20 - settings.CHAT_API_HISTORY_MESSAGES, 20)]


@pytest.mark.parametrize("body", [{"question": "   "}, {"question": "fee?", "campus": "XYZ"},
                                  {"question": "x" * (settings.CHAT_API_MAX_QUESTION_CHARS + 1)}])
def test_bad_requests_are_refused(client, body):
    assert client.post("/api/chat", json=body).status_code == 422


def test_health_and_campuses(client):
    health = client.get("/api/health").json()
    assert health["database"] == "ok" and health["chunks"] == 10 and health["embedded_chunks"] == 9
    assert [c["code"] for c in client.get("/api/campuses").json()] == list(settings.CAMPUS_CODES)


def test_an_unreachable_database_gives_503_not_a_crash():
    def no_database():
        raise OSError("connection refused")

    with TestClient(create_app(connect=no_database, warm_up=None, answer=lambda *a, **k: None,
                               serve_frontend=False)) as c:
        assert c.post("/api/chat", json={"question": "fee?"}).status_code == 503
        assert c.get("/api/health").json()["database"] == "unreachable"
