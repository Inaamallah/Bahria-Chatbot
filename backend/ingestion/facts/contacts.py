"""Contact rows (guide §6.5, §7.3 contact): an office's or campus's phone, email or address.

Two sources:
1. The site footer's "Locations" list, read once per run (guide §6.5: "the footer's campus
   addresses are saved once, as contact rows"):
       Karachi Campus
       13 National Stadium Road, Karachi, Ph: 021 99240002-6
2. Office-directory tables on any page (Offices | Name | Ext. | Email address). The office,
   extension and email are kept; the person's name is not.
"""
from __future__ import annotations

import re
from typing import Optional

from ingestion.extract.text_cleaning import one_line
from ingestion.facts.fact_rows import ContactRow
from ingestion.facts.parsing_steps import ParseResult, campus_from_text, jsonable, match_columns

DIRECTORY_COLS = [("office", r"office|department|section|designation"), ("phone", r"ext|phone|tel|contact\s*no"),
                  ("email", r"e-?mail")]
PHONE_SPLIT_RE = re.compile(r"\b(?:ph(?:one)?|tel|uan)\b\s*[:.]?\s*", re.I)   # "Ph:", not "Phase"
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
UAN_RE = re.compile(r"\bUAN\s*[:.]?\s*([\d\s-]{7,})", re.I)


def has_directory_table(doc: dict) -> bool:
    for b in doc.get("blocks", []):
        if b["type"] == "table":
            cols = match_columns(b["header"], DIRECTORY_COLS)
            if "office" in cols and ("email" in cols or "phone" in cols):
                return True
    return False


def parse(doc: dict, source_key: str) -> ParseResult:
    res = ParseResult("contacts")
    n = 0
    for b in doc["blocks"]:
        if b["type"] != "table":
            continue
        cols = match_columns(b["header"], DIRECTORY_COLS)
        if "office" not in cols or not ({"email", "phone"} & set(cols)):
            res.tables_skipped.append({"block": b["id"], "reason": "not an office directory table: "
                                       + " | ".join(one_line(h) for h in b["header"])[:160]})
            continue
        res.tables_parsed.append(b["id"])
        res.column_map[b["id"]] = {f: b["header"][i] for f, i in cols.items()}
        for ri, row in enumerate(b["rows"]):
            def cell(f):
                return one_line(row[cols[f]]) if f in cols and cols[f] < len(row) else ""
            office = cell("office")
            if not office:
                continue
            email = EMAIL_RE.search(cell("email"))
            phone = cell("phone") or None
            flags = []
            if not email and not phone:
                flags.append("contact_details_missing")
            campus, _ = campus_from_text(office)
            m = ContactRow(office=office, campus=campus, campus_label_raw=office if campus else None,
                           phone=phone, email=email.group(0).lower() if email else None, address=None,
                           source_key=source_key, table_block=b["id"], row_index=ri, flags=flags)
            d = jsonable(m)
            d["_kind"] = "contact_row"
            res.facts.append(d)
            n += 1
    res.fact_kinds = {"contact_row": n}
    if n == 0:
        res.page_flags.append("empty_page: contacts parser found 0 rows")
    return res


def parse_footer_locations(lines: list[str], source_key: str, block_id: str = "footer") -> list[dict]:
    """The footer's 'Locations' list -> one contact row per campus (and the UAN)."""
    rows: list[dict] = []
    lines = [one_line(l) for l in lines if one_line(l)]
    try:
        start = next(i for i, l in enumerate(lines) if l.lower() == "locations") + 1
    except StopIteration:
        return rows
    i = start
    while i + 1 < len(lines):
        name, detail = lines[i], lines[i + 1]
        if re.match(r"copyright|uan\b|©", name, re.I):
            break
        parts = PHONE_SPLIT_RE.split(detail, maxsplit=1)
        address = parts[0].strip(" ,") or None
        phone = parts[1].strip() if len(parts) > 1 else None
        campus, _ = campus_from_text(name.replace(",", " "))     # "Health Sciences Campus, Karachi"
        flags = ["info:from_site_footer"] + ([] if campus else ["info:no_campus_code"])
        if phone is None:
            flags.append("phone_missing")
        m = ContactRow(office=name, campus=campus, campus_label_raw=name, phone=phone, email=None, address=address,
                       source_key=source_key, table_block=block_id, row_index=len(rows), flags=flags)
        d = jsonable(m)
        d["_kind"] = "contact_row"
        rows.append(d)
        i += 2
    uan = next((UAN_RE.search(l) for l in lines if UAN_RE.search(l)), None)
    if uan:
        m = ContactRow(office="University Access Number (UAN)", campus=None, campus_label_raw=None,
                       phone=one_line(uan.group(1)), email=None, address=None, source_key=source_key,
                       table_block=block_id, row_index=len(rows), flags=["info:from_site_footer"])
        d = jsonable(m)
        d["_kind"] = "contact_row"
        rows.append(d)
    return rows


def footer_lines(footer_el) -> Optional[list[str]]:
    """Text lines of the footer box (an element from HtmlResult.regions['footer'])."""
    if footer_el is None:
        return None
    from ingestion.extract.text_cleaning import element_text
    return element_text(footer_el).split("\n")
