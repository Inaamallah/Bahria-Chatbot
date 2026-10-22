"""Read stored pages again after an extraction rule changed (A3-A6 again, nothing is downloaded).

Each page's saved file is taken from MinIO and sent through the same pipeline and the same saving
code as a crawl (lane `re-read`). A page whose extracted content comes out different gets a new
version, with its facts, validation and links; the old version stays as history. A page that comes
out the same is left alone. Links are recorded but nothing is queued or fetched: a picture that
was never downloaded is reported as `not_in_storage` and gets read at the next real crawl.

Because a re-read is not a visit to the website, each page keeps the "last checked" time and the
sweep it was last seen in. Run `chunk` afterwards to refresh the chunks of the changed pages.

    python -m ingestion reread                       web pages the backup reader read (fallback)
    python -m ingestion reread --all-web-pages       every stored web page
    python -m ingestion reread --page page:4581 --page page:5524
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Optional


def main(argv: Optional[list[str]] = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(prog="python -m ingestion reread")
    ap.add_argument("--page", action="append", help="re-read only this page key (repeatable)")
    ap.add_argument("--all-web-pages", action="store_true", help="every stored web page, not only the fallback ones")
    args = ap.parse_args(argv)

    from database.storage.connection_settings import load_env_file
    load_env_file()
    from database.storage.minio_file_store import MinioFileStore
    from database.storage.postgres_database import PostgresDatabase
    from database.storage.redis_queue import RedisCrawlQueue, RedisState, connect
    from ingestion.crawl.full_crawl import CrawlOptions, FullCrawl
    from ingestion.crawl.stored_page_fetcher import StoredPageFetcher
    from ingestion.commands.crawl import RunLog

    db, files, client = PostgresDatabase(), MinioFileStore(), connect()
    where = ["v.content_type ILIKE 'text/html%%'", "coalesce(v.rendered_location, v.raw_location) IS NOT NULL",
             "p.status <> 'removed'"]
    params: list = []
    if args.page:
        where.append("p.key = ANY(%s)")
        params.append(args.page)
    elif not args.all_web_pages:
        where.append("v.extraction_method LIKE 'fallback%%'")
    pages = db.q("SELECT p.key, p.depth, p.last_checked, p.last_seen_in_sweep, v.version, "
                 "  coalesce(v.requested_url, v.final_url) AS url "
                 "FROM page p JOIN page_version v ON v.page_key = p.key AND v.is_latest "
                 f"WHERE {' AND '.join(where)} ORDER BY p.key", params or None)
    if not pages:
        print("No stored web page matches.")
        return 0

    log = RunLog()
    log.write(f"re-reading {len(pages):,} stored page(s); no requests to the website")
    crawl = FullCrawl(db, files, RedisState(client), lambda run_id: RedisCrawlQueue(client, run_id),
                      CrawlOptions(stored_pages=[{"url": p["url"], "depth": p["depth"]} for p in pages], render_js=False),
                      fetcher_factory=lambda store, on_request: StoredPageFetcher(db, files),
                      log=log.write, on_run_id=log.open)
    run_id = asyncio.run(crawl.run())

    # a re-read is not a sighting on the website: put back when and in which sweep each page was last seen
    with db.conn.transaction():
        for p in pages:
            db.q("UPDATE page SET last_checked = %s, last_seen_in_sweep = %s WHERE key = %s AND last_seen_in_sweep = %s",
                 (p["last_checked"], p["last_seen_in_sweep"], p["key"], run_id))
            db.q("UPDATE page_url SET last_seen_in_sweep = %s WHERE page_key = %s AND last_seen_in_sweep = %s",
                 (p["last_seen_in_sweep"], p["key"], run_id))
            db.q("UPDATE link SET last_seen_in_sweep = %s WHERE from_page_key = %s AND last_seen_in_sweep = %s",
                 (p["last_seen_in_sweep"], p["key"], run_id))

    old = {p["key"]: p["version"] for p in pages}
    now = db.q("SELECT p.key, p.duplicate_of, v.version, v.extraction_method FROM page p LEFT JOIN page_version v "
               "ON v.page_key = p.key AND v.is_latest WHERE p.key = ANY(%s)", (list(old),))
    changed = [r for r in now if r["version"] and r["version"] != old[r["key"]]]
    by_method: dict[str, int] = {}
    for r in now:
        m = (r["extraction_method"] or "none").split(":")[0]
        by_method[m] = by_method.get(m, 0) + 1
    print(f"re-read {len(pages):,} page(s): {len(changed):,} got a new version, {len(pages) - len(changed):,} unchanged or duplicates")
    print("now read by: " + ", ".join(f"{m} {n:,}" for m, n in sorted(by_method.items(), key=lambda x: -x[1])))
    print("next: python -m ingestion chunk")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
