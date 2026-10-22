"""Apply a changed classifier rule to the pages already stored (A4 again, no download).

Runs the classifier on each page's stored extracted document. Where the page type comes out
different, the latest version is updated in place: page type, classification, parser note and
validation. It only handles the safe case, a page that has NO fact rows and whose new type has no
parser (for example a teacher's profile that was filed as the faculty directory). A change that
would add or remove fact rows is listed and left alone: re-crawl that page instead
(`crawl --url <link>`). Chunks keep their text; only their page_type label is updated.

    python -m ingestion reclassify              show what would change (changes nothing)
    python -m ingestion reclassify --apply      make the changes
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from typing import Optional


def main(argv: Optional[list[str]] = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(prog="python -m ingestion reclassify")
    ap.add_argument("--apply", action="store_true", help="make the changes (default: only show them)")
    args = ap.parse_args(argv)
    from psycopg.types.json import Jsonb
    from database.storage.postgres_database import FACT_TABLE_COLUMNS, PostgresDatabase
    from ingestion import settings
    from dataclasses import asdict
    from ingestion.facts import NOT_BUILT, run_parser
    from ingestion.classify.classify_page import classify
    from ingestion.facts.validation_checks import validate

    db = PostgresDatabase()
    with_facts = set()
    for t in FACT_TABLE_COLUMNS:
        with_facts |= {(r["page_key"], r["page_version"]) for r in db.q(f"SELECT DISTINCT page_key, page_version FROM {t}")}
    pages = db.q("SELECT p.key, p.pii_blocked, p.duplicate_of, v.version, v.page_type, v.title, v.final_url, v.requested_url, "
                 "  v.content_type, v.fetched_at, v.extracted_document, v.extraction_method, v.ocr, v.warnings "
                 "FROM page p JOIN page_version v ON v.page_key = p.key AND v.is_latest "
                 "WHERE NOT p.pii_blocked AND p.duplicate_of IS NULL AND v.extracted_document IS NOT NULL "
                 "  AND v.page_type IS DISTINCT FROM 'image' ORDER BY p.key")
    changes, left_alone = Counter(), []
    for p in pages:
        doc = p["extracted_document"]
        url = p["final_url"] or p["requested_url"] or ""
        today = (p["fetched_at"].astimezone(settings.TZ) if p["fetched_at"] else None)
        if today is None:
            continue
        cl = classify(doc.get("title"), doc.get("blocks") or [], url, today.date(), p["content_type"] or "text/html")
        if cl.page_type == p["page_type"]:
            continue
        move = f"{p['page_type']} -> {cl.page_type}"
        terms = [t["term"] for t in cl.terms]
        parse, note = (None, "pii_blocked") if cl.pii_blocked else run_parser(cl.page_type, doc, p["key"], terms, today.date())
        if (p["key"], p["version"]) in with_facts or parse is not None or cl.pii_blocked:
            left_alone.append(f"{p['key']}: {move} (fact rows or personal data involved; re-crawl it)")
            continue
        changes[move] += 1
        if not args.apply:
            continue
        v = validate(key=p["key"], page_type=cl.page_type, extraction_method=p["extraction_method"] or "",
                     warnings=list(p["warnings"] or []), ocr=bool(p["ocr"]), pii_blocked=False, pii_reasons=[],
                     terms=terms, parse=None, previous=None, others={}, table_headers={}, fingerprint_changed=None)
        summary = asdict(cl)
        with db.conn.transaction():
            db.q("UPDATE page_version SET page_type = %s, classification = %s, parse_summary = NULL, parser_note = %s, "
                 "  validation = %s, validation_outcome = %s WHERE page_key = %s AND version = %s",
                 (cl.page_type, Jsonb(summary), note or NOT_BUILT.get(cl.page_type), Jsonb(v.dump()), v.page_outcome,
                  p["key"], p["version"]))
            db.q("UPDATE page SET page_type = %s WHERE key = %s", (cl.page_type, p["key"]))
            db.q("UPDATE chunk SET meta = jsonb_set(meta, '{page_type}', to_jsonb(%s::text)) WHERE page_key = %s",
                 (cl.page_type, p["key"]))

    verb = "changed" if args.apply else "would change"
    if not changes:
        print("Every stored page already has the type the classifier gives it.")
    for move, n in changes.most_common():
        print(f"{verb}: {n:,} page(s) {move}")
    if left_alone:
        print(f"left alone ({len(left_alone)}):")
        for line in left_alone[:20]:
            print(f"  {line}")
    if changes and not args.apply:
        print("Nothing was changed. Run again with --apply to make these changes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
