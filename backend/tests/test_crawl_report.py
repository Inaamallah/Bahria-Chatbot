"""The crawl report's plain-English answer to "was this link parsed?", and the warnings it shows."""
from __future__ import annotations

from data_collection.crawl_report.report_data import _error_kind, page_notes, page_status, type_label


def page(**kw) -> dict:
    return {"fetch_outcome": "ok", "page_type": "general", "pii_blocked": False, "duplicate_of": None,
            "parse_summary": None, "parser_note": None, "pii_reasons": None, "validation": None, "not_tested": [], **kw}


def test_parsed_page_lists_what_was_found():
    p = page(page_type="fee_structure", parse_summary={"parser": "fees", "fact_kinds": {"fee_row": 0, "charge_row": 8}})
    assert page_status(p) == ("parsed", "8 other charges (fines, service fees)")
    p = page(page_type="faculty_directory", parse_summary={"parser": "faculty", "fact_kinds": {"faculty_row": 1}})
    assert page_status(p) == ("parsed", "1 faculty member")


def test_parser_that_found_nothing():
    p = page(page_type="contact", parse_summary={"parser": "contacts", "fact_kinds": {"contact_row": 0}})
    assert page_status(p) == ("parsed_nothing_found", "The contacts parser ran but found nothing")


def test_reasons_for_not_parsing():
    assert page_status(page()) == ("text_only", "Text saved; no parser for general pages")
    assert page_status(page(page_type="news_event"))[1] == "Text saved; no parser for news / event pages"
    assert page_status(page(pii_blocked=True, pii_reasons=["177 enrolment-number patterns"])) == (
        "personal_data", "Personal data (177 enrolment-number patterns): only the title and link were kept")
    assert page_status(page(duplicate_of="page:1"))[0] == "duplicate"
    assert page_status(page(fetch_outcome="skipped:over_50mb")) == ("not_downloaded", "Not downloaded: file over 50 MB")
    assert page_status(page(page_type="image", parser_note="image inside page:2: no_text_found_skipped")) == (
        "text_only", "Image inside a page; no text in it")


def test_personal_data_wins_over_a_parser_result():
    p = page(pii_blocked=True, parse_summary={"parser": "fees", "fact_kinds": {"fee_row": 3}})
    assert page_status(p)[0] == "personal_data"


def test_notes_keep_what_matters_and_drop_internals():
    reasons = [
        {"check": "First version of a new critical page", "detail": "one-time human approval", "outcome": "PASS WITH FLAG"},
        {"check": "Page does not need JavaScript", "detail": "needs_js: empty_section", "outcome": "PASS WITH FLAG"},
        {"check": "Main content from the template rule (not the fallback)", "detail": "fallback used", "outcome": "PASS WITH FLAG"},
        {"check": "Missing values", "detail": "11 row(s) with missing values — answer adds 'please confirm'", "outcome": "PASS WITH FLAG"},
        {"check": "Empty page (0 rows on a watched page)", "detail": "empty_page: fee parser found 0 fee rows — keep", "outcome": "QUARANTINE"},
        {"check": "Maths adds up", "detail": "all fee rows add up", "outcome": "PASS"},
    ]
    p = page(validation={"page_reasons": reasons}, not_tested=["ocrmypdf_failed: out.pdf (offset 1)\nWARNING"])
    assert page_notes(p, "parsed") == ["11 row(s) with missing values", "fee parser found 0 fee rows",
                                       "Scanned PDF: its text could not be read (OCR failed)"]
    # "found nothing" is already the answer, so the empty-page warning is not repeated
    assert "fee parser found 0 fee rows" not in page_notes(p, "parsed_nothing_found")


def test_fallback_is_only_mentioned_on_an_important_page():
    r = {"check": "Main content from the template rule (not the fallback)", "detail": "fallback used on an important page",
         "outcome": "QUARANTINE"}
    assert page_notes(page(validation={"page_reasons": [r]}), "parsed_nothing_found") == [
        "Unusual layout on an important page: check that the right text was read"]


def test_a_redirect_that_stops_is_a_redirect_outside_the_crawl():
    assert _error_kind(301, None) == "redirected outside the crawl"
    assert _error_kind(None, "redirect_refused:other_subdomain") == "redirected outside the crawl"
    assert _error_kind(404, "http_404") == "404"


def test_type_label():
    assert type_label("application/pdf", "fee_structure") == "PDF · Fee structure"
    assert type_label("image/png", "image") == "Image"
    assert type_label("text/html; charset=utf-8", None) == "Web page"
