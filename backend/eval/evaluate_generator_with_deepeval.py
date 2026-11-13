"""Score a generator answers file (from eval/run_generator.py) with DeepEval's faithfulness and answer
relevancy, using a Groq model (eval/groq_judge.py, default), a Gemini model (--judge gemini) or Claude Code
itself (--judge claude) as the judge.

Run from backend/ (needs requirements-eval.txt and the judge's key in ../.env):

    .venv\\Scripts\\python eval\\evaluate_generator_with_deepeval.py                     newest generator-answers file
    .venv\\Scripts\\python eval\\evaluate_generator_with_deepeval.py <answers.json>
    .venv\\Scripts\\python eval\\evaluate_generator_with_deepeval.py --limit 3           try a few questions first
    .venv\\Scripts\\python eval\\evaluate_generator_with_deepeval.py --only-approved
    .venv\\Scripts\\python eval\\evaluate_generator_with_deepeval.py --again             score every question again
    .venv\\Scripts\\python eval\\evaluate_generator_with_deepeval.py --judge claude --workers 3

The generator golden dataset has no reference answers, so both metrics need none:
- Faithfulness: share of the answer's claims that the golden context supports (catches made-up facts).
  input = question, actual_output = the answer, retrieval_context = the golden context chunks.
- Answer relevancy: share of the answer's statements that address the question (catches off-topic or
  padded answers, and "I could not find it" when the context does answer it).
The [S#] citations are taken out of the answer before judging. A safe reply (the generator gave no
checked answer) is not judged: it is counted in the report as not answered.

Pick a judge that did not write the answers: the Groq default (EVAL_JUDGE_MODEL, gpt-oss-120b) is also the
generator's last backup, so the report warns when the judge scores its own answers.

Each scored question is appended to <answers name>.deepeval[-<judge>]-progress.jsonl at once, so a stopped
run continues where it stopped. Writes <answers name>.deepeval[-<judge>].json and .md.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "1")   # DeepEval sends usage data unless told not to
from evaluate_with_deepeval import JUDGES, trimmed  # noqa: E402

RESULTS = BACKEND / "eval" / "results"
METRICS = ("faithfulness", "answer_relevancy")
LOWEST_SHOWN = 10


def newest_answers_file() -> Path | None:
    files = [f for f in sorted(RESULTS.glob("generator-answers-*.json")) if ".deepeval" not in f.name]
    return files[-1] if files else None


def without_citations(answer: str) -> str:
    from ingestion.generator.generated_answer_checks import CITATION_RE
    text = re.sub(r"[ \t]+", " ", CITATION_RE.sub("", answer))
    return re.sub(r" +([.,;:!?۔])", r"\1", text).strip()


def score_question(row: dict, judge) -> dict:
    """Both metrics for one answer; a metric that fails is recorded with its error, not raised.
    When Groq says 413 (too large), faithfulness is retried with the context cut to settings.EVAL_CONTEXT_STEPS_CHARS."""
    import httpx
    from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric
    from deepeval.test_case import LLMTestCase

    from ingestion import settings

    context = [t for t in row["golden_context"] if t]
    out = {"id": row["id"], "question": row["question"], "question_type": row.get("question_type"),
           "status": row.get("status"), "model": row.get("model"), "attempts": row.get("attempts"),
           "fallback": row.get("fallback"), "found_answer": row.get("found_answer"), "answer": row["answer"],
           "context_chars": sum(map(len, context))}
    if row.get("fallback") or not row.get("model"):
        for name in METRICS:
            out[name] = {"score": None, "reason": "safe reply: the generator gave no checked answer, so it is not judged"}
        return out
    answer = without_citations(row["answer"])
    sizes = [None, *[c for c in settings.EVAL_CONTEXT_STEPS_CHARS if c < out["context_chars"]]]
    for name, cls, uses_context in (("faithfulness", FaithfulnessMetric, True),
                                    ("answer_relevancy", AnswerRelevancyMetric, False)):
        for size in (sizes if uses_context else [None]):
            case = LLMTestCase(input=row["question"], actual_output=answer,
                               retrieval_context=context if size is None else trimmed(context, size))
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
    return out


def summarise(rows: list[dict], pass_score: float) -> dict:
    out = {"questions": len(rows), "safe_replies": sum(1 for r in rows if r.get("fallback") or not r.get("model"))}
    for name in METRICS:
        scores = [r[name]["score"] for r in rows if r[name].get("score") is not None]
        out[name] = {"scored": len(scores),
                     "mean": round(sum(scores) / len(scores), 4) if scores else None,
                     "passed": sum(1 for s in scores if s >= pass_score)}
    return out


def output_stem(path: Path, judge_kind: str) -> str:
    return path.with_suffix("").name + (".deepeval" if judge_kind == "groq" else f".deepeval-{judge_kind}")


def judges_own_answers(judge_name: str, rows: list[dict]) -> list[str]:
    """Generator models whose answers this judge scores (the judge name ends with the model name)."""
    return sorted({r["model"] for r in rows if r.get("model") and judge_name.endswith(r["model"])})


def write_report(path: Path, data: dict, rows: list[dict], judge_name: str, pass_score: float,
                 judge_kind: str) -> tuple[Path, Path]:
    overall = summarise(rows, pass_score)
    by_type_rows: dict[str, list] = defaultdict(list)
    by_model_rows: dict[str, list] = defaultdict(list)
    for r in rows:
        by_type_rows[r.get("question_type") or "not stated"].append(r)
        by_model_rows[r.get("model") or "no model"].append(r)
    by_type = {k: summarise(v, pass_score) for k, v in sorted(by_type_rows.items())}
    by_model = {k: summarise(v, pass_score) for k, v in sorted(by_model_rows.items())}
    own = judges_own_answers(judge_name, rows)
    out_json = path.with_name(output_stem(path, judge_kind) + ".json")
    out_md = path.with_name(output_stem(path, judge_kind) + ".md")
    out_json.write_text(json.dumps({"answers_file": path.name, "run": data.get("run"), "judge": judge_name,
                                    "judge_scores_its_own_answers": own, "pass_score": pass_score,
                                    "at": datetime.now().isoformat(timespec="seconds"), "overall": overall,
                                    "by_question_type": by_type, "by_generator_model": by_model,
                                    "per_question": rows}, ensure_ascii=False, indent=2), encoding="utf-8")

    def cell(s: dict) -> str:
        return "-" if s["mean"] is None else f"{s['mean']:.2f} ({s['passed']}/{s['scored']} pass)"

    def table(groups: dict[str, dict]) -> list[str]:
        return ["| | questions | safe replies | faithfulness | answer relevancy |", "|---|---:|---:|---:|---:|",
                *[f"| {k} | {s['questions']} | {s['safe_replies']} | {cell(s['faithfulness'])} | {cell(s['answer_relevancy'])} |"
                  for k, s in groups.items()], ""]

    answered = [r for r in rows if r.get("model") and not r.get("fallback")]
    lines = [f"# Generator DeepEval metrics: {path.name}", "",
             f"Judge: `{judge_name}`. A question passes a metric at {pass_score} or above.", "",
             f"Generator run: {json.dumps(data.get('run'))}", "",
             "- **Faithfulness**: share of the answer's claims that the golden context supports.",
             "- **Answer relevancy**: share of the answer's statements that address the question.",
             "- **Safe replies** (the generator gave no checked answer) are not judged.", ""]
    if own:
        lines += [f"**Warning:** the judge also wrote some of these answers ({', '.join(own)}). "
                  "A model tends to rate its own writing higher; use another judge for those.", ""]
    lines += ["## The generator's own checks (no judge)", "",
              f"- questions: {len(rows)}",
              f"- answered with a checked answer: {len(answered)}",
              f"- answered after one rewrite: {sum(1 for r in answered if r.get('attempts') == 2)}",
              f"- safe replies (failed the code checks twice, or no model): {overall['safe_replies']}",
              f"- said the sources do not answer (all golden contexts do): "
              f"{sum(1 for r in answered if r.get('found_answer') is False)}",
              f"- written by: " + ", ".join(f"{m} {n}" for m, n in Counter(r.get('model') or 'no model' for r in rows).most_common()),
              "", "## Overall", "", *table({"all": overall}),
              "## By question type", "", *table(by_type)]
    if len(by_model) > 1:
        lines += ["## By the model that wrote the answer", "", *table(by_model)]
    cut = [r for r in rows if r["faithfulness"].get("context_cut_to")]
    if cut:
        lines += [f"Golden context cut shorter to fit Groq's request limit ({len(cut)} questions; faithfulness may be "
                  "lower than with the full text): " + ", ".join(f"{r['id']} ({r['context_chars']:,} → "
                                                              f"{r['faithfulness']['context_cut_to']:,} chars)" for r in cut), ""]
    not_found = [r for r in answered if r.get("found_answer") is False]
    if not_found:
        lines += ["## Said the sources do not answer", ""]
        lines += [f"- **{r['id']}** ({r['model']}): {r['question']}  \n  > {r['answer']}" for r in not_found] + [""]
    safe = [r for r in rows if r.get("fallback") or not r.get("model")]
    if safe:
        lines += ["## Safe replies (not judged)", ""]
        lines += [f"- **{r['id']}** ({r.get('model') or 'no model'}): {r['question']}" for r in safe] + [""]
    errors = [r for r in rows if any(r[m].get("error") for m in METRICS)]
    if errors:
        lines += [f"## Not scored ({len(errors)})", ""]
        lines += [f"- **{r['id']}**: " + "; ".join(f"{m}: {r[m]['error']}" for m in METRICS if r[m].get("error")) for r in errors]
        lines.append("")
    for name in METRICS:
        low = sorted((r for r in rows if r[name].get("score") is not None), key=lambda r: r[name]["score"])[:LOWEST_SHOWN]
        lines += [f"## Lowest {name.replace('_', ' ')} (up to {LOWEST_SHOWN})", ""]
        for r in low:
            lines.append(f"- **{r['id']}** {r[name]['score']:.2f} ({r['model']}): {r['question']}  \n"
                         f"  > {r['answer']}  \n  {r[name].get('reason') or ''}")
        lines.append("")
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_json, out_md


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", line_buffering=True)
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(prog="eval/evaluate_generator_with_deepeval.py")
    ap.add_argument("answers_file", nargs="?", help="a generator-answers-*.json file (default: the newest)")
    ap.add_argument("--only-approved", action="store_true", help='only questions whose status is "approved"')
    ap.add_argument("--limit", type=int, default=None, help="score only the first N questions")
    ap.add_argument("--judge", choices=JUDGES, default="groq", help="who judges (default: groq)")
    ap.add_argument("--workers", type=int, default=None, help="questions judged at the same time (default: settings.EVAL_WORKERS)")
    ap.add_argument("--model", default=None, help="judge model name (default: settings.EVAL_JUDGE_MODEL / EVAL_GEMINI_MODEL / EVAL_CLAUDE_MODEL)")
    ap.add_argument("--again", action="store_true", help="ignore saved progress and score every question again")
    args = ap.parse_args()

    from database.storage.connection_settings import load_env_file
    load_env_file()

    from ingestion import settings

    path = Path(args.answers_file) if args.answers_file else newest_answers_file()
    if not path or not path.exists():
        print("No generator answers file in eval/results/: run eval/run_generator.py first.")
        return 1
    data = json.loads(path.read_text(encoding="utf-8"))
    answers = data["answers"]
    if args.only_approved:
        answers = [r for r in answers if r.get("status") == "approved"]
    if args.limit:
        answers = answers[:args.limit]

    if args.judge == "gemini":
        from gemini_judge import GeminiJudge as Judge
    elif args.judge == "claude":
        from claude_judge import ClaudeCodeJudge as Judge
    else:
        from groq_judge import GroqJudge as Judge
    judge = Judge(model=args.model)
    own = judges_own_answers(judge.get_model_name(), answers)
    if own:
        print(f"warning: the judge {judge.get_model_name()} also wrote answers in this file ({', '.join(own)})")

    progress = path.with_name(output_stem(path, args.judge) + "-progress.jsonl")
    done: dict[str, dict] = {}
    if progress.exists() and not args.again:
        current = {r["id"]: r["answer"] for r in answers}
        for line in progress.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            # a question answered again (run_generator.py --redo-safe-replies) has a new answer: score it again
            if (row.get("judge") == judge.get_model_name() and not any(row[m].get("error") for m in METRICS)
                    and row.get("answer") == current.get(row["id"])):
                done[row["id"]] = row
    elif args.again and progress.exists():
        progress.unlink()

    print(f"{path.name}: {len(answers)} answers, judge {judge.get_model_name()}, {len(done)} already scored")
    from concurrent.futures import ThreadPoolExecutor, as_completed

    todo = [r for r in answers if r["id"] not in done]
    finished: dict[str, dict] = dict(done)
    stopped = None
    with ThreadPoolExecutor(max_workers=max(1, args.workers or settings.EVAL_WORKERS)) as pool:
        futures = {pool.submit(score_question, r, judge): r for r in todo}
        for n, future in enumerate(as_completed(futures), len(done) + 1):
            row = future.result()
            row["judge"] = judge.get_model_name()
            errors = " ".join(row[m].get("error") or "" for m in METRICS)
            if any(word in errors for word in ("tokens per day", "DailyLimitReached", "UsageLimitReached")):
                stopped = row["id"]
                for f in futures:
                    f.cancel()
                continue
            finished[row["id"]] = row
            with progress.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            faith, rel = row["faithfulness"].get("score"), row["answer_relevancy"].get("score")
            print(f"[{n}/{len(answers)}] {row['id']}: faithfulness {faith}  relevancy {rel}  (judge calls so far: {judge.calls})")
    if stopped:
        print(f"The judge's usage limit for {judge.name} is reached (at {stopped}). Run again later to continue; "
              f"finished questions are kept.")
    rows = [finished[r["id"]] for r in answers if r["id"] in finished]

    out_json, out_md = write_report(path, data, rows, judge.get_model_name(), settings.EVAL_PASS_SCORE, args.judge)
    overall = summarise(rows, settings.EVAL_PASS_SCORE)
    for name in METRICS:
        s = overall[name]
        print(f"  {name.replace('_', ' ')}: mean {s['mean']}  ({s['passed']}/{s['scored']} pass)")
    print(f"  safe replies (not judged): {overall['safe_replies']}")
    print(f"written {out_json.name} and {out_md.name} in {path.parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
