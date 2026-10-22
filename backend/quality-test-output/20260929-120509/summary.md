# Extraction quality — run 20260929-120509

Today 2026-09-29 (Asia/Karachi) · options {'follow': 0, 'js': False, 'embed': False, 'refetch': False} · requests made 3

- tesseract: C:\Program Files\Tesseract-OCR\tesseract.exe
- ocrmypdf: MISSING — pip install ocrmypdf (needs Tesseract + Ghostscript: winget install ArtifexSoftware.GhostScript)

| key | page type | extraction method | blocks | tables | rows parsed | outcome | problems | worst problem |
|---|---|---|---|---|---|---|---|---|
| [url:/home/academicroadmapdetails?roadmapid=63](url-home-academicroadmapdetails-roadmapid-63-9e59d77f/report.html) | programme_detail | template:bu_standard | 25 | 10 | 0 | PASS | 2 | hygiene: No text duplicated inside the document — \| * Non-Muslim students shall undertake any University-approved 02 (or more) cre; * Non-Muslim students shall |
| [campus:karachi](campus-karachi/report.html) | general | fallback:trafilatura | 5 | 0 | 0 | PASS WITH FLAG | 37 | Main content from the template rule (not the fallback): PASS WITH FLAG — fallback used — admin should add a template rule |
| [page:3171](page-3171/report.html) | general | template:bu_standard | 2 | 1 | 0 | PASS | 1 | leak: top-menu items — b2: academics · admissions · campus · international |

## Fixtures written

- tests\fixtures\programme-detail\url-home-academicroadmapdetails-roadmapid-63-9e59d77f.html (no parser for this type)
- tests\fixtures\general\campus-karachi.html (no parser for this type)
- tests\fixtures\general\page-3171.html (no parser for this type)
