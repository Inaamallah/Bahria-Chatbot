"""Run every generator golden question through the generator and save the answers. No metrics are computed.

The generator is fed each question's golden context (the chunks that answer it, chosen by hand) instead of
retrieval's chunks, so retrieval is taken out and only the writing is tested. Run from backend/:

    .venv\\Scripts\\python eval\\run_generator.py                              the full model chain (settings.GENERATOR_MODELS)
    .venv\\Scripts\\python eval\\run_generator.py --model qwen/qwen3.8-27b     only this model (to compare the models one by one)
    .venv\\Scripts\\python eval\\run_generator.py --only-approved --limit 3
    .venv\\Scripts\\python eval\\run_generator.py --resume <answers.json>      continue a stopped run
    .venv\\Scripts\\python eval\\run_generator.py --resume <answers.json> --redo-safe-replies
                                                                           answer again only the questions that got the safe reply

Reads golden_dataset/generator-golden-dataset.json; needs GEMINI_API_KEY / GROQ_API_KEY in ../.env. No database.
Writes eval/results/generator-answers-<date>_<time>[-<model>].json after every question, so a stopped run
(Ctrl+C, used-up free quota) keeps what it has; --resume answers the questions still missing.
A question no model could answer (every call failed, e.g. HTTP 429) is saved as not answered and tried
again by --resume. --redo-safe-replies (with --resume) also answers again the questions that got the safe reply
(use it after a change to the generator or its checks); their rows in the file are replaced, the others are kept.
Pauses after each question (settings.EVAL_GENERATOR_PAUSE_SECONDS) for the free-tier limits.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

GOLDEN = BACKEND / "golden_dataset" / "generator-golden-dataset.json"
RESULTS = BACKEND / "eval" / "results"


def golden_hits(question: dict) -> list[SimpleNamespace]:
    """The golden context as the generator's input, shaped like retrieval hits (no page details are stored)."""
    return [SimpleNamespace(chunk_id=f"{question['id']}#{n}", text=text, title=None, url=None, campus=None,
                            page_type=None, last_checked=None)
            for n, text in enumerate(question.get("golden_context") or [], 1)]


def failed_everywhere(row: dict) -> bool:
    """True when no model wrote anything (every call failed or no key): the question is tried again on --resume."""
    return row["model"] is None and row["context_chunks"] > 0


def answer_row(question: dict, answer, seconds: float) -> dict:
    return {
        "id": question["id"],
        "question": question["question"],
        "question_type": question.get("question_type"),
        "status": question.get("status"),
        "golden_context": question.get("golden_context") or [],
        "context_chunks": len(question.get("golden_context") or []),
        "answer": answer.text,
        "found_answer": answer.found_answer,
        "model": answer.model,
        "attempts": answer.attempts,
        "fallback": answer.fallback,
        "problems": answer.problems,
        "notes": answer.notes,
        "cited": [f"S{s.number}" for s in answer.cited],
        "sources_cut": [f"S{s.number}" for s in answer.sources if s.cut],
        "seconds": round(seconds, 2),
    }


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", line_buffering=True)
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(prog="eval/run_generator.py")
    ap.add_argument("--model", default=None, help="use only this model from settings.GENERATOR_MODELS (default: the whole chain)")
    ap.add_argument("--only-approved", action="store_true", help='only questions whose status is "approved"')
    ap.add_argument("--limit", type=int, default=None, help="answer only the first N questions")
    ap.add_argument("--resume", default=None, help="an answers file to continue; its questions already answered are kept")
    ap.add_argument("--redo-safe-replies", action="store_true",
                    help="with --resume: answer again the questions whose saved answer is the safe reply")
    ap.add_argument("--pause", type=float, default=None, help="seconds to wait after each question (default: by provider)")
    args = ap.parse_args()
    if args.redo_safe_replies and not args.resume:
        ap.error("--redo-safe-replies needs --resume <answers.json>")

    from database.storage.connection_settings import load_env_file
    load_env_file()
    from ingestion import settings
    from ingestion.generator.generate_answer import generate_answer

    chain = settings.GENERATOR_MODELS
    if args.model:
        chain = tuple(m for m in chain if m[1] == args.model)
        if not chain:
            print(f"{args.model} is not in settings.GENERATOR_MODELS: "
                  + ", ".join(m[1] for m in settings.GENERATOR_MODELS))
            return 2
    settings.GENERATOR_MODELS = chain      # this process only; generate_answer reads the chain from settings

    questions = json.loads(GOLDEN.read_text(encoding="utf-8"))
    if args.only_approved:
        questions = [q for q in questions if q.get("status") == "approved"]
    if args.limit:
        questions = questions[:args.limit]

    if args.resume:
        out = Path(args.resume)
        saved = json.loads(out.read_text(encoding="utf-8"))
        if saved["run"]["models"] != [m[1] for m in chain]:
            print(f"{out.name} was written with {saved['run']['models']}; resume it with the same --model.")
            return 2
        redo = [r["id"] for r in saved["answers"] if args.redo_safe_replies and r["fallback"]]
        rows = {r["id"]: r for r in saved["answers"] if not failed_everywhere(r) and r["id"] not in redo}
        run = saved["run"]
        if redo:
            print(f"answering again the safe replies: {', '.join(redo)}")
    else:
        slug = f"-{re.sub(r'[^a-z0-9]+', '-', args.model.lower())}" if args.model else ""
        out = RESULTS / f"generator-answers-{datetime.now():%Y-%m-%d_%H%M}{slug}.json"
        rows, run = {}, {"at": datetime.now().isoformat(timespec="seconds"), "models": [m[1] for m in chain],
                         "only_approved": args.only_approved, "golden_file": GOLDEN.name}

    def save() -> None:
        run["questions"] = len(rows)
        ordered = [rows[q["id"]] for q in questions if q["id"] in rows]
        RESULTS.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"run": run, "answers": ordered}, ensure_ascii=False, indent=2, default=str),
                       encoding="utf-8")

    todo = [q for q in questions if q["id"] not in rows]
    print(f"{len(questions)} questions, {len(rows)} already answered; models: {', '.join(run['models'])}")
    for n, q in enumerate(todo, 1):
        started = time.perf_counter()
        answer = generate_answer(q["question"], golden_hits(q))
        row = answer_row(q, answer, time.perf_counter() - started)
        how = ("not answered: " + "; ".join(row["notes"]) if failed_everywhere(row)
               else f"{row['model']}" + (" after a rewrite" if row["attempts"] == 2 else "")
               + (" -> safe reply (failed the checks twice)" if row["fallback"] else "")
               + ("" if row["found_answer"] or row["fallback"] else " (says the sources do not answer)"))
        print(f"[{len(rows) + 1}/{len(questions)}] {q['id']}: {how} ({row['seconds']}s)")
        if failed_everywhere(row):
            if all("HTTP 429" in note for note in row["notes"]):
                save()
                print(f"Every model's free quota is used up for now. Run again later: --resume {out}")
                return 0
            continue
        rows[q["id"]] = row
        save()
        if n < len(todo):
            provider = next((p for p, m, _ in chain if m == row["model"]), chain[0][0])
            time.sleep(args.pause if args.pause is not None else settings.EVAL_GENERATOR_PAUSE_SECONDS.get(provider, 5))

    save()
    missing = len(questions) - len(rows)
    print(f"\nwritten {out}" + (f"  ({missing} not answered: run again with --resume)" if missing else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
