# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

"BU InfoBot", a chatbot for Bahria University, split into two folders:

- `backend/`: Python. Currently Part A (the data collector). It fetches pages, PDFs and images from `www.bahria.edu.pk` / `int.bahria.edu.pk`, extracts clean text blocks and tables, classifies each page, parses structured facts (fees, academic calendar, admission plan), validates them, and makes chunks for retrieval. The venv (`backend/.venv`), run outputs (`backend/out/`) and tests all live here.
- `frontend/`: the chat interface. Empty for now; the user asked for no frontend code yet.

All paths in the rest of this file are relative to `backend/`.

The code follows a design guide that module docstrings cite as "guide §6.x" and "Appendix A/B". The guide is **not in the repo**. The only copy found is `C:\Users\staff\Downloads\bahria-chatbot-complete-guide.md` (v1.0). Pipeline steps are named A1–A9 after the guide.

## Commands (Windows, Python 3.12 venv)

Run from `backend/`. `out/` and `tests/fixtures/` are resolved relative to the current directory (`LocalStore("out")`, `FIXTURES = Path("tests/fixtures")` in `test_extract.py`), so running from the repo root would create stray folders there.

```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt       # requirements-embed.txt adds bge-m3 (large)
$env:BU_BOT_CONTACT = "you@example.com"                        # required; goes into the User-Agent

.venv\Scripts\python -m pytest                                 # all tests (offline)
.venv\Scripts\python -m pytest tests/test_units.py -k fee      # a subset
.venv\Scripts\python -m pytest tests/test_fetcher.py::test_503_is_retried

# Extraction-quality run against live URLs (makes real, rate-limited requests to BU)
.venv\Scripts\python -m collector.test_extract <url> [<url> ...] [--follow N] [--js] [--embed] [--refetch] [--no-stability] [--out out/]
```

There is no linter or build step configured.

Optional system tools: Tesseract (image/scanned-PDF OCR), Ghostscript (for ocrmypdf), Playwright Chromium (`--js`), FlagEmbedding (`--embed`). If one is missing, that path is skipped and reported as "not tested" instead of failing. Keep that behavior when adding features that depend on optional tools.

## Architecture

**One pipeline, two callers.** `collector/pipeline.py::process_url` runs A1–A7 for one URL. Both `collector.test_extract` (the CLI) and the future scheduled crawler call it, so it must not know which one is calling. `extract_classify_parse` in the same file runs A3–A5 on saved raw bytes with no network. The golden tests and re-parsing from storage use it, and it must stay in step with `process_url`.

Steps and where they live:
- **A1 fetch**: `fetcher.py`. Host allow-list and blocklist are checked on every redirect hop (`url_refusal`). A global rate limit of 1 req/s with 2 concurrent requests is shared by all workers, and the last request time is saved in the store so back-to-back runs stay polite. It retries 429/503/timeouts. `render_with_playwright` handles JS pages.
- **A2 key**: `canonical.py::canonical_key` turns the *final* URL into a stable ID (`page:5546`, `roadmap:…`, `file:…`, with an `int:` prefix for the int host). `safe_name` makes it Windows-safe for file names (`:` becomes `_`).
- **A3 extract**: `extract/`. `html.py` uses the template rule from `config.TEMPLATES`: main content is `body > div.container-fluid` (a *direct* child of body, because the footer also has a `container-fluid`). It runs safety checks (an h1, enough text, no `FOOTER_CANARY`) and falls back to trafilatura with a warning. `pdf.py` uses PyMuPDF/pdfplumber, and OCR through ocrmypdf when there is no text layer. `ocr.py` runs Tesseract. `tables.py` builds table blocks. The output is a list of typed blocks (`heading`, `paragraph`, `list`, `table`, `nav`, `ocr_line`) inside the `ExtractedDoc` pydantic model (`models.py`). The pipeline also relabels small blocks that repeat across ≥4 known pages as `nav` (`apply_repetition_check`).
- **A4 classify**: `classify.py` scores page type *by content* (title words + table header shape + URL hints), not by a list of IDs. It also detects terms (Fall/Spring/Summer + year → current/upcoming/archived using `config.TERM_WINDOWS`, Asia/Karachi). Its personal-data scan (CNIC, enrolment numbers, name lists) sets `pii_blocked`. PII-blocked pages are never parsed or chunked.
- **A5 parse**: `parsers/__init__.py::run_parser` sends each page type to its parser. Parsers exist for `fee_structure`, `academic_calendar` and `admission_plan`. Other types are listed in `NOT_BUILT` or get text search only. Shared helpers are in `parsers/common.py`: they match columns **by header name, not position**, and use `aliases.json` for programme/campus names, number parsing, footnotes and multi-line cell splits.
- **A6 validate**: `validate.py` gives an outcome per row and per page: `PASS`, `PASS WITH FLAG` or `QUARANTINE`. Which outcome a flag string gives is decided by substring match against `QUARANTINE_FLAGS` / `FLAG_FLAGS`, so new parser flag names must fit those lists. It compares against the previous version for big jumps (`BIG_JUMP_RATIO`).
- **A7 chunk/embed**: `chunk_embed.py` makes 300–500-word chunks, each starting with a breadcrumb. Every fee row is also written as one plain-English sentence. `nav` blocks are skipped. bge-m3 embeddings are computed only with `--embed`.
- A8 (publish) and A9 are not built. The report describes what would happen.

**Storage** goes through the `Store` protocol in `store.py`. `LocalStore` keeps everything under `out/_store/`: raw snapshots addressed by content hash, a fetch index, per-key version history, the block-repetition index and rate-limit state. The intended production backend is PostgreSQL + S3/MinIO, so pipeline code must use only the `Store` interface. A re-run reuses the saved raw file unless `--refetch`. The fetch-stability check (a second fetch 5 s later, comparing fingerprints) only runs on fresh downloads.

**Config**: every threshold, host rule, template selector and term window is in `collector/config.py`, shared by the CLI and scheduled runs. Change values there rather than hard-coding them.

**Reports**: `collector/report/` (`analysis.py` finds problems, `html_report.py` renders them). They write `out/<run-id>/` with `summary.md`, `report.html` and one folder per key (`raw.*`, `extracted.json/.md`, `removed.md`, `facts.json`, `validation.json`, `chunks.jsonl`).

## Tests

- `tests/test_units.py`: small synthetic pages shaped like real BU markup (header, footer, fee tables). `tests/test_fetcher.py`: fetcher rules using `httpx.MockTransport`, so no network.
- `tests/test_parsers.py`: golden tests. They run `extract_classify_parse` on every `tests/fixtures/<page_type>/<key>.expected.json` and compare facts, page flags and footnotes exactly.
- Fixture workflow: `collector.test_extract` writes the raw file plus `<key>.candidate.json` (or `.meta.json` when the page type has no parser). A human checks the candidate and renames it to `.expected.json`, and only then does pytest guard it. Never create or edit `.expected.json` files without that manual check. `write_fixture` does not overwrite an existing `.expected.json`.
