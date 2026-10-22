"""Show how the crawl is doing: recent runs, the live queue, recent alerts and the log tail.

    python -m ingestion crawl-status
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional


def main(argv: Optional[list[str]] = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    from database.storage.postgres_database import PostgresDatabase
    from ingestion import settings
    from database.storage.redis_queue import RedisCrawlQueue, connect

    db, client = PostgresDatabase(), connect()
    runs = db.q("SELECT * FROM crawl_run ORDER BY id DESC LIMIT 5")
    if not runs:
        print("No crawl has run yet.")
        return 0
    print("Recent runs:")
    for r in runs:
        took = (r["ended_at"] - r["started_at"]) if r["ended_at"] else None
        print(f"  run {r['id']} {r['lane']:<11} {r['status']:<9} started {r['started_at'].astimezone(settings.TZ):%Y-%m-%d %H:%M} PKT"
              f"{' took ' + str(took).split('.')[0] if took else ''} · fetched {r['pages_fetched']} new {r['pages_new']} "
              f"changed {r['pages_changed']} unchanged {r['pages_unchanged']} failed {r['pages_failed']} "
              f"skipped {r['pages_skipped']} · requests {r['requests_made']}"
              + (f"\n      reason: {r['stop_reason']}" if r["stop_reason"] else ""))
    live = runs[0]
    q = RedisCrawlQueue(client, live["id"])
    if q.exists():
        prog = q.get_progress()
        print(f"\nRun {live['id']} queue: {q.size()} waiting, {q.in_progress()} in progress, {q.seen_count()} URLs seen"
              + (f", done {prog.get('items_done')}" if prog else "") + (" · STOP REQUESTED" if q.stop_requested() else ""))
    alerts = db.q("SELECT created_at, severity, kind, message FROM alert WHERE crawl_run_id = %s AND severity <> 'info' "
                  "ORDER BY id DESC LIMIT 8", (live["id"],))
    if alerts:
        print("\nRecent alerts:")
        for a in alerts:
            print(f"  {a['created_at'].astimezone(settings.TZ):%H:%M} [{a['severity']}] {a['kind']}: {a['message'][:150]}")
    logs = sorted(Path("logs").glob(f"crawl-*_{live['id']}.log"))
    if logs:
        lines = logs[-1].read_text(encoding="utf-8").splitlines()[-5:]
        print(f"\nLast lines of {logs[-1]}:")
        for line in lines:
            print("  " + line[:220])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
