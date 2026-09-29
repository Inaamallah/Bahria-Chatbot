# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

"BU InfoBot", a chatbot for Bahria University, split into two folders:

- `backend/`: Python. Currently only the **data collection pipeline** (guide Part A): it finds pages, PDFs and images on `www.bahria.edu.pk` / `int.bahria.edu.pk`, extracts clean text blocks and tables, classifies each page, parses structured facts (fees, academic calendar, admission plan), validates them as flags, and stores the results. The venv (`backend/.venv`), run outputs and tests all live here.
- `frontend/`: README only. The user asked for no frontend code yet.

**Current scope (set by the user on 2026-09-29):** data collection only. Out of scope for now: chunking and embeddings in the crawl (A7), publishing (A8), quarantine and approval, scheduled lanes (Celery), and everything for the chatbot (Part B, `chat_log`, a `chatbot` database login). Validation runs as flags only; nothing is held back. Part A makes no AI/LLM calls.

All paths in the rest of this file are relative to `backend/`.

The code follows the design guide `docs/bahria-chatbot-complete-guide-v1.1.md` (at the repo root). Module docstrings cite it as "guide §6.x" and "Appendix A/B". Pipeline steps are named A1–A9 after the guide.

## Commands (Windows, Python 3.12 venv)

Run from `backend/`. `quality-test-output/` and `tests/fixtures/` are resolved relative to the current directory (`LocalStore("quality-test-output")`, `FIXTURES = Path("tests/fixtures")` in `commands/test_extract.py`), so running from the repo root would create stray folders there.

```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt       # requirements-embeddings.txt adds bge-m3 (large)
# settings live in ../.env (copy ../.env.example); BU_BOT_CONTACT goes into the User-Agent
cd ..; docker compose up -d; cd backend                        # PostgreSQL (port 5433), Redis, MinIO
.venv\Scripts\python -m alembic upgrade head

.venv\Scripts\python -m pytest                                 # all tests (offline, no Docker needed)
.venv\Scripts\python -m pytest tests/test_crawl_resuming.py
.venv\Scripts\python -m pytest tests/test_polite_fetcher.py::test_503_is_retried

# The crawl (real, rate-limited requests to BU): --max-pages, --resume, --url, --stop-at HH:MM
.venv\Scripts\python -m data_collection crawl --max-pages 200
.venv\Scripts\python -m data_collection crawl-status | crawl-stop | crawl-report | export
# Extraction-quality run on a few URLs (local disk store; no Docker)
.venv\Scripts\python -m data_collection test-extract <url> [<url> ...] [--follow N] [--js] [--embed] [--refetch] [--no-stability] [--out quality-test-output/]
```

There is no linter or build step configured. Every command is registered in `data_collection/__main__.py`.

Optional system tools: Tesseract (image/scanned-PDF OCR), Ghostscript (for ocrmypdf), Playwright Chromium (`--js`), FlagEmbedding (`--embed`). If one is missing, that path is skipped and reported as "not tested" instead of failing. Keep that behavior when adding features that depend on optional tools.

## Architecture

**One pipeline, two callers.** `data_collection/page_pipeline.py::process_url` runs A1–A7 for one URL. Both the `test-extract` command and the crawl call it, so it must not know which one is calling. `extract_classify_parse` in the same file runs A3–A5 on saved raw bytes with no network. The golden tests and re-parsing from storage use it, and it must stay in step with `process_url`.

Steps and where they live (under `data_collection/`):
- **A1 fetch**: `crawling/polite_fetcher.py`. Host allow-list and blocklist are checked on every redirect hop (`url_refusal`). A global rate limit of 1 req/s with 2 concurrent requests is shared by all workers, and the last request time is saved in the store so back-to-back runs stay polite. It retries 429/503/timeouts. `render_with_playwright` handles JS pages.
- **A2 key**: `crawling/page_keys.py::canonical_key` turns the *final* URL into a stable ID (`page:5546`, `roadmap:…`, `file:…`, with an `int:` prefix for the int host). `safe_name` makes it Windows-safe for folder and file names (`:` becomes `-`).
- **A3 extract**: `extraction/`. `html_pages.py` uses the template rule from `settings.TEMPLATES`: main content is `body > div.container-fluid` (a *direct* child of body, because the footer also has a `container-fluid`). It runs safety checks (an h1, enough text, no `FOOTER_CANARY`) and falls back to trafilatura with a warning. `pdf_files.py` uses PyMuPDF/pdfplumber, and OCR through ocrmypdf when there is no text layer. `image_ocr.py` runs Tesseract. `html_tables.py` builds table blocks (the grid builder). The output is a list of typed blocks (`heading`, `paragraph`, `list`, `table`, `nav`, `ocr_line`) inside the `ExtractedDoc` pydantic model (`extraction/extracted_document.py`). The pipeline also relabels small blocks that repeat across ≥4 known pages as `nav` (`apply_repetition_check`).
- **A4 classify**: `page_classification/classify_page.py` scores page type *by content* (title words + table header shape + URL hints), not by a list of IDs. It also detects terms (Fall/Spring/Summer + year → current/upcoming/archived using `settings.TERM_WINDOWS`, Asia/Karachi). Its personal-data scan (CNIC, enrolment numbers, name lists) sets `pii_blocked`. PII-blocked pages are never parsed or chunked.
- **A5 parse**: `fact_parsers/__init__.py::run_parser` sends each page type to its parser (`fee_structure.py`, `academic_calendar.py`, `admission_plan.py`). Other types are listed in `NOT_BUILT` or get text search only. Typed rows are pydantic models in `fact_parsers/fact_rows.py`; the date grammar is `fact_parsers/bu_date_grammar.py`. Shared steps are in `fact_parsers/parsing_steps.py`: they match columns **by header name, not position**, and use `programme-and-campus-aliases.json` for programme/campus names, number parsing, footnotes and multi-line cell splits.
- **A6 validate**: `validation/validation_checks.py` gives an outcome per row and per page: `PASS`, `PASS WITH FLAG` or `QUARANTINE`. In the current scope these are stored as severity labels only; nothing is held back. Which outcome a flag string gives is decided by substring match against `QUARANTINE_FLAGS` / `FLAG_FLAGS`, so new parser flag names must fit those lists. It compares against the previous version for big jumps (`BIG_JUMP_RATIO`).
- **A7 chunk/embed** (set aside): `search_indexing/chunking.py` and `search_indexing/embeddings.py`. Only the quality test uses them; the crawl must not.
- A8 (publish) and A9 are not built and are out of scope.

**The crawl** (`data_collection/crawling/full_crawl.py`, command `crawl`) starts at the homepage only, finds links on the whole page (`link_finder.py`: a/area/iframe/embed/object/option/onclick/meta refresh/scripts/PDF links, each with a location header|main|footer|script|pdf), decides each link (follow / external / blocked / other_subdomain / depth_limit / trap / robots), queues URLs by their normalised form (`page_keys.normalise_url`) in Redis, and sends each through `process_url` with `Options(stop_when_unchanged=True, chunk=False, stability=False, js=True)`. The page, its URLs, the new version, its facts and its links are written in one transaction (`storage/postgres_database.py::save_page`); raw files go to MinIO under readable paths (`storage/readable_paths.py`) only after the page is committed, and never for `pii_blocked` pages. `--resume` continues from Redis or rebuilds the queue from `fetch_log` + `link` (`crawl_resuming.py`). Page status (orphan/removed) changes only after a complete full sweep. The crawl is tested offline in `tests/test_crawl_resuming.py` with `tests/in_memory_stores.py`.

**Storage** goes through the `Store` protocol in `storage/store_interface.py`. `storage/local_disk_store.py::LocalStore` keeps everything under `quality-test-output/local-store/`: raw snapshots addressed by content hash, `fetch-index.json`, per-key version history, `block-index.json` and rate-limit state. The crawl uses `storage/production_store.py::ProductionStore` (PostgreSQL + MinIO + Redis) through the same interface, so pipeline code must use only the `Store` interface. A re-run reuses the saved raw file unless `--refetch`. The fetch-stability check (a second fetch 5 s later, comparing fingerprints) only runs on fresh downloads.

**Settings**: every threshold, host rule, template selector and term window is in `data_collection/settings.py`, shared by every command. Change values there rather than hard-coding them.

**Reports**: the crawl report is `data_collection/crawl_report/` (writes `reports/crawl-<date>_<run-id>/crawl-report.html|.md`); the readable export is `data_collection/readable_export.py` (`exports/<date>/`). The **quality-test report**: `data_collection/quality_test_report/` (`page_analysis.py` finds problems, `html_rendering.py` renders them). It writes `quality-test-output/<run-id>/` with `summary.md`, `report.html` and one folder per key (`raw.*`, `extracted.json/.md`, `removed.md`, `facts.json`, `validation.json`, `chunks.jsonl`).

**Naming** (user rule): full plain-English names, no `utils`/`misc`/`common`/`helpers`. Python packages and modules use `lowercase_with_underscores`; data folders and data files use `lowercase-with-hyphens`.

## Tests

- `tests/test_pipeline_steps.py`: small synthetic pages shaped like real BU markup (header, footer, fee tables). `tests/test_polite_fetcher.py`: fetcher rules using `httpx.MockTransport`, so no network.
- `tests/test_golden_parser_fixtures.py`: golden tests. They run `extract_classify_parse` on every `tests/fixtures/<page-type>/<key>.expected.json` and compare facts, page flags and footnotes exactly.
- Fixture workflow: `test-extract` writes the raw file plus `<key>.candidate.json` (or `.meta.json` when the page type has no parser). A human checks the candidate and renames it to `.expected.json`, and only then does pytest guard it. Never create or edit `.expected.json` files without that manual check. `write_fixture` does not overwrite an existing `.expected.json`.
