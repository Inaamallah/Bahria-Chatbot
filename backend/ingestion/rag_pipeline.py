"""The RAG pipeline: retrieval and the generator together, from a question to a checked reply.

    understand the question (guide §8.4)  ->  find the chunks (§8.5)  ->  write and check the reply (Step 10, §8.6)

Run it from backend/ (needs Docker up, `chunk` + `embed` done, GEMINI_API_KEY / GROQ_API_KEY in ../.env):

    .venv\\Scripts\\python ingestion\\rag_pipeline.py "what is the fee of BS CS at Karachi?"
    .venv\\Scripts\\python ingestion\\rag_pipeline.py                  a chat: questions one after another, follow-ups
                                                                      such as "and its duration?" understood (empty line to stop)
    options: --campus KHI   --rerank   --top 8   --show-chunks   --json

In code, call answer_question(db, question, ...); it prints nothing, so an evaluation or, later, the chat API
can use it too. It only joins the existing steps; their rules and settings stay in their own modules.
"""
from __future__ import annotations

import sys
from pathlib import Path

if __name__ == "__main__" and not __package__:          # run as a file: make `ingestion` importable
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import argparse
import json
import os
import time
from dataclasses import dataclass, field
from typing import Optional

from ingestion import settings
from ingestion.generator.generate_answer import GeneratedAnswer, generate_answer
from ingestion.retrieve.search_chunks import Hit, search
from ingestion.retrieve.understand_question import Understood, understand


@dataclass
class RagResult:
    question: str                         # as the student typed it
    understood: Understood                # the English rewrite, campus and intents (or the question as typed)
    campus: Optional[str]                 # the campus searched for: the one given, else the one understood
    hits: list[Hit]                       # the chunks retrieval found, best first
    answer: Optional[GeneratedAnswer]     # None when generate=False
    notes: list[str] = field(default_factory=list)       # retrieval notes, e.g. no embeddings yet
    seconds: dict[str, float] = field(default_factory=dict)   # time per step: understand, search, generate


def answer_question(db, question: str, campus: Optional[str] = None, history: Optional[list[str]] = None,
                    rerank: bool = False, top: Optional[int] = None, use_ai: bool = True,
                    generate: bool = True, client=None, rewrite: Optional[bool] = None) -> RagResult:
    """Run the whole chain for one question.

    campus    a campus code the caller already knows (wins over the one the AI step guesses)
    history   the last turns of the conversation, so a follow-up such as "and its fee?" can be understood
    use_ai    False: search the question as typed, no call to Gemini or Groq (then nothing is generated)
    generate  False: stop after retrieval (the `ask` command without --generate)
    rewrite   the question-understanding AI step (English rewrite, campus, intents); None: same as use_ai.
              False with use_ai=True searches the question as typed but still generates the reply.
    When retrieval finds no chunks the generator gives the safe reply without calling a model.
    """
    history = history or []
    seconds: dict[str, float] = {}
    rewrite = use_ai if rewrite is None else (rewrite and use_ai)

    started = time.perf_counter()
    understood = (understand(question, history) if rewrite
                  else Understood(english_question=question, note="AI not used" if not use_ai else "rewrite turned off"))
    seconds["understand"] = round(time.perf_counter() - started, 2)
    campus = campus or understood.campus

    started = time.perf_counter()
    hits, notes = search(db, understood.english_question, campus, top or settings.RETRIEVE_ANSWER_CHUNKS, rerank)
    seconds["search"] = round(time.perf_counter() - started, 2)

    answer = None
    if generate and use_ai:
        started = time.perf_counter()
        answer = generate_answer(question, hits, understood, history, client=client)
        seconds["generate"] = round(time.perf_counter() - started, 2)
    return RagResult(question, understood, campus, hits, answer, notes, seconds)


def result_dict(result: RagResult) -> dict:
    """The result as plain JSON-ready data."""
    from ingestion.commands.ask_question import _generated_answer_dict
    u = result.understood
    return {"question": result.question,
            "understood": {"english_question": u.english_question, "campus": u.campus, "intents": u.intents,
                           "in_scope": u.in_scope, "model": u.model, "note": u.note},
            "campus": result.campus, "seconds": result.seconds, "notes": result.notes,
            "chunks": [{"chunk_id": h.chunk_id, "title": h.title, "url": h.url, "campus": h.campus,
                        "score": h.score, "rerank_score": h.rerank_score, "text": h.text} for h in result.hits],
            "answer": _generated_answer_dict(result.answer) if result.answer else None}


def _print_result(result: RagResult, show_chunks: bool) -> None:
    from ingestion.commands.ask_question import _show, _show_generated_answer
    u = result.understood
    if u.model:
        print(f"understood by {u.model}: \"{u.english_question}\"  campus: {result.campus or '-'}")
    else:
        print(f"searching as typed (AI step not used: {u.note})")
    if not u.in_scope:
        print("The AI step says this is not about Bahria University; searching anyway.")
    for note in result.notes:
        print(f"note: {note}")
    if show_chunks:
        _show(result.hits, False)
    _show_generated_answer(result.answer)
    print("time: " + ", ".join(f"{step} {s}s" for step, s in result.seconds.items()))


def main(argv: Optional[list[str]] = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", line_buffering=True)
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(prog="ingestion/rag_pipeline.py",
                                 description="Answer a question: retrieval + generator (the RAG pipeline).")
    ap.add_argument("question", nargs="?", help="the question; leave out to chat (questions one after another)")
    ap.add_argument("--campus", help="campus code to prefer: KHI, LHR, ISB, E8, H11, IPP, HSI, HSK")
    ap.add_argument("--rerank", action="store_true", help="re-score the found chunks with the reranker (slower)")
    ap.add_argument("--top", type=int, default=None, help="how many chunks go to the generator (default 8)")
    ap.add_argument("--show-chunks", action="store_true", help="also print the chunks retrieval found")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    args = ap.parse_args(argv)

    os.environ.setdefault("TQDM_DISABLE", "1")
    os.environ.setdefault("PGCONNECT_TIMEOUT", "10")       # a stopped database fails in 10 s, not psycopg's ~2 minutes
    from database.storage.connection_settings import load_env_file
    load_env_file()
    from database.storage.postgres_database import PostgresDatabase
    import psycopg
    try:
        db = PostgresDatabase()
    except psycopg.OperationalError as e:
        print(f"Cannot reach PostgreSQL ({type(e).__name__}). Start Docker Desktop, then run "
              "`docker compose up -d` in the repo root and try again.")
        return 1
    if not db.embedding_counts(settings.EMBED_MODEL)["chunks"]:
        print("The chunk table is empty: run `python -m ingestion chunk` and `embed` first.")
        return 1

    def one(question: str, history: list[str]) -> RagResult:
        result = answer_question(db, question, campus=args.campus, history=history, rerank=args.rerank, top=args.top)
        if args.json:
            print(json.dumps(result_dict(result), ensure_ascii=False, indent=2, default=str))
        else:
            _print_result(result, args.show_chunks)
        return result

    if args.question:
        one(args.question, [])
        return 0
    print("Type a question (empty line to stop). Follow-up questions use the conversation so far.")
    history: list[str] = []
    while True:
        try:
            question = input("\nquestion> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not question:
            break
        result = one(question, history)
        history += [f"Student: {question}", f"Assistant: {result.answer.text if result.answer else ''}"]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
