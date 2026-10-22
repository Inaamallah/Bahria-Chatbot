"""admission_plan parser (guide §6.8 step 7).

Programme, term and campus come from the table's title row, e.g.
"Doctor of Physical Therapy (DPT) Programme for Spring 2027 semester at BUHS-CK".
Dates like "w.e.f 24-Oct-2026" keep the qualifier; the weekday column is cross-checked.
"""
from __future__ import annotations

import re
from datetime import date

from ingestion.facts.bu_date_grammar import parse_bu_date, timing, weekday_check
from ingestion.extract.text_cleaning import one_line
from ingestion.facts.fact_rows import AdmissionPlanRow
from ingestion.facts.academic_calendar import _term_label, date_cell_text
from ingestion.facts.parsing_steps import (ParseResult, campus_from_text, context_headings, is_section_row, jsonable,
                     match_columns)

CAPTION_RE = re.compile(
    r"^(?P<prog>.+?)\s+program(?:me)?s?\s+for\s+(?P<term>(?:fall|spring|summer)\s*[-–]?\s*\d{2,4})"
    r"(?:\s+semester)?(?:\s+(?:at|in|for)\s+(?P<campus>.+?))?\s*$", re.I)
COLS = [("day", r"^day$|\bday\b(?!.*date)"), ("date", r"\bdates?\b|schedule|deadline|timeline"),
        ("activity", r"activit|event|description|particular|detail|task|step")]


def parse_caption(text: str | None) -> dict:
    out = {"programme": None, "term": None, "campus": None, "campus_label_raw": None, "matched": False}
    if not text:
        return out
    t = one_line(text)
    m = CAPTION_RE.match(t)
    if m:
        out.update(programme=m.group("prog").strip(" -:"), term=_term_label(m.group("term")),
                   campus_label_raw=(m.group("campus") or "").strip(" .") or None, matched=True)
    else:
        out["term"] = _term_label(t)
    code, _ = campus_from_text(out["campus_label_raw"] or t)
    out["campus"] = code
    return out


def parse(doc: dict, source_key: str, terms: list[str], today: date) -> ParseResult:
    res = ParseResult("admission_plan")
    ctx = context_headings(doc["blocks"])
    n = 0
    for b in doc["blocks"]:
        if b["type"] != "table":
            continue
        cols = match_columns(b["header"], COLS)
        if "date" not in cols:
            res.tables_skipped.append({"block": b["id"], "reason": "no date column: "
                                       + " | ".join(one_line(h) for h in b["header"])[:160]})
            continue
        if "activity" not in cols:
            # first remaining column that is not a serial-number column
            others = [i for i in range(len(b["header"])) if i not in cols.values()
                      and not re.match(r"^(s\.?\s*no|sr\.?|#)", b["header"][i].strip().lower())]
            if not others:
                res.tables_skipped.append({"block": b["id"], "reason": "no activity column"})
                continue
            cols["activity"] = others[0]
        res.tables_parsed.append(b["id"])
        res.column_map[b["id"]] = {f: b["header"][i] for f, i in cols.items()}
        heads = ctx.get(b["id"], [])
        cap_src = b.get("caption") or next((h for h in reversed(heads) if CAPTION_RE.match(one_line(h))), None) \
            or (heads[-1] if heads else None)
        cap = parse_caption(cap_src)
        page_flags = []
        if not cap["matched"]:
            page_flags.append(f"{b['id']}: title row not in the 'X Programme for <term> semester at <campus>' form")
        res.page_flags.extend(page_flags)
        term = cap["term"] or (terms[0] if len(terms) == 1 else None)
        for ri, row in enumerate(b["rows"]):
            if is_section_row(b, ri):
                continue
            activity = one_line(row[cols["activity"]])
            date_raw = row[cols["date"]] if cols["date"] < len(row) else ""
            if not activity and not one_line(date_raw):
                continue
            fact = parse_bu_date(date_cell_text(date_raw))
            day_raw = one_line(row[cols["day"]]) if "day" in cols and cols["day"] < len(row) else None
            wd = day_raw or fact.weekday_raw
            check = weekday_check(fact.dates[0], wd) if len(fact.dates) == 1 else "n/a"
            flags = []
            if fact.status == "unparsed":
                flags.append("date_unparsed")
            if check == "fail":
                flags.append("weekday_mismatch")
            if not fact.year_known:
                flags.append("info:year_unknown_never_upcoming")
            if cap["campus"] is None:
                flags.append("campus_missing")
            if term is None:
                flags.append("term_missing")
            tm = timing(fact, today)
            if tm == "past":
                flags.append("info:past_event")
            extra = {b["header"][i] or f"col{i}": one_line(c) for i, c in enumerate(row)
                     if i not in cols.values() and one_line(c)}
            m = AdmissionPlanRow(programme=cap["programme"], term=term, campus=cap["campus"],
                                 campus_label_raw=cap["campus_label_raw"], caption_raw=cap_src,
                                 activity=activity, date=fact, day_raw=day_raw, weekday_check=check,
                                 timing=tm, extra=extra, source_key=source_key, table_block=b["id"],
                                 row_index=ri, flags=flags)
            d = jsonable(m)
            d["_kind"] = "admission_plan_row"
            res.facts.append(d)
            n += 1
    res.fact_kinds = {"admission_plan_row": n}
    if n == 0:
        res.page_flags.append("empty_page: admission plan parser found 0 rows")
    return res
