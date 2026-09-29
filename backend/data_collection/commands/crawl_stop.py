"""Ask the running crawl to pause: it finishes the pages in hand, saves everything and stops.

    python -m data_collection crawl-stop
    python -m data_collection crawl --resume      (later: continue where it stopped)
"""
from __future__ import annotations

from typing import Optional


def main(argv: Optional[list[str]] = None) -> int:
    from storage.postgres_database import PostgresDatabase
    from storage.redis_queue import RedisCrawlQueue, connect

    db, client = PostgresDatabase(), connect()
    run = db.one("SELECT id, status FROM crawl_run WHERE status = 'running' ORDER BY id DESC LIMIT 1")
    if run is None:
        print("No crawl is running.")
        return 0
    RedisCrawlQueue(client, run["id"]).request_stop()
    print(f"Stop requested for run {run['id']}. It finishes the pages in hand (a few seconds), then pauses.\n"
          f"Continue later with: python -m data_collection crawl --resume")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
