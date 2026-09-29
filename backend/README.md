# BU InfoBot: Part A collector

Code layout follows guide §16.2 (`collector/`). The extraction-quality test runs the same
`collector.pipeline.process_url` that the scheduled lanes will call.

Run every command below from this `backend/` folder: `out/` and `tests/fixtures/` are resolved
relative to the current directory.

## Setup (Windows)

```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
$env:BU_BOT_CONTACT = "you@example.com"     # goes into the User-Agent
```

Optional system tools. If one is missing, that path is skipped and the report says "not tested":

| Tool | Needed for | Install |
|---|---|---|
| Tesseract | images, scanned PDFs | `winget install UB-Mannheim.TesseractOCR` |
| Ghostscript + ocrmypdf | scanned PDFs without a text layer | `winget install ArtifexSoftware.GhostScript` (ocrmypdf is in requirements.txt) |
| Chromium for Playwright | `--js` | `.venv\Scripts\python -m playwright install chromium` |
| FlagEmbedding (bge-m3) | `--embed` | `pip install -r requirements-embed.txt` (large download) |

## Test the extracted data

```powershell
.venv\Scripts\python -m collector.test_extract <url> [<url> ...] [--follow N] [--js] [--embed] [--refetch] [--out out/]
```

- Outputs go to `out/<run-id>/`: `summary.md`, `report.html` (index), and one folder per canonical
  key with `raw.*`, `extracted.json`, `extracted.md`, `removed.md`, `facts.json`, `validation.json`,
  `chunks.jsonl` and `report.html`.
- Folder names use `_` instead of `:` (`page:5546` becomes `page_5546`), because Windows does not allow `:` in file names.
- A re-run reuses the saved raw file from `out/_store/`, as production re-parses from storage.
  Use `--refetch` to download again; the fingerprint stability test only runs on fresh downloads.
- Fixtures are written to `tests/fixtures/<page_type>/<key>.html|.pdf` plus `<key>.candidate.json`.
  Check a candidate by hand, then rename it to `.expected.json`; `pytest` then guards it.

## Tests

```powershell
.venv\Scripts\python -m pytest
```
