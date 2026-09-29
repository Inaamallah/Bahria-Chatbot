"""The programmes, faculty and contacts parsers (built 29 Sep 2026) on saved real BU pages,
plus the office-file and data-URL extraction paths.

These are not golden tests: the candidates for tests/fixtures/*/<key>.expected.json still need a
human check (see CLAUDE.md). They pin the facts that were checked by hand when the parsers were built.
"""
from __future__ import annotations

import io
import json
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from data_collection.extraction import kind_of
from data_collection.extraction.data_url_responses import json_to_blocks
from data_collection.extraction.html_pages import extract_html
from data_collection.extraction.office_documents import extract_office, office_type
from data_collection.crawling.polite_fetcher import sniff_content_type
from data_collection.fact_parsers.contacts import footer_lines, parse_footer_locations
from data_collection.fact_parsers.faculty_directory import normalise_name
from data_collection.page_pipeline import extract_classify_parse

FX = Path(__file__).parent / "fixtures"
TODAY = date(2026, 9, 29)


def run(path: str):
    meta = json.loads((FX / path).with_suffix("").with_suffix(".meta.json").read_text(encoding="utf-8")) \
        if (FX / path).name.endswith(".html") else None
    out = extract_classify_parse((FX / path).read_bytes(), "text/html", meta["final_url"], TODAY, meta["url"])
    return out


def test_undergraduate_programme_list():
    out = run("programme-catalogue/url-home-academicroadmap-programtype-undergraduate-4601caa9.html")
    assert out["classification"].page_type == "programme_catalogue"
    rows = out["parse"]["facts"]
    assert len(rows) == 99 and {r["_kind"] for r in rows} == {"programme_row"}
    first = rows[0]
    assert (first["programme_label_raw"], first["campus"], first["department"], first["roadmap_id"],
            first["duration_years"], first["credit_hours"], first["level"]) == \
        ("BS Public Health (BSPH)", "HSI", "Community Medicine and public health", 63, 4.0, 133, "undergraduate")
    assert Counter(r["campus"] for r in rows) == {"KHI": 29, "E8": 24, "H11": 20, "LHR": 14, "HSK": 9, "IPP": 2, "HSI": 1}
    assert all(r["roadmap_id"] for r in rows)


def test_programme_detail_eligibility():
    out = run("programme-detail/url-home-academicroadmapdetails-roadmapid-63-9e59d77f.html")
    assert out["classification"].page_type == "programme_detail"
    rows = out["parse"]["facts"]
    assert [(r["qualification"], r["minimum_percent"], r["roadmap_id"]) for r in rows] == [
        ("Minimum 50% marks in HSSC or an IBCC equivalent qualification in Pre-Medical.", 50.0, 63)]


def test_faculty_directory():
    out = run("faculty-directory/faculty-index.html")
    rows = out["parse"]["facts"]
    assert len(rows) == 1041
    assert Counter(r["campus"] for r in rows) == {"KHI": 254, "HSK": 241, "E8": 240, "H11": 108, "HSI": 98,
                                                  "LHR": 59, "IPP": 41}
    assert rows[0]["profile_url"] == "https://www.bahria.edu.pk/Home/FacultyDetails?facultyId=417"
    assert not [r for r in rows if r["flags"]]


@pytest.mark.parametrize("name,norm", [("Engr. Prof. Dr. Haroon Rasheed", "haroon rasheed"),
                                       ("Brig (Retd) Prof. Dr. Parvez Asghar", "parvez asghar"),
                                       ("Dr. Phil. Hina Ghafoor", "hina ghafoor")])
def test_faculty_name_normalisation(name, norm):
    assert normalise_name(name) == norm


def test_office_directory_contacts_keep_no_person_names():
    out = run("general/page-3171.html")
    rows = out["parse"]["facts"]
    assert len(rows) == 32 and {r["_kind"] for r in rows} == {"contact_row"}
    assert (rows[0]["office"], rows[0]["phone"], rows[0]["email"]) == ("Rector", "1213", "rector@bahria.edu.pk")
    assert "name" not in rows[0] and not any("Admiral" in json.dumps(r) for r in rows)


def test_footer_locations_one_row_per_campus():
    res = extract_html((FX / "general/page-3171.html").read_bytes(), "https://www.bahria.edu.pk/x")
    rows = parse_footer_locations(footer_lines(res.regions["footer"]), "page:3171")
    campuses = {r["campus"] for r in rows if r["campus"]}
    assert campuses == {"E8", "H11", "LHR", "KHI", "IPP", "HSK", "HSI"}
    hsk = next(r for r in rows if r["campus"] == "HSK")
    assert hsk["address"] == "Adjacent to PNS Shifa, Sailor Street, DHA Phase 2, Karachi"
    assert hsk["phone"] == "+92-21-35319491-6"
    assert rows[-1]["office"].startswith("University Access Number") and rows[-1]["phone"] == "111-111-028"


def test_pages_without_these_tables_are_unchanged():
    out = run("general/campus-karachi.html")
    assert out["parse"] is None and "no parser" in out["parser_note"]


# --- office files and data URLs ------------------------------------------------------------------

def _docx() -> bytes:
    import docx
    d = docx.Document()
    d.add_heading("Admission Policy", 1)
    d.add_paragraph("Applicants must meet the eligibility rules.")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text, t.cell(1, 1).text = "Fee head", "Amount", "Admission Fee", "15,000"
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def test_docx_becomes_blocks():
    r = extract_office(_docx(), "docx")
    assert r.supported and [b["type"] for b in r.blocks] == ["heading", "paragraph", "table"]
    assert r.blocks[2]["header"] == ["Fee head", "Amount"] and r.blocks[2]["rows"] == [["Admission Fee", "15,000"]]


def test_xlsx_and_pptx_become_blocks():
    import openpyxl
    from pptx import Presentation
    wb = openpyxl.Workbook()
    wb.active.title = "Fees"
    wb.active.append(["Programme", "Total"])
    wb.active.append(["BBA", 189200])
    b = io.BytesIO()
    wb.save(b)
    r = extract_office(b.getvalue(), "xlsx")
    assert [x["type"] for x in r.blocks] == ["heading", "table"] and r.blocks[1]["rows"] == [["BBA", "189200"]]
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Orientation"
    s.placeholders[1].text = "Classes begin 14 Sep 26"
    b = io.BytesIO()
    prs.save(b)
    r = extract_office(b.getvalue(), "pptx")
    assert [x["text"] for x in r.blocks] == ["Orientation", "Classes begin 14 Sep 26"]


def test_old_binary_office_files_are_not_supported_yet():
    r = extract_office(b"\xd0\xcf\x11\xe0" + b"\0" * 100, "doc")
    assert not r.supported and r.warnings == ["type_not_supported_yet:doc"]


def test_office_type_detection():
    docx_ct = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert kind_of(docx_ct) == "office"                    # was "html" before: the type contains "xml"
    assert sniff_content_type("application/octet-stream", b"PK\x03\x04rest", "https://x/a/Form.DOCX") == docx_ct
    assert office_type("application/octet-stream", "https://x/a/list.xls") == "xls"
    assert kind_of("text/html; charset=utf-8") == "html" and kind_of("application/json") == "data"


def test_json_data_url_becomes_blocks():
    blocks, warnings = json_to_blocks(json.dumps({"title": "Dates to Remember", "items": [
        {"date": "01-Oct-2026", "event": "<b>BUET</b> Fall"}, {"date": "15-Oct-2026", "event": "Classes begin"}]}).encode())
    assert not warnings
    assert blocks[0]["text"] == "title: Dates to Remember"
    table = next(b for b in blocks if b["type"] == "table")
    assert table["header"] == ["date", "event"] and table["rows"][0] == ["01-Oct-2026", "BUET Fall"]
