"""The readable export: one folder per page (same names as MinIO) with the four files, and index.html."""
from __future__ import annotations

import json
from datetime import date

from data_collection.readable_export import export

PAGE = {"key": "page:5546", "website": "www.bahria.edu.pk", "section": "pages", "title_slug": "admission-plan-spring-2027",
        "title": "ADMISSION PLAN - SPRING 2027", "page_type": "admission_plan", "status": "active", "fetch_outcome": "ok",
        "validation_outcome": "PASS", "duplicate_of": None, "pii_blocked": False, "version": 1,
        "final_url": "https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=5546", "found_via_url": None,
        "extracted_document": {"doc_id": "page:5546@v1", "title": "ADMISSION PLAN - SPRING 2027", "language": "en",
                               "warnings": [], "source": {"url": "u", "final_url": "u"},
                               "extraction": {"method": "template:bu_standard", "ocr": False},
                               "blocks": [{"id": "b1", "type": "paragraph", "text": "Admissions open 15 Sep."}]},
        "parse_summary": {"parser": "admission_plan"}, "parser_note": None,
        "validation": {"page_outcome": "PASS"}, "removed_report_md": "# Removed from page:5546\n"}
PII = {**PAGE, "key": "page:8854", "title_slug": "merit-list", "title": "Merit List Fall 2026", "pii_blocked": True,
       "page_type": "merit_list", "removed_report_md": None,
       "extracted_document": {"doc_id": "page:8854@v1", "source": {"url": "u2"}, "title": "Merit List Fall 2026",
                              "extraction": {"method": "template:bu_standard", "content_hash": "sha256:x"},
                              "blocks": [], "pii_blocked": True, "note": "Personal data: title, link, fingerprint only."}}
SKIPPED = {**PAGE, "key": "file:big", "section": "downloads", "title_slug": "big-file", "version": None,
           "fetch_outcome": "skipped:over_50mb", "extracted_document": None}


class FakeDatabase:
    def q(self, sql, params=None):
        if sql.startswith("SELECT p.*"):
            return [PAGE, PII, SKIPPED]
        if "FROM calendar_event" in sql:
            return [{"page_key": "page:5546", "page_version": 1, "fact_number": 0, "activity": "Admissions Open"}]
        return []


def test_export_writes_the_four_files_and_the_index(tmp_path):
    root = export(FakeDatabase(), tmp_path, date(2026, 9, 30))
    folder = root / "www.bahria.edu.pk/pages/admission-plan-spring-2027__page-5546"
    assert sorted(p.name for p in folder.iterdir()) == ["extracted.md", "facts.json", "removed.md", "validation.json"]
    assert "Admissions open 15 Sep." in (folder / "extracted.md").read_text(encoding="utf-8")
    facts = json.loads((folder / "facts.json").read_text(encoding="utf-8"))
    assert facts["facts"]["calendar_event"][0]["activity"] == "Admissions Open"
    index = (root / "index.html").read_text(encoding="utf-8")
    assert "page:5546" in index and "file:big" in index and "skipped:over_50mb" in index


def test_personal_data_pages_export_title_and_note_only(tmp_path):
    root = export(FakeDatabase(), tmp_path, date(2026, 9, 30))
    text = (root / "www.bahria.edu.pk/pages/merit-list__page-8854/extracted.md").read_text(encoding="utf-8")
    assert "Merit List Fall 2026" in text and "Personal data" in text
    assert not (root / "www.bahria.edu.pk/downloads/big-file__file-big").exists()      # no version: index only
