"""A5 parse: page type -> parser (guide §6.7 table)."""
from __future__ import annotations

from datetime import date
from typing import Optional

from ingestion.facts import academic_calendar, admission_plan, contacts, faculty_directory, fee_structure, programmes
from ingestion.facts.parsing_steps import ParseResult

NOT_BUILT: dict[str, str] = {
    "faculty_profile": "no parser for a single teacher's profile page yet (text search only)",
}


def run_parser(page_type: str, doc: dict, source_key: str, terms: list[str], today: date) -> tuple[Optional[ParseResult], Optional[str]]:
    """Returns (result, reason_if_no_parser)."""
    if page_type == "fee_structure":
        return fee_structure.parse(doc, source_key, terms), None
    if page_type == "academic_calendar":
        return academic_calendar.parse(doc, source_key, terms, today), None
    if page_type == "admission_plan":
        return admission_plan.parse(doc, source_key, terms, today), None
    if page_type == "programme_catalogue":
        return programmes.parse_catalogue(doc, source_key), None
    if page_type == "programme_detail":
        return programmes.parse_detail(doc, source_key), None
    if page_type == "faculty_directory":
        return faculty_directory.parse(doc, source_key), None
    if page_type == "contact" or contacts.has_directory_table(doc):
        # contact pages, and any page with an office-directory table (e.g. "Office Directory")
        return contacts.parse(doc, source_key), None
    if page_type in NOT_BUILT:
        return None, NOT_BUILT[page_type]
    return None, f"no parser for page type '{page_type}' (text search only)"
