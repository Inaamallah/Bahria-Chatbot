"""Score a retrieval results file (from eval/run_retrieval.py) with DeepEval's contextual recall and
contextual precision, using a Groq model (eval/groq_judge.py, default) or a Gemini model
(eval/gemini_judge.py, --judge gemini) or Claude Code itself (eval/claude_judge.py, --judge claude) as the judge.

Run from backend/ (needs requirements-eval.txt and GROQ_API_KEY in ../.env):

    .venv\\Scripts\\python eval\\evaluate_with_deepeval.py                     newest file in eval/results/
    .venv\\Scripts\\python eval\\evaluate_with_deepeval.py <results.json>
    .venv\\Scripts\\python eval\\evaluate_with_deepeval.py --limit 5           try a few questions first
    .venv\\Scripts\\python eval\\evaluate_with_deepeval.py --only-approved     only questions whose status is "approved"
    .venv\\Scripts\\python eval\\evaluate_with_deepeval.py --again             score every question again
    .venv\\Scripts\\python eval\\evaluate_with_deepeval.py --judge gemini      Gemini judge (GEMINI_API_KEY)
    .venv\\Scripts\\python eval\\evaluate_with_deepeval.py --judge claude --workers 3   Claude Code judge (your login)

Per question: input = the question, expected_output = the golden expected answer, retrieval_context =
the retrieved chunk texts in rank order. No chatbot answer is needed.
- Contextual recall: share of the expected answer's sentences that some retrieved chunk supports.
- Contextual precision: are the chunks useful for the expected answer ranked above the useless ones.

Each judge has its own files (<results name>.deepeval… for Groq, .deepeval-<judge>… for the others); the report
compares the scores with the other judges' progress files when they exist.
Each scored question is appended to <results name>.deepeval-progress.jsonl at once, so a stopped run
(Ctrl+C, Groq limits) continues where it stopped. Writes <results name>.deepeval.json and .deepeval.md.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "1")   # DeepEval sends usage data unless told not to
RESULTS = BACKEND / "eval" / "results"
METRICS = ("contextual_recall", "contextual_precision")
JUDGES = ("groq", "gemini", "claude")
DISAGREE_BY = 0.3                    # the comparison lists questions where two judges differ by this much


def newest_results_file() -> Path | None:
    files = [f for f in sorted(RESULTS.glob("retrieval-results-*.json")) if f.name.count(".") == 1]
    return files[-1] if files else None


def trimmed(texts: list[str], total: int) -> list[str]:
    """Each text cut to an equal share of `total` characters (short texts keep their spare share for the others)."""
    out, left = list(texts), total
    for n, i in enumerate(sorted(range(len(texts)), key=lambda i: len(texts[i]))):
        share = left // (len(texts) - n)
        out[i] = texts[i][:share]
        left -= len(out[i])
    return out


def score_question(result: dict, judge) -> dict:
    """Both metrics for one question; a metric that fails is recorded with its error, not raised.
    When Groq says 413 (too large), the metric is retried with the chunks cut to settings.EVAL_CONTEXT_STEPS_CHARS."""
    import httpx
    from deepeval.metrics import ContextualPrecisionMetric, ContextualRecallMetric
    from deepeval.test_case import LLMTestCase

    from ingestion import settings

    context = [h["text"] for h in result["retrieved"] if h.get("text")]
    row = {"id": result["id"], "question": result["question"], "question_type": result.get("question_type"),
           "status": result.get("status"), "chunks": len(context), "context_chars": sum(map(len, context))}
    if not context or not (result.get("expected_answer") or "").strip():
        for name in METRICS:
            row[name] = {"score": 0.0 if not context else None, "reason": "no retrieved chunks" if not context else "no expected answer"}
        return row
    sizes = [None, *[c for c in settings.EVAL_CONTEXT_STEPS_CHARS if c < row["context_chars"]]]
    for name, cls in (("contextual_recall", ContextualRecallMetric), ("contextual_precision", ContextualPrecisionMetric)):
        for size in sizes:
            case = LLMTestCase(input=result["question"], actual_output="", expected_output=result["expected_answer"],
                               retrieval_context=context if size is None else trimmed(context, size))
            metric = cls(model=judge, threshold=settings.EVAL_PASS_SCORE, include_reason=True, async_mode=False)
            try:
                metric.measure(case)
                row[name] = {"score": round(float(metric.score), 4), "reason": metric.reason, "context_cut_to": size}
                break
            except httpx.HTTPStatusError as e:
                row[name] = {"score": None, "reason": None, "error": f"HTTP {e.response.status_code}: {e.response.text[:300]}"}
                if e.response.status_code != 413:
                    break
            except Exception as e:  # noqa: BLE001
                row[name] = {"score": None, "reason": None, "error": f"{type(e).__name__}: {e}"[:500]}
                break
    return row


def summarise(rows: list[dict], pass_score: float) -> dict:
    out = {"questions": len(rows)}
    for name in METRICS:
        scores = [r[name]["score"] for r in rows if r[name].get("score") is not None]
        out[name] = {"scored": len(scores),
                     "mean": round(sum(scores) / len(scores), 4) if scores else None,
                     "passed": sum(1 for s in scores if s >= pass_score)}
    return out


def output_stem(path: Path, judge_kind: str) -> str:
    return path.with_suffix("").name + (".deepeval" if judge_kind == "groq" else f".deepeval-{judge_kind}")


def write_report(path: Path, data: dict, rows: list[dict], judge_name: str, pass_score: float,
                 judge_kind: str = "groq") -> tuple[Path, Path]:
    overall = summarise(rows, pass_score)
    groups: dict[str, list] = defaultdict(list)
    for r in rows:
        groups[r.get("question_type") or "not stated"].append(r)
    by_type = {k: summarise(v, pass_score) for k, v in sorted(groups.items())}
    out_json = path.with_name(output_stem(path, judge_kind) + ".json")
    out_md = path.with_name(output_stem(path, judge_kind) + ".md")
    out_json.write_text(json.dumps({"results_file": path.name, "run": data.get("run"), "judge": judge_name,
                                    "pass_score": pass_score, "at": datetime.now().isoformat(timespec="seconds"),
                                    "overall": overall, "by_question_type": by_type, "per_question": rows},
                                   ensure_ascii=False, indent=2), encoding="utf-8")

    def cell(s: dict) -> str:
        return "-" if s["mean"] is None else f"{s['mean']:.2f} ({s['passed']}/{s['scored']} pass)"

    header, rule = "| | questions | contextual recall | contextual precision |", "|---|---:|---:|---:|"
    lines = [f"# DeepEval metrics: {path.name}", "", f"Judge: `{judge_name}`. A question passes a metric at {pass_score} or above.", "",
             f"Retrieval run: {json.dumps(data.get('run'))}", "",
             "- **Contextual recall**: share of the expected answer that the retrieved chunks support.",
             "- **Contextual precision**: whether the chunks useful for the expected answer are ranked at the top.", "",
             "## Overall", "", header, rule,
             f"| all | {overall['questions']} | {cell(overall['contextual_recall'])} | {cell(overall['contextual_precision'])} |", "",
             "## By question type", "", header, rule,
             *[f"| {k} | {s['questions']} | {cell(s['contextual_recall'])} | {cell(s['contextual_precision'])} |" for k, s in by_type.items()], ""]
    cut = [r for r in rows if any(r[m].get("context_cut_to") for m in METRICS)]
    if cut:
        lines += [f"Chunks cut shorter to fit Groq's request limit ({len(cut)} questions; scores may be lower than with full text): "
                  + ", ".join(f"{r['id']} ({r['context_chars']:,} → {max(r[m].get('context_cut_to') or 0 for m in METRICS):,} chars)" for r in cut), ""]
    errors = [r for r in rows if any(r[m].get("error") for m in METRICS)]
    if errors:
        lines += [f"## Not scored ({len(errors)})", ""]
        lines += [f"- **{r['id']}**: " + "; ".join(f"{m}: {r[m]['error']}" for m in METRICS if r[m].get("error")) for r in errors]
        lines.append("")
    others = {}
    for kind in JUDGES:
        other = path.with_name(output_stem(path, kind) + "-progress.jsonl")
        if kind == judge_kind or not other.exists():
            continue
        scored = {}
        for line in other.read_text(encoding="utf-8").splitlines():
            o = json.loads(line)
            if not any(o[m].get("error") for m in METRICS):
                scored[o["id"]] = o
        if scored:
            others[kind] = scored
    if others:
        lines += ["## Compared with the other judges", "",
                  "Questions scored by this judge and the other one. r = recall, p = precision.", ""]
        for kind, scored in others.items():
            both = [r for r in rows if r["id"] in scored and r["contextual_recall"].get("score") is not None]
            if not both:
                continue
            def mean(rs, src, m):
                vals = [src(r)[m]["score"] for r in rs if src(r)[m].get("score") is not None]
                return sum(vals) / len(vals) if vals else 0.0
            lines += [f"### {judge_kind} vs {kind} ({len(both)} questions)", "",
                      f"| | {judge_kind} | {kind} |", "|---|---:|---:|",
                      *[f"| {m.replace('_', ' ')} | {mean(both, lambda r: r, m):.2f} | {mean(both, lambda r: scored[r['id']], m):.2f} |" for m in METRICS], ""]
            apart = [r for r in both for m in METRICS
                     if r[m].get("score") is not None and scored[r["id"]][m].get("score") is not None
                     and abs(r[m]["score"] - scored[r["id"]][m]["score"]) >= DISAGREE_BY]
            seen = []
            for r in apart:
                if r["id"] in seen:
                    continue
                seen.append(r["id"])
                o = scored[r["id"]]
                lines.append(f"- **{r['id']}** r {r['contextual_recall']['score']:.2f} vs {o['contextual_recall'].get('score')}, "
                             f"p {r['contextual_precision'].get('score')} vs {o['contextual_precision'].get('score')}: {r['question']}")
            lines.append("" if seen else f"No question differs by {DISAGREE_BY} or more.\n")
    low = sorted((r for r in rows if r["contextual_recall"].get("score") is not None),
                 key=lambda r: (r["contextual_recall"]["score"], r["contextual_precision"].get("score") or 0))[:20]
    lines += ["## Lowest recall (up to 20)", ""]
    for r in low:
        lines.append(f"- **{r['id']}** recall {r['contextual_recall']['score']:.2f}, precision "
                     f"{'-' if r['contextual_precision'].get('score') is None else format(r['contextual_precision']['score'], '.2f')}: "
                     f"{r['question']}  \n  {r['contextual_recall'].get('reason') or ''}")
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_json, out_md


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", line_buffering=True)
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(prog="eval/evaluate_with_deepeval.py")
    ap.add_argument("results_file", nargs="?", help="a retrieval-results-*.json file (default: the newest)")
    ap.add_argument("--only-approved", action="store_true", help='only questions whose status is "approved"')
    ap.add_argument("--limit", type=int, default=None, help="score only the first N questions")
    ap.add_argument("--judge", choices=JUDGES, default="groq", help="who judges (default: groq)")
    ap.add_argument("--workers", type=int, default=None, help="questions judged at the same time (default: settings.EVAL_WORKERS)")
    ap.add_argument("--model", default=None, help="model name (default: settings.EVAL_JUDGE_MODEL / EVAL_GEMINI_MODEL)")
    ap.add_argument("--again", action="store_true", help="ignore saved progress and score every question again")
    args = ap.parse_args()

    from database.storage.connection_settings import load_env_file
    load_env_file()

    from ingestion import settings

    path = Path(args.results_file) if args.results_file else newest_results_file()
    if not path or not path.exists():
        print("No results file in eval/results/: run eval/run_retrieval.py first.")
        return 1
    data = json.loads(path.read_text(encoding="utf-8"))
    results = data["results"]
    if args.only_approved:
        results = [r for r in results if r.get("status") == "approved"]
    if args.limit:
        results = results[:args.limit]

    if args.judge == "gemini":
        from gemini_judge import GeminiJudge as Judge
    elif args.judge == "claude":
        from claude_judge import ClaudeCodeJudge as Judge
    else:
        from groq_judge import GroqJudge as Judge
    judge = Judge(model=args.model)
    progress = path.with_name(output_stem(path, args.judge) + "-progress.jsonl")
    done: dict[str, dict] = {}
    if progress.exists() and not args.again:
        for line in progress.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row.get("judge") == judge.get_model_name() and not any(row[m].get("error") for m in METRICS):
                done[row["id"]] = row
    elif args.again and progress.exists():
        progress.unlink()

    print(f"{path.name}: {len(results)} questions, judge {judge.get_model_name()}, {len(done)} already scored")
    from concurrent.futures import ThreadPoolExecutor, as_completed

    todo = [r for r in results if r["id"] not in done]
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
            rec, pre = row["contextual_recall"].get("score"), row["contextual_precision"].get("score")
            print(f"[{n}/{len(results)}] {row['id']}: recall {rec}  precision {pre}  (judge calls so far: {judge.calls})")
    if stopped:
        print(f"The judge's usage limit for {judge.name} is reached (at {stopped}). Run again later to continue; "
              f"finished questions are kept.")
    rows = [finished[r["id"]] for r in results if r["id"] in finished]

    out_json, out_md = write_report(path, data, rows, judge.get_model_name(), settings.EVAL_PASS_SCORE, args.judge)
    overall = summarise(rows, settings.EVAL_PASS_SCORE)
    for name in METRICS:
        s = overall[name]
        print(f"  {name.replace('_', ' ')}: mean {s['mean']}  ({s['passed']}/{s['scored']} pass)")
    print(f"written {out_json.name} and {out_md.name} in {path.parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
