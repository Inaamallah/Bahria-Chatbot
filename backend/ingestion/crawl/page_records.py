"""One processed page (a PageResult) -> the rows written for it: page, page_version and fact rows.

pii_blocked pages keep only the title, the link and the fingerprint: their extracted document
is reduced to that, they get no facts, and their raw file is never stored.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date
from typing import Optional

from ingestion.page_pipeline import PageResult

FACT_TABLE = {"fee_row": "fee_row", "charge_row": "allied_charge", "calendar_row": "calendar_event",
              "admission_plan_row": "calendar_event", "programme_row": "offering",
              "eligibility_row": "eligibility_rule", "faculty_row": "faculty_member", "contact_row": "contact"}


def version_number(pr: PageResult) -> Optional[int]:
    m = re.search(r"@v(\d+)$", (pr.doc or {}).get("doc_id", ""))
    return int(m.group(1)) if m else None


def reduced_document(doc: dict, reasons: list[str]) -> dict:
    """Title, link and fingerprint only (personal data: never searchable, guide §6.9)."""
    return {"doc_id": doc["doc_id"], "source": {k: v for k, v in doc["source"].items() if k != "raw_snapshot"},
            "extraction": {"method": doc["extraction"]["method"], "content_hash": doc["extraction"]["content_hash"]},
            "title": doc.get("title"), "language": doc.get("language"), "blocks": [],
            "pii_blocked": True, "pii_reasons": reasons,
            "note": "Personal data (e.g. a list of names): only the title, the link and the fingerprint are kept. "
                    "The raw file was not stored."}


def classification_summary(pr: PageResult) -> Optional[dict]:
    cl = pr.classification
    if cl is None:
        return None
    return {"page_type": cl.page_type, "score": cl.score, "runner_up": cl.runner_up,
            "runner_up_score": cl.runner_up_score, "signals": cl.signals, "terms": cl.terms,
            "term_status": cl.term_status, "pii_blocked": cl.pii_blocked, "pii_reasons": cl.pii_reasons,
            "notes": cl.notes}


def parse_summary(pr: PageResult) -> Optional[dict]:
    if pr.parse is None:
        return None
    return {k: v for k, v in pr.parse.items() if k != "facts"}


def _iso_date(s: str) -> Optional[date]:
    try:
        return date.fromisoformat(s) if s and len(s) == 10 else None
    except ValueError:
        return None


def fact_rows(pr: PageResult, key: str, version: int, programme_id=None,
              extra_facts: Optional[list[dict]] = None) -> dict[str, list[dict]]:
    """Facts grouped by table, each with its validation outcome. `programme_id(title, level,
    duration, create)` links rows to the programme table."""
    facts = list((pr.parse or {}).get("facts", []))
    rows_v = {r["index"]: r for r in (pr.validation.rows if pr.validation else [])}
    term_status = pr.classification.term_status if pr.classification else None
    out: dict[str, list[dict]] = {}
    for i, f in enumerate(facts + list(extra_facts or [])):
        kind = f.get("_kind")
        table = FACT_TABLE.get(kind)
        if table is None:
            continue
        v = rows_v.get(i, {}) if i < len(facts) else {}
        flags = list(f.get("flags", []))
        common = {"page_key": key, "page_version": version, "fact_number": i, "table_block": f.get("table_block"),
                  "row_index": f.get("row_index"), "flags": flags,
                  "validation_outcome": v.get("outcome", "PASS WITH FLAG" if [x for x in flags if not x.startswith("info:")]
                                                  else "PASS"),
                  "validation_reasons": v.get("reasons", [x for x in flags if not x.startswith("info:")]),
                  "validation_info": v.get("info", [x[5:] for x in flags if x.startswith("info:")])}
        if kind == "fee_row":
            row = {k: f.get(k) for k in ("programme_label_raw", "programme", "section", "campus_codes", "campus_label_raw",
                                         "duration_years", "per_credit_hour", "first_sem_credit_hours",
                                         "first_sem_tuition", "misc_per_semester", "total_per_semester", "terms",
                                         "raw", "footnotes")}
            row["term_status"] = term_status
            row["programme_id"] = programme_id(f.get("programme") or f["programme_label_raw"], create=False) \
                if programme_id else None
        elif kind == "charge_row":
            row = {k: f.get(k) for k in ("fee_head", "amount", "amount_raw", "extra", "split_from_multiline", "terms")}
        elif kind in ("calendar_row", "admission_plan_row"):
            d = f.get("date") or {}
            full = [x for x in (_iso_date(s) for s in d.get("dates", [])) if x]
            row = {"kind": "academic_calendar" if kind == "calendar_row" else "admission_plan",
                   "campus": f.get("campus"), "campus_label_raw": f.get("campus_label_raw"), "section": f.get("section"),
                   "programme": f.get("programme"), "term": f.get("term"), "activity": f.get("activity"),
                   "dates": d.get("dates", []), "first_date": min(full) if full else None,
                   "last_date": max(full) if full else None, "date_kind": d.get("date_kind"),
                   "date_status": d.get("status"), "qualifier": d.get("qualifier"), "year_known": d.get("year_known"),
                   "weekday_raw": d.get("weekday_raw"), "day_raw": f.get("day_raw"),
                   "weekday_check": f.get("weekday_check"), "raw_text": d.get("raw_text"), "timing": f.get("timing"),
                   "caption_raw": f.get("caption_raw"), "extra": f.get("extra")}
        elif kind == "programme_row":
            row = {k: f.get(k) for k in ("programme_label_raw", "campus", "campus_label_raw", "department",
                                         "roadmap_id", "duration_years", "credit_hours", "detail_url")}
            row["programme_id"] = programme_id(f["programme_label_raw"], f.get("level"), f.get("duration_years"),
                                               create=True) if programme_id else None
        elif kind == "eligibility_row":
            row = {k: f.get(k) for k in ("programme_label_raw", "qualification", "minimum_percent", "note")}
            row["programme_id"] = programme_id(f["programme_label_raw"], create=False) \
                if programme_id and f.get("programme_label_raw") else None
        elif kind == "faculty_row":
            row = {k: f.get(k) for k in ("name", "normalised_name", "designation", "department", "campus",
                                         "campus_label_raw", "profile_url")}
        else:  # contact_row
            row = {k: f.get(k) for k in ("office", "campus", "campus_label_raw", "phone", "email", "address")}
        out.setdefault(table, []).append({**row, **common})
    return out


def sha256_of(data: Optional[bytes]) -> Optional[str]:
    return hashlib.sha256(data).hexdigest() if data is not None else None
