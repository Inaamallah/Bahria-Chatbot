"""Cut every stored page into search chunks (A7, guide §6.10) and save them in the chunk table.

Works on what the crawl already saved (the latest version of each page); it downloads nothing and
changes no page, fact or validation result. Pages whose chunks match their latest version are left
alone, so running it again after a crawl only redoes the changed pages. Personal-data pages,
duplicates, removed pages and pages with no text get no chunks (old ones are deleted).
No embeddings yet (see database/migrations/versions/0002_chunk_table.py).

It ends with the context check: every chunk in the table must make sense on its own (what it is,
which campus, from which page). The check counts the chunks that still lack something and lists
them in reports/chunk-check-<date>.md, so nobody has to find them by reading chunks.

    python -m ingestion chunk                  every page that changed since it was last chunked
    python -m ingestion chunk --again          every page, even if up to date (after a chunking rule change)
    python -m ingestion chunk --page page:3172 --page faculty:index
    python -m ingestion chunk --check          only the context check, on the chunks already stored
"""
from __future__ import annotations

import argparse
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Optional


def page_meta(p: dict) -> dict:
    """The page's labels, copied onto each of its chunks."""
    cl = p["classification"] or {}
    when = p["fetched_at"] or p["last_checked"]
    return {"source_key": p["key"], "page_version": p["version"], "url": p["url"],
            "title": (p["extracted_document"] or {}).get("title") or p["page_title"], "page_type": p["page_type"],
            "terms": cl.get("terms") or [], "term_status": cl.get("term_status"), "ocr": bool(p["ocr"]),
            "language": p["language"], "last_checked": when.isoformat() if when else None,
            "content_hash": p["content_hash"]}


def why_no_chunks(p: dict) -> Optional[str]:
    if p["status"] == "removed":
        return "page removed"
    if p["pii_blocked"]:
        return "personal data"
    if p["duplicate_of"]:
        return "duplicate of another page"
    if not (p["extracted_document"] or {}).get("blocks"):
        return "no text"
    return None


def context_check(db, out_root: str = "reports") -> Path:
    """Count the stored chunks that do not make sense on their own, print the score and write the
    full list. A chunk's gaps were found when it was cut (`chunking.find_gaps`)."""
    from ingestion import settings
    from ingestion.facts.parsing_steps import aliases
    total = db.one("SELECT count(*) AS n, count(*) FILTER (WHERE jsonb_array_length(meta->'gaps') = 0) AS fine, "
                   "  count(*) FILTER (WHERE meta->'gaps' IS NULL) AS unchecked, "
                   "  count(*) FILTER (WHERE meta->>'campus' IS NOT NULL) AS with_campus, "
                   "  count(*) FILTER (WHERE jsonb_typeof(meta->'campuses') = 'array') AS several FROM chunk")
    gaps = db.q("SELECT g AS gap, count(*) AS n, count(DISTINCT page_key) AS pages FROM chunk, "
                "jsonb_array_elements_text(meta->'gaps') g GROUP BY 1 ORDER BY 2 DESC")
    sources = db.q("SELECT coalesce(meta->>'campus_source', 'not looked for') AS source, count(*) AS n "
                   "FROM chunk GROUP BY 1 ORDER BY 2 DESC")
    campuses = db.q("SELECT meta->>'campus' AS campus, count(*) AS n FROM chunk WHERE meta->>'campus' IS NOT NULL "
                    "GROUP BY 1 ORDER BY 2 DESC")
    parts = db.one("SELECT count(*) AS later, count(*) FILTER (WHERE jsonb_typeof(meta->'table_titles_repeated') = 'array') "
                   "  AS repeated FROM chunk WHERE (meta->>'part')::int > 1")
    names = aliases().get("campus_names", {})
    n, need = total["n"], total["n"] - total["fine"] - total["unchecked"]
    no_campus = n - total["with_campus"] - total["several"]
    lines = ["# Chunk context check", "",
             f"Checked {datetime.now(settings.TZ):%d %b %Y %H:%M}. Every chunk must make sense with its neighbours taken away:"
             " what it is, which campus, from which page.", "",
             f"**{total['fine']:,} of {n:,} chunks are self-contained; {need:,} need a look.**", ""]
    if total["unchecked"]:
        lines += [f"{total['unchecked']:,} chunk(s) were cut before this check existed: run `chunk --again`.", ""]
    lines += ["## What is missing", "", "| What the chunk lacks | Chunks | Pages |", "|---|---|---|"]
    lines += [f"| {g['gap']} | {g['n']:,} | {g['pages']:,} |" for g in gaps] or ["| nothing | 0 | 0 |"]
    lines += ["", "## Campus", "",
              f"{total['with_campus']:,} chunks have one campus; {total['several']:,} name several campuses; "
              f"{no_campus:,} are for the whole university or do not say (not counted as missing: most pages are for "
              "every campus).", "", "| Where the campus was found | Chunks |", "|---|---|"]
    lines += [f"| {s['source']} | {s['n']:,} |" for s in sources]
    lines += ["", "| Campus | Chunks |", "|---|---|"] + [f"| {names.get(c['campus'], c['campus'])} | {c['n']:,} |" for c in campuses]
    lines += ["", "## Later parts", "",
              f"{parts['later']:,} chunks are part 2 or later of something that was split; {parts['repeated']:,} of them "
              "carry their table's title lines again. The others are text under a heading (the heading is in their "
              "first line) or rows of a table that has no title lines."]
    for g in gaps:
        rows = db.q("SELECT chunk_id, breadcrumb, meta->>'url' AS url FROM chunk WHERE meta->'gaps' ? %s "
                    "ORDER BY page_key, position", (g["gap"],))
        lines += ["", f"## {g['gap']} ({g['n']:,})", ""] + [
            f"- `{r['chunk_id']}` {r['breadcrumb'][:90]}: {r['url']}" for r in rows]
    out = Path(out_root) / f"chunk-check-{datetime.now(settings.TZ):%Y-%m-%d}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"context check: {total['fine']:,} of {n:,} chunks are self-contained; {need:,} need a look")
    if total["unchecked"]:
        print(f"  {total['unchecked']:,} chunk(s) were cut before this check existed: run chunk --again")
    for g in gaps:
        print(f"  {g['gap']}: {g['n']:,} chunk(s) on {g['pages']:,} page(s)")
    print(f"  campus: {total['with_campus']:,} chunks have one, {total['several']:,} name several, "
          f"{no_campus:,} whole university or not stated")
    print(f"  full list: {out}")
    return out


def main(argv: Optional[list[str]] = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(prog="python -m ingestion chunk")
    ap.add_argument("--page", action="append", help="chunk only this page key (repeatable)")
    ap.add_argument("--again", action="store_true", help="chunk pages again even if their chunks are up to date")
    ap.add_argument("--check", action="store_true", help="only run the context check on the stored chunks")
    args = ap.parse_args(argv)
    from database.storage.postgres_database import PostgresDatabase
    from ingestion.chunk.chunker import make_chunks

    db = PostgresDatabase()
    if args.check:
        context_check(db)
        return 0
    links = db.links_to_pages()
    done, skipped, up_to_date = Counter(), Counter(), 0
    recipes, sizes, small, notes_seen = Counter(), [], [], Counter()
    for p in db.pages_to_chunk(args.page):
        reason = why_no_chunks(p)
        if reason:
            if p["chunked_version"] is not None:
                db.replace_chunks(p["key"], p["version"], [])
            skipped[reason] += 1
            continue
        if p["chunked_version"] == p["version"] and not args.again:
            up_to_date += 1
            continue
        parse = p["parse_summary"]
        if parse and parse.get("parser") == "fees":
            parse = {**parse, "facts": db.facts_for_sentences(p["key"], p["version"])}
        chunks, notes = make_chunks(p["extracted_document"], page_meta(p), parse, p["pii_blocked"], links.get(p["key"]))
        db.replace_chunks(p["key"], p["version"], chunks)
        done["pages"] += 1
        done["chunks"] += len(chunks)
        for c in chunks:
            recipes[c["meta"]["recipe"]] += 1
            sizes.append(c["body_words"])
            if c["kind"] == "text" and c["body_words"] < 30:
                small.append(f"{c['chunk_id']} ({c['body_words']} words): {c['breadcrumb'][:80]}")
        for n in notes:
            notes_seen[n.split(":")[0] if n.startswith("table ") else n.split(" ", 1)[-1] if n[0].isdigit() else n] += 1

    print(f"chunked {done['pages']:,} page(s) into {done['chunks']:,} chunk(s)"
          + (f"; {up_to_date:,} already up to date" if up_to_date else ""))
    if skipped:
        print("no chunks: " + ", ".join(f"{n} {why}" for why, n in skipped.most_common()))
    if sizes:
        print(f"chunk size (words): smallest {min(sizes)}, median {statistics.median(sizes):g}, largest {max(sizes)}")
        print("how they were cut: " + ", ".join(f"{r} {n:,}" for r, n in recipes.most_common()))
    if small:
        print(f"{len(small)} text chunk(s) under 30 words (a tiny section on its own; check they make sense):")
        for s in small[:15]:
            print(f"  {s}")
    total = db.one("SELECT count(*) AS n, count(DISTINCT page_key) AS pages FROM chunk")
    print(f"chunk table now: {total['n']:,} chunks from {total['pages']:,} pages")
    context_check(db)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
