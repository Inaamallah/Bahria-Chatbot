"""Build a golden dataset for checking retrieval later. Reads the chunk table only; never writes to it.

Two steps, run from backend/:

    .venv\\Scripts\\python scripts\\build_golden_dataset.py sample
        picks the chunks (fixed seed) -> golden_dataset/sampled_chunks.json

    (write golden_dataset/questions.json: one question per sampled chunk, or a skip reason)

    .venv\\Scripts\\python scripts\\build_golden_dataset.py build
        adds near-duplicate chunk IDs -> golden_dataset/retrieval-golden-dataset.json
                                       -> golden_dataset/retrieval-golden-dataset.md

questions.json looks like:
    {"<chunk_id>": {"question": "...", "expected_answer": "...", "question_type": "factual"}}
    {"<chunk_id>": {"skipped": "reason"}}

No retrieval is run and nothing is scored here.
"""
from __future__ import annotations

import json
import math
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text  # noqa: E402

from database.storage.connection_settings import sqlalchemy_url  # noqa: E402

# ---- settings -------------------------------------------------------------------------------
SAMPLE_SIZE = 100
RANDOM_SEED = 20261015
OUTPUT_FOLDER = Path("golden_dataset")

MIN_BODY_WORDS = 40            # shorter chunks are mostly headings or labels
MIN_LETTER_SHARE = 0.55        # letters among non-space characters (tables of numbers, codes)
MIN_UNIQUE_WORD_SHARE = 0.25   # lower means the same words repeated (menus, boilerplate)
MAX_SHORT_LINE_SHARE = 0.7     # lines of 1-3 words (tables of contents, link lists)

NEAR_DUPLICATE_CANDIDATES = 25        # nearest chunks by embedding to check per sampled chunk
NEAR_DUPLICATE_MIN_COSINE = 0.93      # and
NEAR_DUPLICATE_MIN_OVERLAP = 0.8      # share of 3-word phrases in common (Jaccard); parts of one calendar overlap ~0.75
SAME_TEXT_MIN_OVERLAP = 0.85          # this much overlap counts whatever the cosine is

QUESTION_TYPES = ("factual", "how-to", "yes/no", "reasoning")
# ----------------------------------------------------------------------------------------------

SAMPLED_FILE = OUTPUT_FOLDER / "sampled_chunks.json"
QUESTIONS_FILE = OUTPUT_FOLDER / "questions.json"
GOLDEN_FILE = OUTPUT_FOLDER / "retrieval-golden-dataset.json"
REVIEW_FILE = OUTPUT_FOLDER / "retrieval-golden-dataset.md"
PREVIEW_FILE = OUTPUT_FOLDER / "chunks-preview.md"

CHUNK_COLUMNS = ("chunk_id, page_key, page_version, position, kind, recipe, breadcrumb, text, "
                 "body_words, blocks, meta, embedded_model, created_at, embedded_at")


def connect():
    engine = create_engine(sqlalchemy_url())
    connection = engine.connect()
    connection.execute(text("SET TRANSACTION READ ONLY"))
    return connection


def junk_reason(row) -> str | None:
    """Why a chunk is too thin to ask about, or None when it is fine."""
    body = row["text"]
    if (row["body_words"] or 0) < MIN_BODY_WORDS:
        return "too short"
    visible = re.sub(r"\s", "", body)
    if not visible or sum(ch.isalpha() for ch in visible) / len(visible) < MIN_LETTER_SHARE:
        return "mostly numbers or symbols"
    words = re.findall(r"\w+", body.lower())
    if len(set(words)) / max(len(words), 1) < MIN_UNIQUE_WORD_SHARE:
        return "repeated boilerplate"
    lines = [line for line in body.splitlines() if line.strip()]
    if lines and sum(len(line.split()) <= 3 for line in lines) / len(lines) > MAX_SHORT_LINE_SHARE:
        return "list of short lines (contents or links)"
    if re.search(r"table of contents|\.{5,}\s*\d+", body, re.I):
        return "table of contents"
    return None


def quotas(counts: dict[str, int], total: int) -> dict[str, int]:
    """Spread the sample over page types by the square root of their size, at least 1 each."""
    weights = {key: math.sqrt(n) for key, n in counts.items()}
    scale = total / sum(weights.values())
    share = {key: max(1, round(w * scale)) for key, w in weights.items()}
    order = sorted(share, key=lambda key: -weights[key])
    while sum(share.values()) > total:
        for key in order:
            if share[key] > 1 and sum(share.values()) > total:
                share[key] -= 1
    while sum(share.values()) < total:
        for key in order:
            if sum(share.values()) < total:
                share[key] += 1
    return share


def sample() -> None:
    if QUESTIONS_FILE.exists():
        sys.exit(f"{QUESTIONS_FILE} already exists; a new sample would not match it. Move it away first.")
    with connect() as db:
        rows = [dict(r) for r in db.execute(text(f"SELECT {CHUNK_COLUMNS} FROM chunk ORDER BY chunk_id")).mappings()]
    rng = random.Random(RANDOM_SEED)
    rng.shuffle(rows)

    by_type: dict[str, list] = defaultdict(list)
    for row in rows:
        by_type[(row["meta"] or {}).get("page_type") or "unknown"].append(row)
    share = quotas({key: len(group) for key, group in by_type.items()}, SAMPLE_SIZE)

    chosen, used_pages, passed_over = [], set(), defaultdict(int)
    for page_type in sorted(by_type):
        taken = 0
        for row in by_type[page_type]:
            if taken == share[page_type]:
                break
            if row["page_key"] in used_pages:
                continue
            reason = junk_reason(row)
            if reason:
                passed_over[reason] += 1
                continue
            chosen.append(row)
            used_pages.add(row["page_key"])
            taken += 1

    chosen.sort(key=lambda row: row["chunk_id"])
    OUTPUT_FOLDER.mkdir(exist_ok=True)
    SAMPLED_FILE.write_text(json.dumps({
        "settings": {"sample_size": SAMPLE_SIZE, "random_seed": RANDOM_SEED,
                     "per_page_type": share, "chunks_in_table": len(rows),
                     "passed_over_as_thin": dict(passed_over)},
        "chunks": chosen,
    }, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"sampled {len(chosen)} chunks from {len(rows)} -> {SAMPLED_FILE}")
    print("per page type:", share)
    print("passed over as thin:", dict(passed_over))


def phrases(body: str) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", body.lower())
    return {tuple(words[i:i + 3]) for i in range(len(words) - 2)}


def overlap(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def near_duplicates(db, chunk_id: str, body: str) -> list[dict]:
    rows = db.execute(text(
        "SELECT chunk_id, text, 1 - (embedding <=> (SELECT embedding FROM chunk WHERE chunk_id = :id)) AS cosine "
        "FROM chunk WHERE chunk_id <> :id AND embedding IS NOT NULL "
        "ORDER BY embedding <=> (SELECT embedding FROM chunk WHERE chunk_id = :id) LIMIT :n"),
        {"id": chunk_id, "n": NEAR_DUPLICATE_CANDIDATES}).mappings()
    own = phrases(body)
    found = []
    for row in rows:
        shared = overlap(own, phrases(row["text"]))
        if shared >= SAME_TEXT_MIN_OVERLAP or (row["cosine"] >= NEAR_DUPLICATE_MIN_COSINE
                                               and shared >= NEAR_DUPLICATE_MIN_OVERLAP):
            found.append({"chunk_id": row["chunk_id"], "cosine": round(row["cosine"], 3),
                          "text_overlap": round(shared, 2)})
    return found


def source_name(chunk) -> str:
    meta = chunk["meta"] or {}
    return meta.get("title") or meta.get("url") or chunk["page_key"]


def build() -> None:
    chunks = json.loads(SAMPLED_FILE.read_text(encoding="utf-8"))["chunks"]
    questions = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    missing = [c["chunk_id"] for c in chunks if c["chunk_id"] not in questions]
    if missing:
        sys.exit(f"questions.json has nothing for {len(missing)} chunks, e.g. {missing[:3]}")

    entries, skipped, duplicates = [], [], {}
    with connect() as db:
        for chunk in chunks:
            item = questions[chunk["chunk_id"]]
            if "skipped" in item:
                skipped.append((chunk, item["skipped"]))
                continue
            if item["question_type"] not in QUESTION_TYPES:
                sys.exit(f"{chunk['chunk_id']}: unknown question_type {item['question_type']!r}")
            duplicates[chunk["chunk_id"]] = near_duplicates(db, chunk["chunk_id"], chunk["text"])
            entries.append({
                "id": f"q_{len(entries) + 1:03d}",
                "question": item["question"],
                "expected_answer": item["expected_answer"],
                "correct_chunk_id": chunk["chunk_id"],
                "also_acceptable_ids": [d["chunk_id"] for d in duplicates[chunk["chunk_id"]]],
                "source": source_name(chunk),
                "question_type": item["question_type"],
                "chunk_text": chunk["text"],
                "status": "needs_review",
            })

    GOLDEN_FILE.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    write_review(chunks, entries, skipped, duplicates)
    write_preview(chunks, entries)
    kinds = defaultdict(int)
    for entry in entries:
        kinds[entry["question_type"]] += 1
    print(f"{len(chunks)} chunks, {len(entries)} questions, {len(skipped)} skipped -> {GOLDEN_FILE}")
    print("question types:", dict(kinds))
    print("with near-duplicates:", sum(bool(d) for d in duplicates.values()))
    for chunk, reason in skipped:
        print(f"  skipped {chunk['chunk_id']}: {reason}")


def write_review(chunks, entries, skipped, duplicates) -> None:
    by_chunk = {entry["correct_chunk_id"]: entry for entry in entries}
    lines = ["# Golden dataset: chunks to review", "",
             f"{len(chunks)} chunks sampled (seed {RANDOM_SEED}), {len(entries)} questions, {len(skipped)} skipped.",
             "", "For each one, check: does the chunk really answer the question, is the expected answer right, "
             "and would a real student ask it this way? Then set `status` in retrieval-golden-dataset.json "
             "(for example `approved` or `rejected`).", "", "## Contents", ""]
    for number, chunk in enumerate(chunks, 1):
        entry = by_chunk.get(chunk["chunk_id"])
        label = entry["id"] if entry else "skipped"
        lines.append(f"{number}. [{label}] `{chunk['chunk_id']}`: {source_name(chunk)}")
    lines.append("")
    for number, chunk in enumerate(chunks, 1):
        meta = chunk["meta"] or {}
        entry = by_chunk.get(chunk["chunk_id"])
        lines += ["---", "", f"## {number}. {entry['id'] if entry else 'Skipped'}: `{chunk['chunk_id']}`", ""]
        lines.append(f"- **Source:** {source_name(chunk)} ({meta.get('page_type')}, {chunk['recipe']})")
        if meta.get("url"):
            lines.append(f"- **URL:** {meta['url']}")
        if meta.get("campus"):
            lines.append(f"- **Campus:** {meta['campus']}")
        if entry:
            lines += [f"- **Question ({entry['question_type']}):** {entry['question']}",
                      f"- **Expected answer:** {entry['expected_answer']}"]
            dups = duplicates[chunk["chunk_id"]]
            lines.append("- **Also acceptable:** " + (", ".join(
                f"`{d['chunk_id']}` (cosine {d['cosine']}, overlap {d['text_overlap']})" for d in dups) or "none"))
        else:
            reason = next(r for c, r in skipped if c is chunk)
            lines.append(f"- **Skipped because:** {reason}")
        lines += ["", "<details><summary>Chunk text</summary>", "", "```text", chunk["text"], "```", "",
                  "</details>", ""]
    REVIEW_FILE.write_text("\n".join(lines), encoding="utf-8")


def write_preview(chunks, entries) -> None:
    """Every sampled chunk in full, with its chunk ID and the question asked about it."""
    by_chunk = {entry["correct_chunk_id"]: entry for entry in entries}
    lines = ["# Sampled chunks: full text", ""]
    for number, chunk in enumerate(chunks, 1):
        entry = by_chunk.get(chunk["chunk_id"])
        lines += ["---", "", f"## Chunk {number}", "",
                  f"- **Chunk ID:** `{chunk['chunk_id']}`",
                  f"- **Question ID:** {entry['id'] if entry else 'none (skipped)'}"]
        if entry:
            lines.append(f"- **Question:** {entry['question']}")
        lines += ["", "```text", chunk["text"], "```", ""]
    PREVIEW_FILE.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    steps = {"sample": sample, "build": build}
    if len(sys.argv) != 2 or sys.argv[1] not in steps:
        sys.exit(__doc__)
    steps[sys.argv[1]]()
