"""Crawl the BU website: find every page and file from the homepage, download, extract, classify,
parse and store them (PostgreSQL + MinIO + Redis).

    python -m ingestion crawl                          the full sweep from the homepage
    python -m ingestion crawl --max-pages 200          stop after 200 URLs (the pilot)
    python -m ingestion crawl --resume                 continue the last stopped/paused run
    python -m ingestion crawl --stop-at 07:00          pause at 07:00 PKT (end of the night window)
    python -m ingestion crawl --url <url>              re-crawl one page only (links not followed)

Progress goes to the screen and to logs/crawl-<date>_<run-id>.log. The crawl report is written to
reports/crawl-<date>_<run-id>/ when the run ends. Stop gracefully with `crawl-stop` (or Ctrl-C).
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

from ingestion import settings
from ingestion.system_tools import add_tool_folders_to_path, tool_report


class RunLog:
    """Writes to the screen and, once the run id is known, to logs/crawl-<date>_<run-id>.log."""

    def __init__(self, folder: Path = Path("logs")):
        self.folder, self.file, self.buffer = folder, None, []

    def open(self, run_id: int) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"crawl-{datetime.now(settings.TZ):%Y-%m-%d}_{run_id}.log"
        self.file = path.open("a", encoding="utf-8")
        for line in self.buffer:
            self.file.write(line + "\n")
        self.buffer = []
        self.write(f"log file: {path.resolve()}")

    def write(self, line: str) -> None:
        print(line, flush=True)
        if self.file:
            self.file.write(line + "\n")
            self.file.flush()
        else:
            self.buffer.append(line)


def main(argv: Optional[list[str]] = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    p = argparse.ArgumentParser(prog="python -m ingestion crawl", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--max-pages", type=int, default=settings.MAX_PAGES_PER_RUN,
                   help=f"stop after this many URLs (default {settings.MAX_PAGES_PER_RUN:,})")
    p.add_argument("--resume", action="store_true", help="continue the last running/paused/stopped full sweep")
    p.add_argument("--url", help="crawl this one page only (manual re-crawl); its links are recorded, not followed")
    p.add_argument("--stop-at", help="pause at this time, Asia/Karachi (HH:MM), e.g. 07:00")
    p.add_argument("--no-js", action="store_true", help="never render pages with Playwright")
    p.add_argument("--no-report", action="store_true", help="do not write the crawl report at the end")
    args = p.parse_args(argv)

    from database.storage.connection_settings import load_env_file
    load_env_file()
    if not os.environ.get("BU_BOT_CONTACT"):
        print("BU_BOT_CONTACT is not set (it goes into the User-Agent). Add it to .env.", file=sys.stderr)
        return 2
    add_tool_folders_to_path()

    from database.storage.minio_file_store import MinioFileStore
    from database.storage.postgres_database import PostgresDatabase
    from database.storage.redis_queue import RedisCrawlQueue, RedisState, connect
    from ingestion.crawl.full_crawl import CrawlOptions, FullCrawl

    db, files, client = PostgresDatabase(), MinioFileStore(), connect()
    log = RunLog()
    log.write(f"BU-InfoBot crawl · {datetime.now(settings.TZ):%Y-%m-%d %H:%M} PKT · tools {tool_report()}")
    options = CrawlOptions(max_pages=args.max_pages, single_url=args.url, resume=args.resume,
                           stop_at=args.stop_at, render_js=not args.no_js)
    crawl = FullCrawl(db, files, RedisState(client), lambda run_id: RedisCrawlQueue(client, run_id), options,
                      log=log.write, on_run_id=log.open)
    try:
        run_id = asyncio.run(crawl.run())
    except KeyboardInterrupt:
        log.write("interrupted; continue with: python -m ingestion crawl --resume")
        return 130
    if not args.no_report:
        from ingestion.crawl_report.write_report import write_crawl_report
        folder = write_crawl_report(db, run_id)
        log.write(f"crawl report: {(folder / 'crawl-report.html').resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
