"""The chat API: the HTTP door between the React frontend (frontend/) and the RAG pipeline.

    GET  /api/health     is the database reachable, how many chunks are embedded, are the models loaded, which AI keys are set
    GET  /api/campuses   the campus codes and names for the campus picker
    POST /api/chat       {question, campus?, history?} -> the checked reply with its numbered sources

Every question goes through ingestion/rag_pipeline.py::answer_question, the same call the `ask` command and the
evaluation use, so the API adds no retrieval or generation rules of its own. It holds one PostgreSQL connection
and loads bge-m3 (and the reranker) once at start-up; psycopg connections and the CPU models are not made for
parallel use, so questions are answered one at a time (a lock). When frontend/dist exists (after `npm run build`)
the built frontend is served from / as well, so one process is enough in production.

Run from backend/:  .venv\\Scripts\\python -m chat_api        (http://127.0.0.1:8000, settings CHAT_API_*)
"""
from __future__ import annotations

import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Callable, Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from ingestion import settings

FRONTEND_BUILD = Path(__file__).resolve().parents[2] / "frontend" / "dist"


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=8000)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=settings.CHAT_API_MAX_QUESTION_CHARS)
    campus: Optional[str] = None
    history: list[ChatMessage] = Field(default_factory=list, max_length=50)

    @field_validator("question")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("the question is empty")
        return value

    @field_validator("campus")
    @classmethod
    def _known_campus(cls, value: Optional[str]) -> Optional[str]:
        if not value:
            return None
        value = value.upper()
        if value not in settings.CAMPUS_CODES:
            raise ValueError(f"unknown campus {value!r}; one of {', '.join(settings.CAMPUS_CODES)}")
        return value


def history_lines(history: list[ChatMessage]) -> list[str]:
    """The frontend's messages in the pipeline's form ("Student: ...", "Assistant: ..."), newest kept."""
    kept = history[-settings.CHAT_API_HISTORY_MESSAGES:] if settings.CHAT_API_HISTORY_MESSAGES else []
    return [f"{'Student' if m.role == 'user' else 'Assistant'}: {m.text}" for m in kept]


def reply_dict(result) -> dict:
    """What the frontend needs from a RagResult: the reply, its sources (cited ones marked) and a few details."""
    u, answer = result.understood, result.answer
    texts = {h.chunk_id: h.text for h in result.hits}
    reply = None
    if answer is not None:
        cited = {s.number for s in answer.cited}
        preview = settings.CHAT_API_SOURCE_PREVIEW_CHARS
        reply = {"text": answer.text, "found_answer": answer.found_answer, "fallback": answer.fallback,
                 "model": answer.model,
                 "sources": [{"number": s.number, "title": s.title, "url": s.url, "campus": s.campus,
                              "cited": s.number in cited,
                              "preview": _cut(texts.get(s.chunk_id, s.text), preview)} for s in answer.sources]}
    return {"question": result.question, "reply": reply, "campus": result.campus,
            "understood": {"english_question": u.english_question, "campus": u.campus, "in_scope": u.in_scope,
                           "model": u.model},
            "notes": result.notes, "seconds": result.seconds}


def _cut(text: str, limit: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


def _connect_database():
    os.environ.setdefault("PGCONNECT_TIMEOUT", "10")
    from database.storage.postgres_database import PostgresDatabase
    return PostgresDatabase()


def _warm_up_models(db) -> None:
    """Load bge-m3 (and the reranker) now, so the first student does not wait for it."""
    from ingestion.retrieve.search_chunks import search
    search(db, "warm up: Bahria University admission", None, settings.RETRIEVE_ANSWER_CHUNKS,
           settings.CHAT_API_RERANK)


def create_app(connect: Callable = _connect_database, warm_up: Optional[Callable] = _warm_up_models,
               answer: Optional[Callable] = None, serve_frontend: bool = True) -> FastAPI:
    """The app. Tests pass a fake `connect`, `warm_up=None` and a fake `answer` (no database, no models)."""
    state = {"db": None, "db_error": None, "models": "not loaded", "models_error": None}
    lock = threading.Lock()

    def database():
        if state["db"] is None:
            try:
                state["db"], state["db_error"] = connect(), None
            except Exception as e:  # noqa: BLE001  (psycopg.OperationalError and settings errors alike)
                state["db_error"] = f"{type(e).__name__}: {e}".strip()
        return state["db"]

    def warm() -> None:
        with lock:
            db = database()
            if db is None or warm_up is None:
                state["models"] = "not loaded" if warm_up else "on first question"
                return
            state["models"] = "loading"
            try:
                warm_up(db)
                state["models"] = "ready"
            except Exception as e:  # noqa: BLE001
                state["models"], state["models_error"] = "failed", f"{type(e).__name__}: {e}"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        from database.storage.connection_settings import load_env_file
        load_env_file()
        os.environ.setdefault("TQDM_DISABLE", "1")
        threading.Thread(target=warm, name="warm-up", daemon=True).start()
        yield
        if state["db"] is not None:
            try:
                state["db"].close()
            except Exception:  # noqa: BLE001
                pass

    app = FastAPI(title="BU InfoBot API", version="1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.CHAT_API_ALLOWED_ORIGINS),
                       allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

    @app.get("/api/health")
    def health() -> dict:
        db = database()
        counts = None
        if db is not None and lock.acquire(timeout=2):
            try:
                counts = db.embedding_counts(settings.EMBED_MODEL)
            except Exception as e:  # noqa: BLE001  a dropped connection: reconnect on the next call
                state["db"], state["db_error"] = None, f"{type(e).__name__}: {e}"
            finally:
                lock.release()
        return {"database": "ok" if state["db"] is not None else "unreachable",
                "database_error": state["db_error"],
                "chunks": counts["chunks"] if counts else None,
                "embedded_chunks": counts["done"] if counts else None,
                "models": state["models"], "models_error": state["models_error"],
                "ai_keys": {"gemini": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
                            "groq": bool(os.environ.get("GROQ_API_KEY", "").strip())},
                "rerank": settings.CHAT_API_RERANK}

    @app.get("/api/campuses")
    def campuses() -> list[dict]:
        return [{"code": code, "name": settings.CAMPUS_NAMES.get(code, code)} for code in settings.CAMPUS_CODES]

    @app.post("/api/chat")
    def chat(request: ChatRequest) -> dict:
        run = answer
        if run is None:
            from ingestion.rag_pipeline import answer_question as run
        with lock:
            db = database()
            if db is None:
                raise HTTPException(503, "The chatbot's database is not reachable. Start Docker "
                                         "(`docker compose up -d` in the repo root) and try again.")
            try:
                result = run(db, request.question, campus=request.campus, history=history_lines(request.history),
                             rerank=settings.CHAT_API_RERANK)
            except Exception as e:
                import psycopg
                if isinstance(e, psycopg.OperationalError):        # connection lost: reconnect on the next question
                    state["db"], state["db_error"] = None, f"{type(e).__name__}: {e}"
                    raise HTTPException(503, "The connection to the database was lost. Please ask again.") from e
                raise
        return reply_dict(result)

    if serve_frontend and FRONTEND_BUILD.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND_BUILD, html=True), name="frontend")
    return app


app = create_app()
