"""Write the crawl report for a run again (e.g. after the run was resumed and finished).

    python -m data_collection crawl-report            the latest run
    python -m data_collection crawl-report --run 3
"""
from __future__ import annotations

import argparse
import sys
from typing import Optional


def main(argv: Optional[list[str]] = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    p = argparse.ArgumentParser(prog="python -m data_collection crawl-report")
    p.add_argument("--run", type=int, help="run id (default: the latest run)")
    args = p.parse_args(argv)
    from storage.minio_file_store import MinioFileStore
    from storage.postgres_database import PostgresDatabase
    from ..crawl_report.write_report import write_crawl_report

    db = PostgresDatabase()
    run_id = args.run or (db.one("SELECT max(id) AS id FROM crawl_run") or {}).get("id")
    if not run_id:
        print("No crawl run yet.")
        return 1
    folder = write_crawl_report(db, MinioFileStore(), run_id)
    print(f"crawl report: {(folder / 'crawl-report.html').resolve()}\n              {(folder / 'crawl-report.md').resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
