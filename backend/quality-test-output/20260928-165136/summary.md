# Extraction quality — run 20260928-165136

Today 2026-09-28 (Asia/Karachi) · options {'follow': 0, 'js': False, 'embed': False, 'refetch': False} · requests made 2

- tesseract: MISSING — install: winget install UB-Mannheim.TesseractOCR  (then reopen the terminal)
- ocrmypdf: MISSING — pip install ocrmypdf (needs Tesseract + Ghostscript: winget install ArtifexSoftware.GhostScript)

| key | page type | extraction method | blocks | tables | rows parsed | outcome | problems | worst problem |
|---|---|---|---|---|---|---|---|---|
| [url:/page/jobspage?jobcontentid=1](url_page_jobspage_jobcontentid_1_937b12cf/report.html) | general | fallback:trafilatura | 6 | 0 | 0 | PASS WITH FLAG | 6 | Main content from the template rule (not the fallback): PASS WITH FLAG — fallback used — admin should add a template rule |

## Fixtures written

- tests\fixtures\general\url_page_jobspage_jobcontentid_1_937b12cf.html (no parser for this type)
