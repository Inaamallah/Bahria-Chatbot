# Extraction quality — run 20260928-165215

Today 2026-09-28 (Asia/Karachi) · options {'follow': 0, 'js': False, 'embed': False, 'refetch': True} · requests made 2

- tesseract: MISSING — install: winget install UB-Mannheim.TesseractOCR  (then reopen the terminal)
- ocrmypdf: MISSING — pip install ocrmypdf (needs Tesseract + Ghostscript: winget install ArtifexSoftware.GhostScript)

| key | page type | extraction method | blocks | tables | rows parsed | outcome | problems | worst problem |
|---|---|---|---|---|---|---|---|---|
| [home:index](home_index/report.html) | general | fallback:trafilatura | 35 | 0 | 0 | PASS WITH FLAG | 6 | Main content from the template rule (not the fallback): PASS WITH FLAG — fallback used — admin should add a template rule |

## Fixtures written

- tests\fixtures\general\home_index.html (no parser for this type)
