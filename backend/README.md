# BU InfoBot backend: data collection

Python 3.12. Run every command from this `backend/` folder: `quality-test-output/`, `logs/`,
`reports/`, `exports/` and `tests/fixtures/` are resolved relative to the current folder.

| Folder | What it holds |
|---|---|
| `data_collection/crawling/` | the crawl: polite fetcher, page keys and URL normalisation, link finder, trap detection, robots.txt/sitemap check, resuming, the crawl loop |
| `data_collection/extraction/` | A3: HTML (template rule + fallback), tables, PDF, image OCR, office files, data-URL (JSON) responses |
| `data_collection/page_classification/` | A4: page type by content, terms, personal-data scan |
| `data_collection/fact_parsers/` | A5: fees, academic calendar, admission plan, programmes and eligibility, faculty, contacts, BU date grammar |
| `data_collection/validation/` | A6: checks; results are stored as flags only |
| `data_collection/search_indexing/` | chunking and embeddings. Set aside: only `test-extract` uses them; the crawl does not |
| `data_collection/crawl_report/`, `readable_export.py` | the crawl report and the readable export |
| `data_collection/commands/` | the commands below |
| `storage/` | the storage interface; PostgreSQL, MinIO and Redis modules; local disk store for tests; readable raw-file paths |
| `database_migrations/` | Alembic migrations (table definitions) and the first-start script that creates the database login |
| `tests/` | offline tests; `tests/fixtures/` holds saved BU pages |

## Setup (Windows)

```powershell
# 1. settings: copy the template at the repository root and fill in real passwords
copy ..\.env.example ..\.env          # then edit ..\.env (BU_BOT_CONTACT and the passwords)

# 2. the three stores (PostgreSQL 16, Redis, MinIO) in Docker
cd ..; docker compose up -d; docker compose ps; cd backend

# 3. Python
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

# 4. tables
.venv\Scripts\python -m alembic upgrade head
```

- PostgreSQL listens on 127.0.0.1:`POSTGRES_PORT` (5433 on this machine, because 5432 is taken by a
  local PostgreSQL), Redis on 6379, MinIO on 9000 (console on 9001). All from `.env`.
- The pipeline logs in as `data_collection` (reads and writes every data-collection table). The
  admin login in `.env` is only used by Docker to create the database the first time.
- MinIO image: MinIO stopped publishing images on Docker Hub, so docker-compose uses Chainguard's
  maintained build (`cgr.dev/chainguard/minio`). The bucket is created by the backend on first connect.

Optional system tools. If one is missing, that path is skipped and reported as "not tested":

| Tool | Needed for | Install |
|---|---|---|
| Tesseract | images, scanned PDFs | `winget install UB-Mannheim.TesseractOCR` (installed on this machine) |
| Ghostscript + ocrmypdf | scanned PDFs without a text layer | Ghostscript is not in winget; installer from ghostscript.com (needs admin) |
| Chromium for Playwright | pages that load content with JavaScript | `.venv\Scripts\python -m playwright install chromium` (installed) |
| FlagEmbedding (bge-m3) | `test-extract --embed` only | `pip install -r requirements-embeddings.txt` (large download) |

The `crawl` command adds the Tesseract folder and the venv's Scripts folder to PATH for itself.

## Commands

All commands run as `.venv\Scripts\python -m data_collection <command>`.

### crawl: collect the whole website

```powershell
.venv\Scripts\python -m data_collection crawl --max-pages 200      # the pilot
.venv\Scripts\python -m data_collection crawl --stop-at 07:00      # the full crawl; pauses at 07:00 PKT
.venv\Scripts\python -m data_collection crawl --resume --stop-at 07:00   # continue the next night
.venv\Scripts\python -m data_collection crawl --url "<url>"          # re-crawl one page (links not followed)
```

- Starts at `https://www.bahria.edu.pk/home/index` only and follows real links from the whole page
  (header, main, footer), from PDFs and from pages rendered with Playwright. robots.txt and
  sitemap.xml are checked at the start of every run.
- Rules: `www.bahria.edu.pk` and `int.bahria.edu.pk` only; 1 request per second in total, 2 at
  once (shared through Redis by every process); speed halved when BU slows down; the run stops if
  more than 20% of requests fail; depth <= 12; <= 20,000 URLs per run; <= 2,000 URLs per URL pattern.
- Each page: fingerprint check (unchanged pages stop there) -> raw file to MinIO -> extract,
  classify, parse, validate (flags only) -> PostgreSQL, in one transaction. Personal-data pages
  (`pii_blocked`) keep only title, link and fingerprint; their raw file is never stored.
- Raw files in MinIO: `<website>/<section>/<title-slug>__<page-key>/<date>_<time>__version-<n>.<ext>`.
- Progress: the screen and `logs/crawl-<date>_<run-id>.log`. At the end: the crawl report.
- Safe to stop at any time; `--resume` continues without downloading finished pages again (from
  Redis, or rebuilt from PostgreSQL if Redis was lost).

### crawl-status / crawl-stop: watch or pause a running crawl

```powershell
.venv\Scripts\python -m data_collection crawl-status     # runs, live queue, alerts, log tail
.venv\Scripts\python -m data_collection crawl-stop       # finish the pages in hand, then pause
Get-Content logs\crawl-<date>_<run-id>.log -Wait -Tail 20   # follow the log
```

### Running the full crawl in the background (at night)

```powershell
# start (a detached process; closing the terminal does not stop it)
Start-Process -WindowStyle Hidden -WorkingDirectory (Get-Location) -FilePath .venv\Scripts\python.exe `
  -ArgumentList "-m data_collection crawl --stop-at 07:00" -RedirectStandardOutput logs\crawl-console.txt `
  -RedirectStandardError logs\crawl-errors.txt
```

It pauses at 07:00 PKT. Resume the next night with the same line and `crawl --resume --stop-at 07:00`.

### crawl-report: write the crawl report again

```powershell
.venv\Scripts\python -m data_collection crawl-report [--run <id>]
```

Writes `reports/crawl-<date>_<run-id>/crawl-report.html` (self-contained) and `crawl-report.md`:
summary, coverage, key-pages checklist, not fetched by reason, errors, validation flags,
"how was this found?", and problems ranked by how much they would hurt answers.

### export: browse everything collected

```powershell
.venv\Scripts\python -m data_collection export
```

Writes `exports/<date>/` with the same folder names as MinIO; each page folder has `extracted.md`,
`facts.json`, `validation.json` and `removed.md`; `index.html` lists every page with filters.

### test-extract: check extraction quality on a few URLs

```powershell
.venv\Scripts\python -m data_collection test-extract <url> [<url> ...] [--follow N] [--js] [--embed] [--refetch] [--no-stability] [--out quality-test-output/]
```

- Runs the same `data_collection.page_pipeline.process_url` the crawl runs, on the URLs you give,
  with the local disk store (no PostgreSQL/MinIO/Redis needed).
- Outputs go to `quality-test-output/<run-id>/`: `summary.md`, `report.html` (index), and one folder
  per canonical key with `raw.*`, `extracted.json`, `extracted.md`, `removed.md`, `facts.json`,
  `validation.json`, `chunks.jsonl` and `report.html`.
- Folder names use `-` instead of `:` (`page:5546` becomes `page-5546`).
- A re-run reuses the saved raw file from `quality-test-output/local-store/`. Use `--refetch` to
  download again; the fingerprint stability test only runs on fresh downloads.
- Fixtures are written to `tests/fixtures/<page-type>/<key>.html|.pdf` plus `<key>.candidate.json`.
  Check a candidate by hand, then rename it to `.expected.json`; `pytest` then guards it.

## Tests

```powershell
.venv\Scripts\python -m pytest                                        # all tests, offline
.venv\Scripts\python -m pytest tests/test_crawl_resuming.py           # the crawl on a fake site
```

The crawl tests use in-memory stand-ins for PostgreSQL, MinIO and Redis (`tests/in_memory_stores.py`)
and a fake BU site (httpx MockTransport); no request leaves the machine.
