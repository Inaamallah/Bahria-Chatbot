"""Run a data-collection command:

    python -m ingestion test-extract <url> [<url> ...] [options]

Each command lives in `ingestion/commands/` and can also be run directly,
e.g. `python -m ingestion.commands.test_extract`.
"""
from __future__ import annotations

import importlib
import sys

COMMANDS = {
    "crawl": ("ingestion.commands.crawl", "crawl the BU website from the homepage (--resume, --max-pages, --url)"),
    "crawl-status": ("ingestion.commands.crawl_status", "show the running crawl, recent runs and alerts"),
    "crawl-stop": ("ingestion.commands.crawl_stop", "pause the running crawl (continue with crawl --resume)"),
    "crawl-report": ("ingestion.commands.crawl_report", "write the crawl report for a run again"),
    "chunk": ("ingestion.commands.chunk_pages", "cut the stored pages into search chunks (chunk table)"),
    "embed": ("ingestion.commands.embed_chunks", "embed the chunks with bge-m3 (embedding columns of the chunk table)"),
    "ask": ("ingestion.commands.ask_question", "ask a question and see the chunks retrieval finds, or the answer (--generate)"),
    "reread": ("ingestion.commands.reread_pages", "read stored pages again after an extraction rule changed (no download)"),
    "reclassify": ("ingestion.commands.reclassify_pages", "apply a changed classifier rule to the stored pages"),
    "export": ("ingestion.commands.export", "write the readable export (exports/<date>/)"),
    "test-extract": ("ingestion.commands.test_extract", "check extract quality on a few URLs"),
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
