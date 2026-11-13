"""Ask a question and see the chunks retrieval finds for it (guide §8.5), or the answer written from them.

    python -m ingestion ask "what is the fee of BS CS at Karachi?"     one question
    python -m ingestion ask                                             questions typed one after another (empty line to stop)
    python -m ingestion ask "..." --campus KHI      prefer a campus (otherwise the AI step guesses it from the question)
    python -m ingestion ask "..." --no-ai           search the question exactly as typed; no call to Gemini or Groq
    python -m ingestion ask "..." --rerank          re-read the best 50 with bge-reranker-v2-m3 (slower, downloads the model once)
    python -m ingestion ask "..." --top 5 --full    5 chunks, whole text instead of the first lines
    python -m ingestion ask "..." --json            machine-readable result
    python -m ingestion ask "..." --generate          write the reply from the chunks (guide Step 10; Gemini, backup Groq)

The AI step (Gemini, backup Groq) needs GEMINI_API_KEY / GROQ_API_KEY in .env; without them the question
is searched as typed. Needs `chunk` and `embed` to have been run; without embeddings only the keyword search works.
--generate needs at least one of the keys; without one the reply lists the best pages instead.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Optional


def _show(hits, full: bool) -> None:
    for i, h in enumerate(hits, 1):
        ranks = ", ".join(f"{k} #{v}" for k, v in h.ranks.items())
        rerank = f"  rerank {h.rerank_score:.2f}" if h.rerank_score is not None else ""
        print(f"\n[{i}] {h.chunk_id}  {h.title or '(untitled)'}  [{h.page_type or '?'}]  campus: {h.campus or 'not stated'}")
        print(f"    {h.url or h.page_key}\n    score {h.score:.4f}  ({ranks}){rerank}")
        lines = h.text.strip().splitlines()
        body = lines if full else lines[:8]
        print("    " + "\n    ".join(body) + ("" if full or len(lines) <= 8 else "\n    …"))


def _show_generated_answer(answer) -> None:
    how = (f"safe reply ({answer.model} failed the checks twice)" if answer.fallback and answer.model
           else "safe reply (no AI answer)" if answer.fallback
           else f"written by {answer.model}" + (" after one rewrite" if answer.attempts == 2 else ""))
    print(f"\n--- answer: {how}{'' if answer.found_answer or answer.fallback else ', the sources do not answer it'} ---")
    print(answer.text)
    if answer.cited:
        print("\nsources:")
        for s in answer.cited:
            print(f"  [S{s.number}] {s.chunk_id}  {s.title or '(untitled)'}  {s.url or ''}")
    for p in answer.problems:
        print(f"check failed: {p}")
    for note in answer.notes:
        print(f"note: {note}")


def _generated_answer_dict(answer) -> dict:
    return {"text": answer.text, "found_answer": answer.found_answer, "model": answer.model,
            "attempts": answer.attempts, "fallback": answer.fallback, "problems": answer.problems,
            "notes": answer.notes, "cited": [f"S{s.number}" for s in answer.cited],
            "sources": [{"source": f"S{s.number}", "chunk_id": s.chunk_id, "title": s.title, "url": s.url,
                         "cut": s.cut} for s in answer.sources]}


def _answer_one(db, question: str, args) -> None:
    from ingestion.rag_pipeline import answer_question

    result = answer_question(db, question, campus=args.campus, rerank=args.rerank, top=args.top,
                             use_ai=not args.no_ai, generate=args.generate)
    u, hits, answer = result.understood, result.hits, result.answer
    if u.model:
        print(f"understood by {u.model}: \"{u.english_question}\"  campus: {result.campus or '-'}  intents: {', '.join(u.intents) or '-'}")
    else:
        print(f"searching as typed (AI step not used: {'--no-ai' if args.no_ai else u.note})")
    if not u.in_scope:
        print("The AI step says this is not about Bahria University; searching anyway.")
    for note in result.notes:
        print(f"note: {note}")
    if args.json:
        chunks = [{"chunk_id": h.chunk_id, "page_key": h.page_key, "title": h.title, "url": h.url,
                   "campus": h.campus, "score": h.score, "rerank_score": h.rerank_score,
                   "ranks": h.ranks, "text": h.text} for h in hits]
        result = {"chunks": chunks, "answer": _generated_answer_dict(answer)} if answer else chunks
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif answer:
        if args.full:
            _show(hits, True)
        _show_generated_answer(answer)
    elif hits:
        _show(hits, args.full)
    else:
        print("Nothing found.")


def main(argv: Optional[list[str]] = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", line_buffering=True)
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(prog="python -m ingestion ask")
    ap.add_argument("question", nargs="?", help="the question; leave out to type questions one after another")
    ap.add_argument("--campus", help="campus code to prefer: KHI, LHR, ISB, E8, H11, IPP, HSI, HSK")
    ap.add_argument("--top", type=int, default=None, help="how many chunks to show (default 8)")
    ap.add_argument("--no-ai", action="store_true", help="do not call Gemini/Groq; search the question as typed")
    ap.add_argument("--rerank", action="store_true", help="re-score the merged candidates with the reranker")
    ap.add_argument("--full", action="store_true", help="show each chunk's whole text (with --generate: show the chunks too)")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    ap.add_argument("--generate", action="store_true", help="write the reply from the chunks (Gemini, backup Groq)")
    args = ap.parse_args(argv)
    if args.generate and args.no_ai:
        ap.error("--generate needs the AI models; leave out --no-ai")
    os.environ.setdefault("TQDM_DISABLE", "1")
    from database.storage.connection_settings import load_env_file
    load_env_file()
    from database.storage.postgres_database import PostgresDatabase
    from ingestion import settings
    args.top = args.top or settings.RETRIEVE_ANSWER_CHUNKS

    db = PostgresDatabase()
    counts = db.embedding_counts(settings.EMBED_MODEL)
    if not counts["chunks"]:
        print("The chunk table is empty: run `python -m ingestion chunk` first.")
        return 1
    print(f"{counts['done']:,} of {counts['chunks']:,} chunks are embedded")
    if args.question:
        _answer_one(db, args.question, args)
        return 0
    print("Type a question (empty line to stop).")
    while True:
        try:
            question = input("\nquestion> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not question:
            break
        _answer_one(db, question, args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
