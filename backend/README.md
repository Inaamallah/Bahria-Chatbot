# BU InfoBot backend: data collection

Python 3.12. Run every command from this `backend/` folder: `quality-test-output/` and
`tests/fixtures/` are resolved relative to the current folder.

| Folder | What it holds |
|---|---|
| `data_collection/` | Part A of the guide: crawling, extraction, page classification, fact parsers, validation, the quality-test report and the commands |
| `data_collection/search_indexing/` | Chunking and embeddings. Set aside: only the quality test uses them; the crawl does not |
| `storage/` | The storage interface and its implementations (local disk for tests) |
| `tests/` | Unit tests, fetcher tests and golden parser tests on saved BU pages (`tests/fixtures/`) |

## Setup (Windows)

```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
$env:BU_BOT_CONTACT = "you@example.com"     # goes into the User-Agent
```

Optional system tools. If one is missing, that path is skipped and reported as "not tested":

| Tool | Needed for | Install |
|---|---|---|
| Tesseract | images, scanned PDFs | `winget install UB-Mannheim.TesseractOCR` |
| Ghostscript + ocrmypdf | scanned PDFs without a text layer | `winget install ArtifexSoftware.GhostScript` (ocrmypdf is in requirements.txt) |
| Chromium for Playwright | pages that load content with JavaScript | `.venv\Scripts\python -m playwright install chromium` |
| FlagEmbedding (bge-m3) | `test-extract --embed` only | `pip install -r requirements-embeddings.txt` (large download) |

## Commands

All commands run as `python -m data_collection <command>`.

### test-extract: check extraction quality on a few URLs

```powershell
.venv\Scripts\python -m data_collection test-extract <url> [<url> ...] [--follow N] [--js] [--embed] [--refetch] [--no-stability] [--out quality-test-output/]
```

- Runs the same `data_collection.page_pipeline.process_url` the crawl runs, on the URLs you give.
- Outputs go to `quality-test-output/<run-id>/`: `summary.md`, `report.html` (index), and one folder
  per canonical key with `raw.*`, `extracted.json`, `extracted.md`, `removed.md`, `facts.json`,
  `validation.json`, `chunks.jsonl` and `report.html`.
- Folder names use `-` instead of `:` (`page:5546` becomes `page-5546`), because Windows does not
  allow `:` in file names.
- A re-run reuses the saved raw file from `quality-test-output/local-store/`, as production
  re-parses from storage. Use `--refetch` to download again; the fingerprint stability test only
  runs on fresh downloads.
- Fixtures are written to `tests/fixtures/<page-type>/<key>.html|.pdf` plus `<key>.candidate.json`.
  Check a candidate by hand, then rename it to `.expected.json`; `pytest` then guards it.

## Tests

```powershell
.venv\Scripts\python -m pytest                                    # all tests, offline
.venv\Scripts\python -m pytest tests/test_pipeline_steps.py -k fee    # a subset
```
