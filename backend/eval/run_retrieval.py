"""Run every golden-dataset question through retrieval and save what comes back. No metrics are computed.

Run from backend/:

    .venv\\Scripts\\python eval\\run_retrieval.py                  AI rewrite on (needs GEMINI_API_KEY / GROQ_API_KEY)
    .venv\\Scripts\\python eval\\run_retrieval.py --no-ai          search each question exactly as written
    .venv\\Scripts\\python eval\\run_retrieval.py --rerank --top 10
    .venv\\Scripts\\python eval\\run_retrieval.py --only-approved  skip questions whose status is not "approved"

Reads golden_dataset/retrieval-golden-dataset.json and the chunk table (never writes to it).
Writes eval/results/retrieval-results-<date>_<time>.json: one entry per question with the question,
how it was understood, the expected chunk IDs, and the ranked chunks retrieval returned.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

GOLDEN = BACKEND / "golden_dataset" / "retrieval-golden-dataset.json"
RESULTS = BACKEND / "eval" / "results"


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", line_buffering=True)
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(prog="eval/run_retrieval.py")
    ap.add_argument("--top", type=int, default=None, help="chunks kept per question (default: settings.RETRIEVE_ANSWER_CHUNKS)")
    ap.add_argument("--no-ai", action="store_true", help="do not call Gemini/Groq; search each question as written")
    ap.add_argument("--rerank", action="store_true", help="re-score the merged candidates with the reranker")
    ap.add_argument("--only-approved", action="store_true", help='only questions whose status is "approved"')
    args = ap.parse_args()
    os.environ.setdefault("TQDM_DISABLE", "1")

    from database.storage.connection_settings import load_env_file
    load_env_file()
    from database.storage.postgres_database import PostgresDatabase
    from ingestion import settings
    from ingestion.retrieve.search_chunks import search
    from ingestion.retrieve.understand_question import Understood, understand

    top = args.top or settings.RETRIEVE_ANSWER_CHUNKS
    questions = json.loads(GOLDEN.read_text(encoding="utf-8"))
    if args.only_approved:
        questions = [q for q in questions if q.get("status") == "approved"]

    db = PostgresDatabase()
    counts = db.embedding_counts(settings.EMBED_MODEL)
    if not counts["chunks"]:
        print("The chunk table is empty: run `python -m ingestion chunk` first.")
        return 1
    print(f"{counts['done']:,} of {counts['chunks']:,} chunks are embedded; {len(questions)} questions")

    results = []
    for n, q in enumerate(questions, 1):
        started = time.perf_counter()
        u = Understood(english_question=q["question"], note="--no-ai") if args.no_ai else understand(q["question"])
        hits, notes = search(db, u.english_question, u.campus, top, args.rerank)
        results.append({
            "id": q["id"],
            "question": q["question"],
            "understood": {"english_question": u.english_question, "campus": u.campus, "intents": u.intents,
                           "in_scope": u.in_scope, "model": u.model, "note": u.note},
            "expected_answer": q.get("expected_answer"),
            "correct_chunk_id": q.get("correct_chunk_id"),
            "also_acceptable_ids": q.get("also_acceptable_ids", []),
            "question_type": q.get("question_type"),
            "status": q.get("status"),
            "notes": notes,
            "seconds": round(time.perf_counter() - started, 2),
            "retrieved": [{"rank": i, "chunk_id": h.chunk_id, "page_key": h.page_key, "title": h.title,
                           "url": h.url, "page_type": h.page_type, "campus": h.campus,
                           "score": round(h.score, 6), "rerank_score": h.rerank_score,
                           "ranks": h.ranks, "text": h.text} for i, h in enumerate(hits, 1)],
        })
        print(f"[{n}/{len(questions)}] {q['id']}: {len(hits)} chunks ({results[-1]['seconds']}s)")

    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"retrieval-results-{datetime.now():%Y-%m-%d_%H%M}.json"
    out.write_text(json.dumps({
        "run": {"at": datetime.now().isoformat(timespec="seconds"), "questions": len(results), "top": top,
                "ai_rewrite": not args.no_ai, "rerank": args.rerank, "only_approved": args.only_approved,
                "embedded_chunks": counts["done"], "total_chunks": counts["chunks"]},
        "results": results,
    }, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"\nwritten {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
