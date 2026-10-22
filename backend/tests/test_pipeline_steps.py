"""Unit tests on small synthetic pages shaped like the real BU findings (Appendix A).

These do not replace the golden tests on saved real pages (test_golden_parser_fixtures.py).
"""
from __future__ import annotations

from datetime import date

import pytest
from bs4 import BeautifulSoup

from ingestion.crawl.page_keys import canonical_key, safe_name
from ingestion.classify.classify_page import classify, term_status
from ingestion.facts.bu_date_grammar import parse_bu_date, timing, weekday_check
from ingestion.extract import content_hash
from ingestion.extract.html_pages import extract_html, strip_private
from ingestion.extract.html_tables import table_block
from ingestion.crawl.polite_fetcher import url_refusal
from ingestion.facts import run_parser
from ingestion.facts.admission_plan import parse_caption

TODAY = date(2026, 9, 28)
FOOTER = """
<div class="content_container"><div class="container-fluid footer_page">
  <p>Bahria University Karachi Campus, 13 National Stadium Road</p>
  <p>Islamabad E-8 Campus, Shangrila Road, Sector E-8</p><p>UAN 111-111-028</p>
  <p>© Copyright Bahria University. All rights reserved.</p>{extra}
</div></div>"""
HEADER = """<div class="contentpage"><ul><li><a href="/">Home</a></li><li><a href="/a">Admissions</a></li>
<li><a href="/b">Academics</a></li><li><a href="/c">Research</a></li></ul></div>"""


def page(main: str, extra_footer: str = "") -> str:
    return f"<html><head><title>BU</title><script>var x=1;</script></head><body>{HEADER}" \
           f"<div class='container-fluid'>{main}</div>{FOOTER.format(extra=extra_footer)}</body></html>"


FEE_MAIN = """
<h1>Fee Structure Fall - 2026 &amp; Spring - 2027</h1>
<table>
<tr><th>S.No</th><th>Program (s)</th><th>Campus</th><th>Years</th><th>Tuition fee (Per Cr. Hr.)</th>
<th>1st Semester Credit Hours</th><th>1st Semester Tuition Fee</th><th>*** Misc. Charges per Semester</th>
<th>Total Fee Per Semester</th></tr>
<tr><td rowspan="2">1</td><td rowspan="2">BBA</td><td>ISB</td><td>4.0 Years</td><td>9,900</td><td>18</td>
<td>178,200</td><td>11,000</td><td>189,200</td></tr>
<tr><td>LHR/KHI</td><td>4.0 Years</td><td>8,888</td><td>18</td><td>159,984</td><td>11,000</td><td>170,984</td></tr>
<tr><td>12</td><td>BS (CS)</td><td>ISB/LHR/KHI</td><td>4.0 Years</td><td>10,063</td><td>17</td><td>171,071</td>
<td>14,000</td><td>185,071</td></tr>
<tr><td>13</td><td>BS (Clinical Psychology)</td><td>LHR</td><td>4.0 Years</td><td>9,000</td><td>15</td><td>135,000</td>
<td></td><td>135,000</td></tr>
<tr><td>14</td><td>PG Diploma in Generative AI</td><td></td><td>1.0 Years</td><td>12,000</td><td>9</td><td>108,000</td>
<td>5,000</td><td>113,000</td></tr>
</table>
<p>*** Misc. charges includes Student Club Fee, Registration Fee, Library Fee.</p>
<table><tr><th>Fee Head</th><th>Amount</th></tr>
<tr><td>Admission Fee<br>Admission Fee (PG Diploma in Generative AI)</td><td>15,000<br>10,000</td></tr>
<tr><td>Security Deposit</td><td>10,000</td></tr></table>
"""


def fee_parse():
    res = extract_html(page(FEE_MAIN), "https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=4666&websiteId=1")
    doc = {"title": res.title, "blocks": strip_private(res.blocks)}
    cl = classify(res.title, doc["blocks"], "https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=4666", TODAY)
    parsed, _ = run_parser(cl.page_type, doc, "page:4666", [t["term"] for t in cl.terms], TODAY)
    return res, cl, parsed


# --- A1 / A2 -----------------------------------------------------------------

@pytest.mark.parametrize("url,why", [
    ("https://cms.bahria.edu.pk/Logins/Student", "blocked_host"),
    ("https://www.bahria.edu.pk/Logins/x", "blocked_path"),
    ("https://heyzine.com/flip-book/abc", "blocked_host"),
    ("https://www.youtube.com/watch?v=1", "blocked_host"),
    ("https://example.com/", "host_not_allowed"),
    ("https://www.bahria.edu.pk/content/video.mp4", "video_or_audio"),
])
def test_refused(url, why):
    assert why in (url_refusal(url) or "")


def test_allowed():
    assert url_refusal("https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=4666&websiteId=1") is None
    assert url_refusal("https://int.bahria.edu.pk/") is None


@pytest.mark.parametrize("url,key", [
    ("https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=10127&websiteId=1", "page:10127"),
    ("https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=5546&WebsiteID=1", "page:5546"),
    ("https://www.bahria.edu.pk/Home/AdmissionRoadmapDetails?roadmapId=41", "roadmap:41"),
    ("https://www.bahria.edu.pk/home/campus?campus=karachi", "campus:karachi"),
    ("https://www.bahria.edu.pk/Home/Faculty", "faculty:index"),
    ("https://www.bahria.edu.pk/home/faculty", "faculty:index"),
    ("https://www.bahria.edu.pk/content/Downloads/123.pdf", "file:123"),
])
def test_canonical_key(url, key):
    assert canonical_key(url) == key


def test_safe_name_windows():
    assert safe_name("page:5546") == "page-5546"
    assert safe_name("url:/page/jobspage?jobcontentid=1") == "url-page-jobspage-jobcontentid-1-937b12cf"


# --- A3 extract ----------------------------------------------------------------

def test_template_rule_takes_direct_child_not_footer_box():
    res = extract_html(page(FEE_MAIN), "https://www.bahria.edu.pk/x")
    assert res.method == "template:bu_standard"
    text = " ".join(b.get("text", "") for b in res.blocks)
    assert "Shangrila" not in text and "Copyright" not in text
    assert res.title == "Fee Structure Fall - 2026 & Spring - 2027"


def test_grid_builder_rowspan_and_br():
    soup = BeautifulSoup(FEE_MAIN, "lxml")
    b = table_block(soup.find("table"), "t1")
    assert b["rows"][1][:3] == ["1", "BBA", "LHR/KHI"]          # completed from the row above
    assert [1, 0] in b["grid_meta"]["copied"] and [1, 1] in b["grid_meta"]["copied"]
    b2 = table_block(soup.find_all("table")[1], "t2")
    assert b2["rows"][0][1] == "15,000\n10,000"                  # <br> kept as a line break


def test_unknown_layout_goes_to_fallback():
    html = "<html><body><div class='libwrap'><h1>Library</h1><p>" + "The library is open from 8 to 8. " * 20 + \
           "</p></div><div class='footer'>Visitors: 12345</div></body></html>"
    res = extract_html(html, "https://www.bahria.edu.pk/page/PageTemplate5?pageContentId=1")
    assert res.method == "fallback:trafilatura"
    assert "no_template_match" in res.warnings


def test_near_empty_page_flagged():
    res = extract_html(page("<h1>Admission Plan – Fall 2026</h1>"), "https://www.bahria.edu.pk/x")
    assert any(w.startswith("failed_safety_checks") for w in res.warnings)
    assert "very_little_text" in res.warnings
    assert res.needs_js


def test_footer_counter_does_not_change_fingerprint():
    a = extract_html(page(FEE_MAIN, "<p>Visitors: 1001</p>"), "https://www.bahria.edu.pk/x")
    b = extract_html(page(FEE_MAIN, "<p>Visitors: 1002</p>"), "https://www.bahria.edu.pk/x")
    assert content_hash(strip_private(a.blocks)) == content_hash(strip_private(b.blocks))


def test_menu_inside_main_is_nav():
    main = "<h1>How to apply</h1><ul><li><a href='/1'>How to apply</a></li><li><a href='/2'>Scholarships</a></li>" \
           "<li><a href='/3'>Fee structure</a></li><li><a href='/4'>Admission plan</a></li></ul>" + \
           "<p>" + "Apply online through the admission portal before the deadline. " * 5 + "</p>"
    res = extract_html(page(main), "https://www.bahria.edu.pk/x")
    assert [b["type"] for b in res.blocks][:3] == ["heading", "nav", "paragraph"]


# --- A4 classify ---------------------------------------------------------------

def test_classify_fee_page_and_terms():
    _, cl, _ = fee_parse()
    assert cl.page_type == "fee_structure"
    assert [(t["term"], t["status"]) for t in cl.terms] == [("Fall 2026", "current"), ("Spring 2027", "upcoming")]
    assert not cl.pii_blocked


def test_term_status():
    assert term_status("spring", 2026, TODAY) == "archived"
    assert term_status("fall", 2025, TODAY) == "archived"


def test_merit_list_is_public_and_kept_unless_blocking_is_switched_on(monkeypatch):
    rows = "".join(f"<tr><td>{i}</td><td>Student {i}</td><td>Father {i}</td><td>{70 + i % 20}</td></tr>" for i in range(30))
    html = page(f"<h1>Merit List BS (CS) Fall 2026</h1><table><tr><th>S.No</th><th>Name</th><th>Father Name</th>"
                f"<th>Aggregate</th></tr>{rows}</table>")
    res = extract_html(html, "https://www.bahria.edu.pk/x")
    cl = classify(res.title, strip_private(res.blocks), "https://www.bahria.edu.pk/x", TODAY)
    # owner's rule: what BU publishes openly is public, so a merit list is kept and chunked
    assert cl.page_type == "merit_list" and not cl.pii_blocked and cl.pii_reasons
    monkeypatch.setattr("ingestion.settings.BLOCK_PERSONAL_DATA_PAGES", True)
    assert classify(res.title, strip_private(res.blocks), "https://www.bahria.edu.pk/x", TODAY).pii_blocked


def test_cnic_numbers_are_hidden_but_names_and_marks_stay():
    from ingestion.extract.text_cleaning import hide_cnic_numbers
    blocks = [{"id": "b1", "type": "paragraph", "text": "Ali Khan, CNIC 35202-1234567-1, merit 3"},
              {"id": "b2", "type": "table", "header": ["Name", "CNIC", "Marks"], "caption": None,
               "rows": [["Sara", "3520212345671", "88"], ["Omar", "42101-7654321-9", "91"]]},
              {"id": "b3", "type": "table", "header": ["Name", "Phone"], "caption": None, "rows": [["Office", "0519260002123"]]}]
    assert hide_cnic_numbers(blocks, "[CNIC hidden]") == 3
    assert blocks[0]["text"] == "Ali Khan, CNIC [CNIC hidden], merit 3"
    assert blocks[1]["rows"] == [["Sara", "[CNIC hidden]", "88"], ["Omar", "[CNIC hidden]", "91"]]
    assert blocks[2]["rows"] == [["Office", "0519260002123"]]          # 13 digits outside a CNIC column are left alone


# --- A5 parse: fees ----------------------------------------------------------

def test_fee_rows():
    _, _, p = fee_parse()
    fees = [f for f in p.facts if f["_kind"] == "fee_row"]
    assert len(fees) == 5
    bba2 = fees[1]
    assert (bba2["programme_label_raw"], bba2["campus_codes"], bba2["per_credit_hour"]) == ("BBA", ["LHR", "KHI"], 8888)
    cs = next(f for f in fees if f["programme_label_raw"] == "BS (CS)")
    assert cs["programme"] == "BS Computer Science"
    assert (cs["per_credit_hour"], cs["first_sem_credit_hours"], cs["first_sem_tuition"],
            cs["misc_per_semester"], cs["total_per_semester"]) == (10063, 17, 171071, 14000, 185071)
    assert not [x for x in cs["flags"] if not x.startswith("info:")]
    psy = next(f for f in fees if "Clinical" in f["programme_label_raw"])
    assert psy["misc_per_semester"] is None and "misc_empty" in psy["flags"]
    dip = next(f for f in fees if "Diploma" in f["programme_label_raw"])
    assert "campus_missing" in dip["flags"]


def test_footnote_attached_to_misc_column():
    _, _, p = fee_parse()
    fn = next(iter(p.footnotes.values()))
    assert fn["misc_per_semester"].startswith("*** Misc. charges includes")


def test_two_value_cell_becomes_two_rows():
    _, _, p = fee_parse()
    ch = [f for f in p.facts if f["_kind"] == "charge_row"]
    split = [(f["fee_head"], f["amount"]) for f in ch if f["split_from_multiline"]]
    assert split == [("Admission Fee", 15000), ("Admission Fee (PG Diploma in Generative AI)", 10000)]


# --- dates -------------------------------------------------------------------

@pytest.mark.parametrize("text,dates,status,qual,known", [
    ("16 Mar 26", ["2026-03-16"], "confirmed", None, True),
    ("20 Jun & 25 Jul 26", ["2026-06-20", "2026-07-25"], "confirmed", None, True),
    ("18 Nov & 19 Dec 26", ["2026-11-18", "2026-12-19"], "confirmed", None, True),
    ("w.e.f 24-Oct-2026", ["2026-10-24"], "confirmed", "with_effect_from", True),
    ("As convenient", [], "tbd", None, True),
    ("-", [], "none", None, True),
    ("01-Mar", ["--03-01"], "confirmed", None, False),
    ("16-20 Mar 26", ["2026-03-16", "2026-03-20"], "confirmed", None, True),
    ("15-Sep-2026 Tuesday", ["2026-09-15"], "confirmed", None, True),
])
def test_bu_date_grammar(text, dates, status, qual, known):
    f = parse_bu_date(text)
    assert (f.dates, f.status, f.qualifier, f.year_known) == (dates, status, qual, known)


def test_range_kind_and_weekday():
    assert parse_bu_date("16-20 Mar 26").date_kind == "range"
    assert weekday_check("2026-09-15", "Tuesday") == "pass"
    assert weekday_check("2026-09-15", "Monday") == "fail"


def test_no_year_is_never_upcoming():
    assert timing(parse_bu_date("08-Apr"), TODAY) == "unknown"


# --- A5 parse: calendar and admission plan ---------------------------------------

CAL_MAIN = """<h1>Academic Calendar</h1>
<div class="card"><div class="card-header"><button data-toggle="collapse">Activities/ Events — BUIC (E-8)</button></div>
<div class="collapse"><table><tr><th>S.No</th><th>Academic Activity</th><th>Fall 2026</th><th>Spring 2027</th></tr>
<tr><td>1</td><td>BU Entrance Test (BUET)</td><td>20 Jun &amp; 25 Jul 26</td><td>18 Nov &amp; 19 Dec 26</td></tr>
<tr><td>2</td><td>Orientation</td><td>As convenient</td><td>-</td></tr></table></div></div>
<div class="card"><div class="card-header"><button data-toggle="collapse">Activities/ Events — BUKC</button></div>
<div class="collapse"><table><tr><th>S.No</th><th>Academic Activity</th><th>Fall 2026</th></tr>
<tr><td>1</td><td>Classes begin</td><td>14 Sep 26</td></tr></table></div></div>"""


def test_calendar_campus_from_button():
    res = extract_html(page(CAL_MAIN), "https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=3172")
    doc = {"title": res.title, "blocks": strip_private(res.blocks)}
    p, _ = run_parser("academic_calendar", doc, "page:3172", ["Fall 2026"], TODAY)
    rows = p.facts
    assert {r["campus"] for r in rows} == {"E8", "KHI"}
    buet = [r for r in rows if r["activity"].startswith("BU Entrance") and r["term"] == "Fall 2026"][0]
    assert buet["date"]["dates"] == ["2026-06-20", "2026-07-25"] and buet["timing"] == "past"
    spring = [r for r in rows if r["activity"].startswith("BU Entrance") and r["term"] == "Spring 2027"][0]
    assert spring["timing"] == "upcoming"
    orient = [r for r in rows if r["activity"] == "Orientation"]
    assert [r["date"]["status"] for r in orient] == ["tbd"]          # "-" in Spring = no event


def test_admission_caption_and_weekday():
    cap = parse_caption("Doctor of Physical Therapy (DPT) Programme for Spring 2027 semester at BUHS-CK")
    assert (cap["programme"], cap["term"], cap["campus"]) == ("Doctor of Physical Therapy (DPT)", "Spring 2027", "HSK")
    main = """<h1>Admission Plan Spring 2027</h1><table>
    <tr><td colspan="4">Doctor of Physical Therapy (DPT) Programme for Spring 2027 semester at BUHS-CK</td></tr>
    <tr><th>S.No</th><th>Activity</th><th>Date</th><th>Day</th></tr>
    <tr><td>1</td><td>BUET at BUKC</td><td>w.e.f 24-Oct-2026</td><td>Saturday</td></tr>
    <tr><td>2</td><td>Classes commence</td><td>15-Feb-2027</td><td>Monday</td></tr></table>"""
    res = extract_html(page(main), "https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=5546")
    doc = {"title": res.title, "blocks": strip_private(res.blocks)}
    p, _ = run_parser("admission_plan", doc, "page:5546", ["Spring 2027"], TODAY)
    r0 = p.facts[0]
    assert (r0["programme"], r0["term"], r0["campus"]) == ("Doctor of Physical Therapy (DPT)", "Spring 2027", "HSK")
    assert r0["date"]["dates"] == ["2026-10-24"] and r0["date"]["qualifier"] == "with_effect_from"
    assert [r["weekday_check"] for r in p.facts] == ["pass", "pass"]


def test_nested_junk_tags_do_not_crash():
    html = page("<h1>T</h1><noscript><iframe src='https://x'></iframe><img src='a.png'></noscript><p>" + "text " * 40 + "</p>")
    res = extract_html(html, "https://www.bahria.edu.pk/x")
    assert res.method == "template:bu_standard"


def test_a_teachers_own_page_is_a_faculty_profile_not_the_directory():
    profile = [{"id": "b1", "type": "heading", "level": 1, "text": "SADIA SHERAZI"},
               {"id": "b2", "type": "table", "header": ["PERSONAL INFORMATION"], "caption": None,
                "rows": [["sadia@bahria.edu.pk"], ["Phone Ext.", "+92219924002-6"]]},
               {"id": "b3", "type": "table", "header": ["QUALIFICATION"], "caption": None,
                "rows": [["Degree", "Passing Year", "Majors", "University"], ["MS", "2022", "Shipping", "Bahria University"]]}]
    cl = classify("Bahria University", profile, "https://www.bahria.edu.pk/Home/FacultyDetails?facultyId=10", date(2026, 10, 1))
    assert cl.page_type == "faculty_profile"
    # a profile the backup reader flattened to plain text is still recognised by its link
    flat = [{"id": "b1", "type": "paragraph", "text": "PhD 2018 Computer Science"}]
    assert classify("Bahria University", flat, "https://www.bahria.edu.pk/Home/FacultyDetails?facultyId=956",
                    date(2026, 10, 1)).page_type == "faculty_profile"
    result, note = run_parser("faculty_profile", {"blocks": profile}, "url:/home/facultydetails?facultyid=10", [], date(2026, 10, 1))
    assert result is None and "profile" in note


def test_the_faculty_list_is_still_the_directory():
    listing = [{"id": "b1", "type": "heading", "level": 1, "text": "Faculty Members"},
               {"id": "b2", "type": "table", "caption": None,
                "header": ["Name", "Campus", "Department", "Designation", "Research Areas"],
                "rows": [["Dr. A", "BUKC", "Computer Science", "Professor", "AI"]]}]
    assert classify("Faculty Members", listing, "https://www.bahria.edu.pk/Home/Faculty", date(2026, 10, 1)).page_type == "faculty_directory"
