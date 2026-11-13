"""Build a golden dataset for checking the answer generator. Reads the chunk table only; never writes to it.

Each entry is a question plus the full text of every chunk that answers it (the golden context), so the
generator can be scored on its own, with retrieval taken out. Run from backend/:

    .venv\\Scripts\\python scripts\\build_generator_golden_dataset.py pick
        picks the questions from the retrieval golden dataset (fixed seed, spread by question type)
        -> golden_dataset/generator-golden-dataset.json (golden_context empty, status needs_review)

    .venv\\Scripts\\python scripts\\build_generator_golden_dataset.py add <id> <chunk_id> [<chunk_id> ...]
        sets the golden context of one entry to the text of these chunks, copied from the chunk table

    .venv\\Scripts\\python scripts\\build_generator_golden_dataset.py approve <id>
        sets the status of one entry to approved, after the human check

Every step rewrites golden_dataset/generator-golden-dataset.md from the JSON.
"""
from __future__ import annotations

import json
import math
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text  # noqa: E402

from database.storage.connection_settings import sqlalchemy_url  # noqa: E402

# ---- settings -------------------------------------------------------------------------------
QUESTION_COUNT = 20
RANDOM_SEED = 20261103
OUTPUT_FOLDER = Path("golden_dataset")
# ----------------------------------------------------------------------------------------------

RETRIEVAL_FILE = OUTPUT_FOLDER / "retrieval-golden-dataset.json"
GENERATOR_FILE = OUTPUT_FOLDER / "generator-golden-dataset.json"
REVIEW_FILE = OUTPUT_FOLDER / "generator-golden-dataset.md"


def quotas(counts: dict[str, int], total: int) -> dict[str, int]:
    """Spread the questions over question types in proportion to their size (largest remainder)."""
    exact = {key: n * total / sum(counts.values()) for key, n in counts.items()}
    share = {key: math.floor(value) for key, value in exact.items()}
    for key in sorted(exact, key=lambda key: share[key] - exact[key])[:total - sum(share.values())]:
        share[key] += 1
    return share


def load() -> list[dict]:
    return json.loads(GENERATOR_FILE.read_text(encoding="utf-8"))


def save(entries: list[dict]) -> None:
    GENERATOR_FILE.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_review(entries)


def find(entries: list[dict], entry_id: str) -> dict:
    for entry in entries:
        if entry["id"] == entry_id:
            return entry
    sys.exit(f"No entry {entry_id} in {GENERATOR_FILE}")


def pick() -> None:
    if GENERATOR_FILE.exists():
        sys.exit(f"{GENERATOR_FILE} already exists; delete it first to pick again.")
    questions = json.loads(RETRIEVAL_FILE.read_text(encoding="utf-8"))
    by_type: dict[str, list[dict]] = {}
    for question in questions:
        by_type.setdefault(question["question_type"], []).append(question)
    share = quotas({key: len(group) for key, group in by_type.items()}, QUESTION_COUNT)
    rng = random.Random(RANDOM_SEED)
    picked = [q for key in sorted(by_type) for q in rng.sample(by_type[key], share[key])]
    picked.sort(key=lambda q: q["id"])
    entries = [{"id": f"g_{number:03d}", "question": q["question"], "question_type": q["question_type"],
                "golden_context": [], "status": "needs_review"}
               for number, q in enumerate(picked, 1)]
    save(entries)
    print(f"{len(entries)} questions -> {GENERATOR_FILE}  ({dict(Counter(e['question_type'] for e in entries))})")
    for entry, q in zip(entries, picked):
        print(f"{entry['id']}  [{q['id']}, {entry['question_type']}]  {entry['question']}")


def add(entry_id: str, chunk_ids: list[str]) -> None:
    entries = load()
    entry = find(entries, entry_id)
    engine = create_engine(sqlalchemy_url())
    with engine.connect() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        rows = dict(db.execute(text("SELECT chunk_id, text FROM chunk WHERE chunk_id = ANY(:ids)"),
                               {"ids": chunk_ids}).all())
    missing = [chunk_id for chunk_id in chunk_ids if chunk_id not in rows]
    if missing:
        sys.exit(f"Not in the chunk table: {', '.join(missing)}")
    entry["golden_context"] = [rows[chunk_id] for chunk_id in chunk_ids]
    entry["status"] = "needs_review"
    save(entries)
    print(f"{entry_id}: {len(chunk_ids)} chunks in the golden context")


def approve(entry_id: str) -> None:
    entries = load()
    find(entries, entry_id)["status"] = "approved"
    save(entries)
    print(f"{entry_id}: approved")


def write_review(entries: list[dict]) -> None:
    approved = sum(entry["status"] == "approved" for entry in entries)
    lines = ["# Generator golden dataset", "",
             f"{len(entries)} questions, {approved} approved. Each lists the full text of every chunk "
             "that answers it.", ""]
    for entry in entries:
        lines += ["---", "", f"## {entry['id']} ({entry['question_type']}): {entry['status']}", "",
                  f"**Question:** {entry['question']}", "", "**Golden context:**", ""]
        if not entry["golden_context"]:
            lines += ["_not filled in yet_", ""]
        for number, chunk_text in enumerate(entry["golden_context"], 1):
            lines += [f"**Chunk {number}**", "", "```text", chunk_text, "```", ""]
    REVIEW_FILE.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "pick":
        pick()
    elif len(sys.argv) >= 4 and sys.argv[1] == "add":
        add(sys.argv[2], sys.argv[3:])
    elif len(sys.argv) == 3 and sys.argv[1] == "approve":
        approve(sys.argv[2])
    else:
        sys.exit(__doc__)
