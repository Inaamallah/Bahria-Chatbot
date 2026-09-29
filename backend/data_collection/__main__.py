"""Run a data-collection command:

    python -m data_collection test-extract <url> [<url> ...] [options]

Each command lives in `data_collection/commands/` and can also be run directly,
e.g. `python -m data_collection.commands.test_extract`.
"""
from __future__ import annotations

import importlib
import sys

COMMANDS = {
    "crawl": ("data_collection.commands.crawl", "crawl the BU website from the homepage (--resume, --max-pages, --url)"),
    "crawl-status": ("data_collection.commands.crawl_status", "show the running crawl, recent runs and alerts"),
    "crawl-stop": ("data_collection.commands.crawl_stop", "pause the running crawl (continue with crawl --resume)"),
    "crawl-report": ("data_collection.commands.crawl_report", "write the crawl report for a run again"),
    "export": ("data_collection.commands.export", "write the readable export (exports/<date>/)"),
    "test-extract": ("data_collection.commands.test_extract", "check extraction quality on a few URLs"),
}


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help") or argv[0] not in COMMANDS:
        print(__doc__)
        print("Commands:")
        for name, (_, what) in COMMANDS.items():
            print(f"  {name:<14} {what}")
        return 0 if argv and argv[0] in ("-h", "--help") else 2
    module = importlib.import_module(COMMANDS[argv[0]][0])
    return module.main(argv[1:])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
