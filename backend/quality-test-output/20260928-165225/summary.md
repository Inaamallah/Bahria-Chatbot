# Extraction quality — run 20260928-165225

Today 2026-09-28 (Asia/Karachi) · options {'follow': 0, 'js': False, 'embed': False, 'refetch': False} · requests made 2

- tesseract: MISSING — install: winget install UB-Mannheim.TesseractOCR  (then reopen the terminal)
- ocrmypdf: MISSING — pip install ocrmypdf (needs Tesseract + Ghostscript: winget install ArtifexSoftware.GhostScript)

| key | page type | extraction method | blocks | tables | rows parsed | outcome | problems | worst problem |
|---|---|---|---|---|---|---|---|---|
| [url:/home/academicroadmap?programtype=UnderGraduate](url_home_academicroadmap_programtype_undergraduate_4601caa9/report.html) | programme_catalogue | template:bu_standard | 97 | 41 | 0 | PASS | 21 | hygiene: No text duplicated inside the document — 7 repeated block(s); How to apply BUET / Admission Test Subjects Test Exemption Fee Structure Undergr; Program |

## Fixtures written

- tests\fixtures\programme_catalogue\url_home_academicroadmap_programtype_undergraduate_4601caa9.html (no parser for this type)
