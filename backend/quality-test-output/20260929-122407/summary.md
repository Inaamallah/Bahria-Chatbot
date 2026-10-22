# Extraction quality — run 20260929-122407

Today 2026-09-29 (Asia/Karachi) · options {'follow': 0, 'js': False, 'embed': False, 'refetch': False} · requests made 0

- tesseract: C:\Program Files\Tesseract-OCR\tesseract.exe
- ocrmypdf: MISSING — pip install ocrmypdf (needs Tesseract + Ghostscript: winget install ArtifexSoftware.GhostScript)

| key | page type | extraction method | blocks | tables | rows parsed | outcome | problems | worst problem |
|---|---|---|---|---|---|---|---|---|
| [url:/home/academicroadmap?programtype=UnderGraduate](url-home-academicroadmap-programtype-undergraduate-4601caa9/report.html) | programme_catalogue | template:bu_standard | 97 | 41 | 99 | PASS | 21 | hygiene: Every number in a parsed row appears in the raw text — roadmap_id=63 (BS Public Health (BSPH)); roadmap_id=255 (Bachelor of Science in Human Nutrition  |
| [faculty:index](faculty-index/report.html) | faculty_directory | template:bu_standard | 2 | 1 | 1041 | PASS | 2 | hygiene: No leftover HTML entities (&nbsp;, &amp;) — &amp; |
| [url:/home/academicroadmapdetails?roadmapid=63](url-home-academicroadmapdetails-roadmapid-63-9e59d77f/report.html) | programme_detail | template:bu_standard | 25 | 10 | 1 | PASS | 2 | hygiene: Every number in a parsed row appears in the raw text — roadmap_id=63 (BS Public Health (BSPH)) |
| [page:3171](page-3171/report.html) | general | template:bu_standard | 2 | 1 | 32 | PASS | 1 | leak: top-menu items — b2: academics · admissions · campus · international |

## Fixtures written

- tests\fixtures\programme-catalogue\url-home-academicroadmap-programtype-undergraduate-4601caa9.candidate.json
- tests\fixtures\faculty-directory\faculty-index.candidate.json
- tests\fixtures\programme-detail\url-home-academicroadmapdetails-roadmapid-63-9e59d77f.candidate.json
- tests\fixtures\general\page-3171.candidate.json
