"""The RAG triad: score the whole pipeline (retrieval + generator, ingestion/rag_pipeline.py) with DeepEval's
contextual relevancy, faithfulness and answer relevancy, on golden_dataset/rag-triad-dataset.json.

Run from backend/ (needs Docker up, `chunk` + `embed` done, requirements-eval.txt, and GEMINI_API_KEY /
GROQ_API_KEY in ../.env for the generator and the judge):

    .venv\\Scripts\\python eval\\rag_triad_eval.py                          rerank on, AI rewrite off, judge groq
    .venv\\Scripts\\python eval\\rag_triad_eval.py --rewrite                also run the question-understanding AI step
    .venv\\Scripts\\python eval\\rag_triad_eval.py --no-rerank
    .venv\\Scripts\\python eval\\rag_triad_eval.py --judge claude --workers 3
    .venv\\Scripts\\python eval\\rag_triad_eval.py --limit 3                try a few questions first
    .venv\\Scripts\\python eval\\rag_triad_eval.py --resume <rag-triad-*.json>
                         continue a stopped run (quota, Ctrl+C); with another --judge it scores the same answers again
    .venv\\Scripts\\python eval\\rag_triad_eval.py --resume <file> --again  score every question again

The dataset has questions only; none of the three metrics needs a reference answer:
- Contextual relevancy (retrieval): share of the retrieved chunks' statements that are relevant to the question.
  input = question, retrieval_context = every chunk retrieval returned (full text).
- Faithfulness (generator): share of the answer's claims that the sources support.
  retrieval_context = the sources as the generator saw them ([S1]..[S8], cut to GENERATOR_SOURCES_MAX_CHARS).
- Answer relevancy (generator): share of the answer's statements that address the question.
The [S#] citations are taken out of the answer before judging. A safe reply (no checked answer) gets no
faithfulness or answer relevancy score; it is counted. Its contextual relevancy is still scored.

Two phases in one run:
1. the pipeline: each question through answer_question(); saved to eval/results/rag-triad-<date>_<time>.json
   after every question. Before the first question bge-m3 (and the reranker) are loaded once, so model
   loading is timed apart and the per-question times are not skewed. Each step is timed (understand,
   search, generate); the pause between questions for the free-tier limits is not counted.
2. the judge: each scored question appended to <name>.deepeval[-<judge>]-progress.jsonl at once; each metric
   timed. Writes <name>.deepeval[-<judge>].json and .md, with the average retrieval and generator times.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "1")   # DeepEval sends usage data unless told not to
os.environ.setdefault("TQDM_DISABLE", "1")
os.environ.setdefault("PGCONNECT_TIMEOUT", "10")           # a stopped database fails in 10 s, not ~2 minutes
from evaluate_generator_with_deepeval import judges_own_answers, without_citations  # noqa: E402
from evaluate_with_deepeval import JUDGES, trimmed  # noqa: E402

DATASET = BACKEND / "golden_dataset" / "rag-triad-dataset.json"
RESULTS = BACKEND / "eval" / "results"
METRICS = ("contextual_relevancy", "faithfulness", "answer_relevancy")
LABELS = {"contextual_relevancy": "contextual relevancy", "faithfulness": "faithfulness",
          "answer_relevancy": "answer relevancy"}
QUOTA_WORDS = ("tokens per day", "DailyLimitReached", "UsageLimitReached")
LOWEST_SHOWN = 5


# ---------------------------------------------------------------- phase 1: the pipeline

def is_safe_reply(row: dict) -> bool:
    return bool(row.get("fallback") or not row.get("model"))


def failed_everywhere(row: dict) -> bool:
    """No model wrote anything (every call failed or no key) although chunks were found: retried on --resume."""
    return row.get("model") is None and len(row["chunks"]) > 0 and not row.get("problems")


def pipeline_row(question: dict, result) -> dict:
    a, u = result.answer, result.understood
    s = dict(result.seconds)
    s["retrieval"] = round(s.get("understand", 0) + s.get("search", 0), 2)
    s["pipeline"] = round(s["retrieval"] + s.get("generate", 0), 2)
    return {
        "id": question["id"], "question": question["question"],
        "english_question": u.english_question, "understood_by": u.model, "understood_note": u.note,
        "campus": result.campus, "retrieval_notes": result.notes,
        "chunks": [{"chunk_id": h.chunk_id, "title": h.title, "url": h.url, "campus": h.campus,
                    "score": h.score, "rerank_score": h.rerank_score, "text": h.text} for h in result.hits],
        "answer": a.text, "found_answer": a.found_answer, "model": a.model, "attempts": a.attempts,
        "fallback": a.fallback, "problems": a.problems, "generator_notes": a.notes,
        "cited": [f"S{x.number}" for x in a.cited],
        "sources": [{"source": f"S{x.number}", "chunk_id": x.chunk_id, "cut": x.cut, "text": x.text} for x in a.sources],
        "seconds": s,
    }


def connect_database():
    from database.storage.postgres_database import PostgresDatabase
    import psycopg
    try:
        return PostgresDatabase()
    except psycopg.OperationalError as e:
        print(f"Cannot reach PostgreSQL ({type(e).__name__}). Start Docker Desktop, then run "
              "`docker compose up -d` in the repo root and try again.")
        return None


def run_pipeline(questions: list[dict], out: Path, saved: dict, pause: float | None) -> bool:
    """Phase 1. Answers the questions not in the file yet; False when every model's quota is used up."""
    from ingestion import settings
    from ingestion.rag_pipeline import answer_question
    from ingestion.retrieve.search_chunks import search

    run = saved["run"]
    rows = {r["id"]: r for r in saved["answers"] if not failed_everywhere(r)}
    todo = [q for q in questions if q["id"] not in rows]

    def save() -> None:
        run["questions"] = len(rows)
        RESULTS.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"run": run, "answers": [rows[q["id"]] for q in questions if q["id"] in rows]},
                                  ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    print(f"phase 1, the pipeline: {len(questions)} questions, {len(rows)} already answered "
          f"(rewrite {'on' if run['rewrite'] else 'off'}, rerank {'on' if run['rerank'] else 'off'})")
    if not todo:
        return True
    db = connect_database()
    if db is None:
        return False
    if not db.embedding_counts(settings.EMBED_MODEL)["chunks"]:
        print("The chunk table is empty: run `python -m ingestion chunk` and `embed` first.")
        return False

    started = time.perf_counter()
    search(db, "warm up: Bahria University admission", None, settings.RETRIEVE_ANSWER_CHUNKS, run["rerank"])
    run.setdefault("model_loading_seconds", []).append(round(time.perf_counter() - started, 2))
    print(f"models loaded in {run['model_loading_seconds'][-1]}s (not counted in the per-question times)")

    phase_started = time.perf_counter()
    paused = 0.0
    stopped = False
    for n, q in enumerate(todo, 1):
        result = answer_question(db, q["question"], rerank=run["rerank"], top=run["top"],
                                 use_ai=True, rewrite=run["rewrite"], generate=True)
        row = pipeline_row(q, result)
        s = row["seconds"]
        how = ("not answered: " + "; ".join(row["generator_notes"]) if failed_everywhere(row)
               else ("safe reply" if is_safe_reply(row) else row["model"])
               + (" after a rewrite" if row["attempts"] == 2 else ""))
        print(f"[{len(rows) + 1}/{len(questions)}] {q['id']}: {len(row['chunks'])} chunks, {how} "
              f"(retrieval {s['retrieval']}s, generator {s.get('generate', 0)}s)")
        if failed_everywhere(row):
            if row["generator_notes"] and all("HTTP 429" in note for note in row["generator_notes"]):
                print(f"Every generator model's free quota is used up for now. Run again later: --resume {out}")
                stopped = True
                break
            continue
        rows[q["id"]] = row
        save()
        if n < len(todo):
            provider = next((p for p, m, *_ in settings.GENERATOR_MODELS if m == row["model"]),
                            settings.GENERATOR_MODELS[0][0])
            wait = pause if pause is not None else settings.EVAL_GENERATOR_PAUSE_SECONDS.get(provider, 5)
            time.sleep(wait)
            paused += wait
    run["phase1_seconds"] = round(run.get("phase1_seconds", 0) + time.perf_counter() - phase_started - paused, 2)
    run["phase1_paused_seconds"] = round(run.get("phase1_paused_seconds", 0) + paused, 2)
    save()
    saved["answers"] = [rows[q["id"]] for q in questions if q["id"] in rows]
    return not stopped


# ---------------------------------------------------------------- phase 2: the judge

def score_question(row: dict, judge) -> dict:
    """The three metrics for one question, each timed; a metric that fails is recorded with its error.
    When Groq says 413 (too large), a context metric is retried with the context cut to EVAL_CONTEXT_STEPS_CHARS."""
    import httpx
    from deepeval.metrics import AnswerRelevancyMetric, ContextualRelevancyMetric, FaithfulnessMetric
    from deepeval.test_case import LLMTestCase

    from ingestion import settings

    answer = without_citations(row["answer"] or "")
    chunk_texts = [c["text"] for c in row["chunks"] if c.get("text")]
    source_texts = [s["text"] for s in row["sources"] if s.get("text")]
    out = {"id": row["id"], "question": row["question"], "answer": row["answer"], "model": row.get("model"),
           "safe_reply": is_safe_reply(row), "seconds": row["seconds"], "judge_seconds": {}}
    plan = (("contextual_relevancy", ContextualRelevancyMetric, chunk_texts),
            ("faithfulness", FaithfulnessMetric, source_texts),
            ("answer_relevancy", AnswerRelevancyMetric, None))
    for name, cls, context in plan:
        if name != "contextual_relevancy" and out["safe_reply"]:
            out[name] = {"score": None, "reason": "safe reply: the generator gave no checked answer, so it is not judged"}
            continue
        if context is not None and not context:
            out[name] = {"score": None, "reason": "no chunks: retrieval found nothing to judge"}
            continue
        total = sum(map(len, context or []))
        sizes = [None] + ([c for c in settings.EVAL_CONTEXT_STEPS_CHARS if c < total] if context else [])
        started = time.perf_counter()
        for size in sizes:
            case = LLMTestCase(input=row["question"], actual_output=answer,
                               retrieval_context=None if context is None else
                               (context if size is None else trimmed(context, size)))
            metric = cls(model=judge, threshold=settings.EVAL_PASS_SCORE, include_reason=True, async_mode=True)
            try:
                metric.measure(case)
                out[name] = {"score": round(float(metric.score), 4), "reason": metric.reason, "context_cut_to": size}
                break
            except httpx.HTTPStatusError as e:
                out[name] = {"score": None, "reason": None, "error": f"HTTP {e.response.status_code}: {e.response.text[:300]}"}
                if e.response.status_code != 413:
                    break
            except Exception as e:  # noqa: BLE001
                out[name] = {"score": None, "reason": None, "error": f"{type(e).__name__}: {e}"[:500]}
                break
        out["judge_seconds"][name] = round(time.perf_counter() - started, 2)
    return out


def score_all(answers: list[dict], judge, progress: Path, again: bool, workers: int) -> tuple[list[dict], bool, float]:
    """Phase 2. Returns the scored rows (in dataset order), whether the judge's quota stopped it, and its seconds."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    done: dict[int, dict] = {}
    if progress.exists() and not again:
        current = {r["id"]: r["answer"] for r in answers}
        for line in progress.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if (row.get("judge") == judge.get_model_name() and not any(row[m].get("error") for m in METRICS)
                    and row.get("answer") == current.get(row["id"])):
                done[row["id"]] = row
    elif again and progress.exists():
        progress.unlink()

    print(f"phase 2, the judge: {len(answers)} answers, judge {judge.get_model_name()}, {len(done)} already scored")
    todo = [r for r in answers if r["id"] not in done]
    finished = dict(done)
    stopped = False
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(score_question, r, judge): r for r in todo}
        for n, future in enumerate(as_completed(futures), len(done) + 1):
            row = future.result()
            row["judge"] = judge.get_model_name()
            errors = " ".join(row[m].get("error") or "" for m in METRICS)
            if any(word in errors for word in QUOTA_WORDS):
                stopped = True
                for f in futures:
                    f.cancel()
                continue
            finished[row["id"]] = row
            with progress.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            scores = "  ".join(f"{LABELS[m]} {row[m].get('score')}" for m in METRICS)
            print(f"[{n}/{len(answers)}] {row['id']}: {scores}  ({sum(row['judge_seconds'].values()):.1f}s, "
                  f"judge calls so far: {judge.calls})")
    if stopped:
        print(f"The judge's usage limit for {judge.name} is reached. Run again later with --resume; "
              "finished questions are kept.")
    return [finished[r["id"]] for r in answers if r["id"] in finished], stopped, time.perf_counter() - started


# ---------------------------------------------------------------- the report

def summarise(rows: list[dict], pass_score: float) -> dict:
    out = {"questions": len(rows), "safe_replies": sum(1 for r in rows if r["safe_reply"])}
    for name in METRICS:
        scores = [r[name]["score"] for r in rows if r[name].get("score") is not None]
        out[name] = {"scored": len(scores), "mean": round(sum(scores) / len(scores), 4) if scores else None,
                     "passed": sum(1 for s in scores if s >= pass_score)}
    return out


def time_stats(values: list[float]) -> dict:
    if not values:
        return {"n": 0, "mean": None, "median": None, "min": None, "max": None, "total": 0}
    return {"n": len(values), "mean": round(statistics.mean(values), 2), "median": round(statistics.median(values), 2),
            "min": round(min(values), 2), "max": round(max(values), 2), "total": round(sum(values), 2)}


def timings(answers: list[dict], rows: list[dict], run: dict, judge_wall: float) -> dict:
    steps = ["retrieval", "understand", "search", "generate", "pipeline"] if run["rewrite"] else \
            ["retrieval", "generate", "pipeline"]
    pipeline = {step: time_stats([r["seconds"][step] for r in answers if step in r["seconds"]]) for step in steps}
    judge = {m: time_stats([r["judge_seconds"][m] for r in rows if m in r.get("judge_seconds", {})]) for m in METRICS}
    judge["per question"] = time_stats([sum(r.get("judge_seconds", {}).values()) for r in rows])
    return {"pipeline": pipeline, "judge": judge,
            "model_loading_seconds": run.get("model_loading_seconds", []),
            "phase1_seconds": run.get("phase1_seconds"), "phase1_paused_seconds": run.get("phase1_paused_seconds"),
            "phase2_seconds_this_run": round(judge_wall, 2)}


def write_report(path: Path, stem: str, data: dict, rows: list[dict], judge_name: str, pass_score: float,
                 judge_wall: float) -> tuple[Path, Path]:
    run, answers = data["run"], data["answers"]
    overall = summarise(rows, pass_score)
    times = timings(answers, rows, run, judge_wall)
    own = judges_own_answers(judge_name, answers)
    out_json, out_md = path.with_name(stem + ".json"), path.with_name(stem + ".md")
    out_json.write_text(json.dumps({"answers_file": path.name, "run": run, "judge": judge_name,
                                    "judge_scores_its_own_answers": own, "pass_score": pass_score,
                                    "at": datetime.now().isoformat(timespec="seconds"), "overall": overall,
                                    "timings": times, "per_question": rows}, ensure_ascii=False, indent=2),
                        encoding="utf-8")

    def score(s: dict) -> str:
        return "-" if s["mean"] is None else f"{s['mean']:.2f} ({s['passed']}/{s['scored']} pass)"

    def sec(v) -> str:
        return "-" if v is None else f"{v:.2f}"

    def time_table(groups: dict[str, dict]) -> list[str]:
        return ["| | questions | average (s) | median (s) | fastest (s) | slowest (s) | total (s) |",
                "|---|---:|---:|---:|---:|---:|---:|",
                *[f"| {k} | {s['n']} | {sec(s['mean'])} | {sec(s['median'])} | {sec(s['min'])} | {sec(s['max'])} "
                  f"| {sec(s['total'])} |" for k, s in groups.items()], ""]

    p = times["pipeline"]
    names = {"retrieval": "**retrieval**" + (" (understand + search)" if run["rewrite"] else " (search)"),
             "understand": "understand (AI rewrite)", "search": "search (+ rerank)" if run["rerank"] else "search",
             "generate": "**generator**", "pipeline": "whole pipeline"}
    lines = [f"# RAG triad (DeepEval): {path.name}", "",
             f"Judge: `{judge_name}`. A question passes a metric at {pass_score} or above.", "",
             f"Pipeline: AI rewrite **{'on' if run['rewrite'] else 'off'}**, rerank **{'on' if run['rerank'] else 'off'}**, "
             f"{run['top']} chunks to the generator, generator chain {', '.join(run['generator_models'])}. "
             f"Dataset: `{run['dataset']}` ({len(answers)} questions answered, {len(rows)} scored).", "",
             "- **Contextual relevancy** (retrieval): share of the retrieved chunks' statements relevant to the question.",
             "- **Faithfulness** (generator): share of the answer's claims that the sources it was given support.",
             "- **Answer relevancy** (generator): share of the answer's statements that address the question.",
             "- **Safe replies** get no faithfulness or answer relevancy score; their contextual relevancy is scored.", ""]
    if own:
        lines += [f"**Warning:** the judge also wrote some of these answers ({', '.join(own)}). "
                  "A model tends to rate its own writing higher; use another judge for those.", ""]
    lines += ["## Scores", "",
              "| questions | safe replies | contextual relevancy | faithfulness | answer relevancy |",
              "|---:|---:|---:|---:|---:|",
              f"| {overall['questions']} | {overall['safe_replies']} | {score(overall['contextual_relevancy'])} "
              f"| {score(overall['faithfulness'])} | {score(overall['answer_relevancy'])} |", "",
              "## Time", "",
              f"- **average retrieval time: {sec(p['retrieval']['mean'])} s** per question",
              f"- **average generator time: {sec(p['generate']['mean'])} s** per question", "",
              "### Pipeline steps (phase 1)", "", *time_table({names[k]: v for k, v in p.items()}),
              "Loading bge-m3" + (" and the reranker" if run["rerank"] else "") + " before the first question: "
              + ", ".join(f"{s:.1f} s" for s in times["model_loading_seconds"]) + " (not in the table). "
              f"Phase 1 took {sec(times['phase1_seconds'])} s of work plus {sec(times['phase1_paused_seconds'])} s of "
              "pauses for the free-tier limits. The generator time includes a rewrite after failed checks and "
              "moving on to a backup model.", "",
              "### Judging (phase 2)", "", *time_table({LABELS.get(k, k): v for k, v in times["judge"].items()}),
              f"Phase 2 took {times['phase2_seconds_this_run']:.1f} s in this run (questions already scored "
              "earlier are not counted).", "",
              "## Per question", "",
              "| id | question | contextual relevancy | faithfulness | answer relevancy | retrieval (s) | generator (s) |",
              "|---:|---|---:|---:|---:|---:|---:|"]

    def cell(r: dict, m: str) -> str:
        v = r[m].get("score")
        return "safe reply" if v is None and r["safe_reply"] and m != "contextual_relevancy" else \
               ("error" if r[m].get("error") else ("-" if v is None else f"{v:.2f}"))

    for r in rows:
        q = r["question"].replace("|", "/")
        lines.append(f"| {r['id']} | {q} | {cell(r, 'contextual_relevancy')} | {cell(r, 'faithfulness')} "
                     f"| {cell(r, 'answer_relevancy')} | {sec(r['seconds'].get('retrieval'))} "
                     f"| {sec(r['seconds'].get('generate'))} |")
    lines.append("")
    safe = [r for r in rows if r["safe_reply"]]
    if safe:
        lines += ["## Safe replies", ""] + [f"- **{r['id']}**: {r['question']}" for r in safe] + [""]
    errors = [r for r in rows if any(r[m].get("error") for m in METRICS)]
    if errors:
        lines += [f"## Not scored ({len(errors)})", ""]
        lines += [f"- **{r['id']}**: " + "; ".join(f"{LABELS[m]}: {r[m]['error']}" for m in METRICS if r[m].get("error"))
                  for r in errors] + [""]
    cut = [(r, m) for r in rows for m in METRICS if r[m].get("context_cut_to")]
    if cut:
        lines += ["Context cut shorter to fit Groq's request limit (scores may be lower than with the full text): "
                  + ", ".join(f"{r['id']} {LABELS[m]} ({r[m]['context_cut_to']:,} chars)" for r, m in cut), ""]
    for m in METRICS:
        low = sorted((r for r in rows if r[m].get("score") is not None), key=lambda r: r[m]["score"])[:LOWEST_SHOWN]
        lines += [f"## Lowest {LABELS[m]} (up to {LOWEST_SHOWN})", ""]
        for r in low:
            lines.append(f"- **{r['id']}** {r[m]['score']:.2f}: {r['question']}  \n  > {r['answer']}  \n"
                         f"  {r[m].get('reason') or ''}")
        lines.append("")
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_json, out_md


# ---------------------------------------------------------------- main

def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", line_buffering=True)
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(prog="eval/rag_triad_eval.py",
                                 description="RAG triad: contextual relevancy, faithfulness, answer relevancy (DeepEval).")
    ap.add_argument("--rewrite", action="store_true", help="run the question-understanding AI step (default: off, searched as typed)")
    ap.add_argument("--no-rerank", action="store_true", help="turn the reranker off (default: on)")
    ap.add_argument("--top", type=int, default=None, help="chunks sent to the generator (default: settings.RETRIEVE_ANSWER_CHUNKS)")
    ap.add_argument("--limit", type=int, default=None, help="only the first N questions")
    ap.add_argument("--judge", choices=JUDGES, default="groq", help="who judges (default: groq)")
    ap.add_argument("--model", default=None, help="judge model name (default: settings.EVAL_JUDGE_MODEL / EVAL_GEMINI_MODEL / EVAL_CLAUDE_MODEL)")
    ap.add_argument("--workers", type=int, default=None, help="questions judged at the same time (default: settings.EVAL_WORKERS)")
    ap.add_argument("--pause", type=float, default=None, help="seconds between pipeline questions (default: by provider)")
    ap.add_argument("--resume", default=None, help="a rag-triad-*.json file to continue (its pipeline settings are kept)")
    ap.add_argument("--again", action="store_true", help="ignore the judge's saved progress and score every question again")
    args = ap.parse_args()

    from database.storage.connection_settings import load_env_file
    load_env_file()
    from ingestion import settings

    questions = json.loads(DATASET.read_text(encoding="utf-8"))
    if args.limit:
        questions = questions[:args.limit]

    if args.resume:
        out = Path(args.resume)
        saved = json.loads(out.read_text(encoding="utf-8"))
        run = saved["run"]
        if args.rewrite != run["rewrite"] or args.no_rerank == run["rerank"] or (args.top and args.top != run["top"]):
            print(f"note: resuming with the saved pipeline settings (rewrite {run['rewrite']}, rerank {run['rerank']}, "
                  f"top {run['top']}); the flags given are ignored")
    else:
        run = {"at": datetime.now().isoformat(timespec="seconds"), "dataset": DATASET.name,
               "rewrite": args.rewrite, "rerank": not args.no_rerank, "top": args.top or settings.RETRIEVE_ANSWER_CHUNKS,
               "generator_models": [m[1] for m in settings.GENERATOR_MODELS]}
        suffix = ("-rewrite" if args.rewrite else "") + ("-no-rerank" if args.no_rerank else "")
        out = RESULTS / f"rag-triad-{datetime.now():%Y-%m-%d_%H%M}{suffix}.json"
        saved = {"run": run, "answers": []}

    if not run_pipeline(questions, out, saved, args.pause) and not saved["answers"]:
        return 1
    wanted = {q["id"] for q in questions}
    answers = [r for r in saved["answers"] if r["id"] in wanted]
    print(f"written {out}")
    if not answers:
        return 1

    if args.judge == "gemini":
        from gemini_judge import GeminiJudge as Judge
    elif args.judge == "claude":
        from claude_judge import ClaudeCodeJudge as Judge
    else:
        from groq_judge import GroqJudge as Judge
    judge = Judge(model=args.model)
    if judges_own_answers(judge.get_model_name(), answers):
        print(f"warning: the judge {judge.get_model_name()} also wrote some of these answers")

    stem = out.with_suffix("").name + (".deepeval" if args.judge == "groq" else f".deepeval-{args.judge}")
    rows, _, judge_wall = score_all(answers, judge, out.with_name(stem + "-progress.jsonl"), args.again,
                                    args.workers or settings.EVAL_WORKERS)
    out_json, out_md = write_report(out, stem, {"run": run, "answers": answers}, rows, judge.get_model_name(),
                                    settings.EVAL_PASS_SCORE, judge_wall)
    overall = summarise(rows, settings.EVAL_PASS_SCORE)
    times = timings(answers, rows, run, judge_wall)["pipeline"]
    for m in METRICS:
        s = overall[m]
        print(f"  {LABELS[m]}: mean {s['mean']}  ({s['passed']}/{s['scored']} pass)")
    print(f"  safe replies: {overall['safe_replies']}")
    print(f"  average retrieval {times['retrieval']['mean']}s, average generator {times['generate']['mean']}s")
    print(f"written {out_json.name} and {out_md.name} in {out.parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
