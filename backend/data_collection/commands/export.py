"""Write the readable export of everything collected: exports/<date>/ (see data_collection/readable_export.py).

    python -m data_collection export
    python -m data_collection export --out D:\\bu-export
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional


def main(argv: Optional[list[str]] = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    p = argparse.ArgumentParser(prog="python -m data_collection export")
    p.add_argument("--out", default="exports", help="output folder (default exports/)")
    args = p.parse_args(argv)
    from storage.postgres_database import PostgresDatabase
    from ..readable_export import export

    root = export(PostgresDatabase(), Path(args.out))
    print(f"export: {(root / 'index.html').resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
