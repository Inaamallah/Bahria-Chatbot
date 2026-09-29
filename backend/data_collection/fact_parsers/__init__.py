"""A5 parse: page type -> parser (guide §6.7 table)."""
from __future__ import annotations

from datetime import date
from typing import Optional

from . import academic_calendar, admission_plan, fee_structure
from .parsing_steps import ParseResult

NOT_BUILT = {
    "programme_detail": "parser not built yet (programmes.py)",
    "programme_catalogue": "parser not built yet (programmes.py)",
    "faculty_directory": "parser not built yet (faculty.py)",
    "contact": "parser not built yet (contacts.py)",
}


def run_parser(page_type: str, doc: dict, source_key: str, terms: list[str], today: date) -> tuple[Optional[ParseResult], Optional[str]]:
    """Returns (result, reason_if_no_parser)."""
    if page_type == "fee_structure":
        return fee_structure.parse(doc, source_key, terms), None
    if page_type == "academic_calendar":
        return academic_calendar.parse(doc, source_key, terms, today), None
    if page_type == "admission_plan":
        return admission_plan.parse(doc, source_key, terms, today), None
    if page_type in NOT_BUILT:
        return None, NOT_BUILT[page_type]
    return None, f"no parser for page type '{page_type}' (text search only)"
