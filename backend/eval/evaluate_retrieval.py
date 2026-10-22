"""Score a retrieval results file (from eval/run_retrieval.py): Hit@5, Hit@8, MRR and the list of misses.

Run from backend/:

    .venv\\Scripts\\python eval\\evaluate_retrieval.py                      newest file in eval/results/
    .venv\\Scripts\\python eval\\evaluate_retrieval.py <results.json>
    .venv\\Scripts\\python eval\\evaluate_retrieval.py --only-approved      only questions whose status is "approved"

A question counts as found when its correct_chunk_id, or one of its also_acceptable_ids, is among
the retrieved chunks. Writes eval/results/<results name>.metrics.json and .metrics.md next to it.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"
HIT_AT = (5, 8)


def correct_rank(result: dict) -> int | None:
    """Rank (1 = best) of the first acceptable chunk, or None when none was retrieved."""
    wanted = {result["correct_chunk_id"], *result.get("also_acceptable_ids", [])}
    for hit in result["retrieved"]:
        if hit["chunk_id"] in wanted:
            return hit["rank"]
    return None


def scores(ranks: list[int | None]) -> dict:
    n = len(ranks)
    if not n:
        return {"questions": 0}
    out = {"questions": n}
    for k in HIT_AT:
        out[f"hit@{k}"] = round(sum(1 for r in ranks if r is not None and r <= k) / n, 4)
    out["mrr"] = round(sum(1 / r for r in ranks if r is not None) / n, 4)
    return out


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(prog="eval/evaluate_retrieval.py")
    ap.add_argument("results_file", nargs="?", help="a retrieval-results-*.json file (default: the newest)")
    ap.add_argument("--only-approved", action="store_true", help='only questions whose status is "approved"')
    args = ap.parse_args()

    if args.results_file:
        path = Path(args.results_file)
    else:
        files = sorted(RESULTS.glob("retrieval-results-*.json"))
        files = [f for f in files if not f.name.endswith(".metrics.json")]
        if not files:
            print("No results file in eval/results/: run eval/run_retrieval.py first.")
            return 1
        path = files[-1]
    data = json.loads(path.read_text(encoding="utf-8"))
    results = data["results"]
    if args.only_approved:
        results = [r for r in results if r.get("status") == "approved"]

    for r in results:
        r["_rank"] = correct_rank(r)

    groups: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for r in results:
        u = r["understood"]
        groups["question_type"][r.get("question_type") or "not stated"].append(r["_rank"])
        groups["campus"]["campus detected" if u.get("campus") else "no campus"].append(r["_rank"])
        groups["ai_rewrite"]["worked" if u.get("model") else "not used"].append(r["_rank"])

    overall = scores([r["_rank"] for r in results])
    by_group = {g: {name: scores(ranks) for name, ranks in sorted(v.items())} for g, v in groups.items()}
    misses = [{"id": r["id"], "question": r["question"], "searched_as": r["understood"]["english_question"],
               "campus": r["understood"].get("campus"), "correct_chunk_id": r["correct_chunk_id"],
               "retrieved": [h["chunk_id"] for h in r["retrieved"]]}
              for r in results if r["_rank"] is None]
    per_question = [{"id": r["id"], "rank": r["_rank"]} for r in results]

    stem = path.with_suffix("")
    stem.with_name(stem.name + ".metrics.json").write_text(json.dumps(
        {"results_file": path.name, "run": data.get("run"), "only_approved": args.only_approved,
         "overall": overall, "by_group": by_group, "per_question": per_question, "misses": misses},
        ensure_ascii=False, indent=2), encoding="utf-8")

    header = "| | questions | " + " | ".join(f"Hit@{k}" for k in HIT_AT) + " | MRR |"
    rule = "|---|---:|" + "---:|" * (len(HIT_AT) + 1)

    def row(name: str, s: dict) -> str:
        return f"| {name} | {s['questions']} | " + " | ".join(f"{s[f'hit@{k}']:.2f}" for k in HIT_AT) + f" | {s['mrr']:.2f} |"

    lines = [f"# Retrieval metrics: {path.name}", "",
             f"Run settings: {json.dumps(data.get('run'))}", "",
             "A question is found when its correct chunk (or an acceptable one) is retrieved.", "",
             "## Overall", "", header, rule, row("all", overall), ""]
    for g, v in by_group.items():
        lines += [f"## By {g.replace('_', ' ')}", "", header, rule, *[row(n, s) for n, s in v.items()], ""]
    lines += [f"## Misses ({len(misses)})", ""]
    for m in misses:
        lines.append(f"- **{m['id']}** {m['question']}  \n  searched as: {m['searched_as']} (campus: {m['campus'] or '-'})  \n"
                     f"  wanted `{m['correct_chunk_id']}`, got: " + ", ".join(f"`{c}`" for c in m["retrieved"][:3]) + ", …")
    report = "\n".join(lines) + "\n"
    stem.with_name(stem.name + ".metrics.md").write_text(report, encoding="utf-8")

    print(f"{path.name}: {overall['questions']} questions")
    print("  " + "   ".join(f"Hit@{k} {overall[f'hit@{k}']:.2f}" for k in HIT_AT) + f"   MRR {overall['mrr']:.2f}")
    print(f"  misses: {len(misses)}")
    print(f"written {stem.name}.metrics.json and .metrics.md in {path.parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
