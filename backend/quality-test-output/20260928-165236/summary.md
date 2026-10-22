# Extraction quality — run 20260928-165236

Today 2026-09-28 (Asia/Karachi) · options {'follow': 0, 'js': False, 'embed': False, 'refetch': False} · requests made 2

- tesseract: MISSING — install: winget install UB-Mannheim.TesseractOCR  (then reopen the terminal)
- ocrmypdf: MISSING — pip install ocrmypdf (needs Tesseract + Ghostscript: winget install ArtifexSoftware.GhostScript)

| key | page type | extraction method | blocks | tables | rows parsed | outcome | problems | worst problem |
|---|---|---|---|---|---|---|---|---|
| [faculty:index](faculty_index/report.html) | faculty_directory | template:bu_standard | 2 | 1 | 0 | PASS | 3 | hygiene: No leftover HTML entities (&nbsp;, &amp;) — &amp; |

## Fixtures written

- tests\fixtures\faculty_directory\faculty_index.html (no parser for this type)
