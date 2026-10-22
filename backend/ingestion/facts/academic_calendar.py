"""academic_calendar parser (guide §6.8 steps 6-7).

The campus is not inside the table: it is on the collapsible button above it
("Activities/ Events — BUIC (E-8)"). The parser carries the last heading or
button it passed into each table and stamps that campus on every row.
"""
from __future__ import annotations

import re
from datetime import date

from ingestion.classify.classify_page import TERM_RE
from ingestion.facts.bu_date_grammar import parse_bu_date, timing
from ingestion.extract.text_cleaning import one_line
from ingestion.facts.fact_rows import CalendarRow
from ingestion.facts.parsing_steps import (ParseResult, campus_from_text, context_headings, is_section_row, jsonable,
                     match_columns)

DATE_ATOM_HINT = re.compile(r"\d{1,2}[\s\-/.]*[A-Za-z]{3}|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}")


def _term_label(text: str):
    m = TERM_RE.search(text or "")
    if not m:
        return None
    y = int(m.group(2))
    return f"{m.group(1).title()} {2000 + y if y < 100 else y}"


def date_cell_text(cell: str) -> str:
    """Several lines that are each a date form a list; otherwise the lines are one phrase."""
    lines = [l for l in cell.split("\n") if l.strip()]
    if len(lines) > 1 and all(DATE_ATOM_HINT.search(l) for l in lines):
        return " & ".join(lines)
    return " ".join(lines)


def parse(doc: dict, source_key: str, terms: list[str], today: date) -> ParseResult:
    res = ParseResult("calendar")
    ctx = context_headings(doc["blocks"])
    page_title = doc.get("title") or ""
    n = 0
    for b in doc["blocks"]:
        if b["type"] != "table":
            continue
        cols = match_columns(b["header"], [("activity", r"activit|event|description|particular")])
        term_cols = {i: _term_label(h) for i, h in enumerate(b["header"]) if _term_label(h)}
        date_col = match_columns(b["header"], [("date", r"\bdates?\b|schedule|timeline")]).get("date")
        if "activity" not in cols or not (term_cols or date_col is not None):
            res.tables_skipped.append({"block": b["id"], "reason": "no activity + term/date columns: "
                                       + " | ".join(one_line(h) for h in b["header"])[:160]})
            continue
        res.tables_parsed.append(b["id"])
        heads = ctx.get(b["id"], [])
        # hidden context: nearest heading/button that names a campus, then caption, then title
        campus, label, note = None, None, None
        for t in list(reversed(heads)) + [b.get("caption") or "", page_title]:
            code, nt = campus_from_text(t)
            if code:
                campus, label, note = code, t, nt
                break
        section = heads[-1] if heads else None
        res.column_map[b["id"]] = {"activity": b["header"][cols["activity"]],
                                   **{f"term:{t}": b["header"][i] for i, t in term_cols.items()},
                                   **({"date": b["header"][date_col]} if date_col is not None else {})}
        if note:
            res.notes.append(f"{b['id']}: campus '{campus}' from '{label}': {note}")
        row_term = None
        for ri, row in enumerate(b["rows"]):
            if is_section_row(b, ri):
                row_term = _term_label(row[0]) or row_term
                continue
            activity = one_line(row[cols["activity"]])
            if not activity:
                continue
            targets = list(term_cols.items()) if term_cols else [
                (date_col, row_term or _term_label(section or "") or (terms[0] if len(terms) == 1 else None))]
            for ci, term in targets:
                cell = row[ci] if ci < len(row) else ""
                fact = parse_bu_date(date_cell_text(cell))
                if fact.status == "none":
                    continue
                flags = []
                if fact.status == "unparsed":
                    flags.append("date_unparsed")
                if not fact.year_known:
                    flags.append("info:year_unknown_never_upcoming")
                if campus is None:
                    flags.append("campus_missing")
                if term is None:
                    flags.append("term_missing")
                tm = timing(fact, today)
                if tm == "past":
                    flags.append("info:past_event")
                row_m = CalendarRow(campus=campus, campus_label_raw=label, section=section, term=term,
                                    activity=activity, date=fact, timing=tm, source_key=source_key,
                                    table_block=b["id"], row_index=ri, flags=flags)
                d = jsonable(row_m)
                d["_kind"] = "calendar_row"
                res.facts.append(d)
                n += 1
    res.fact_kinds = {"calendar_row": n}
    if n == 0:
        res.page_flags.append("empty_page: calendar parser found 0 rows")
    return res
