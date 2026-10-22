"""programme_catalogue and programme_detail parsers (guide §6.7 "Programme and eligibility parser").

Programme lists (/Home/AcademicRoadmap?programType=UnderGraduate|Graduate|Doctorate) look like:

    Health Sciences Karachi Campus +          <- campus (a "+" toggle line followed by the
    [nav] How to apply · Fee Structure ...        campus's button row)
    Allied Health Sciences +                  <- department (a "+" toggle line before a table)
    | Program Title | Duration | Credit Hours |   <- one offering per row; the title links to
                                                     AcademicRoadmapDetails?roadmapId=N

A programme detail page has an "Eligibility Criteria:" heading followed by a list of minimum
requirements; each item becomes an eligibility row with the minimum percentage when stated.
"""
from __future__ import annotations

import re
from typing import Optional
from urllib.parse import parse_qsl, urlsplit

from ingestion.extract.text_cleaning import one_line
from ingestion.facts.fact_rows import EligibilityRow, OfferingRow
from ingestion.facts.parsing_steps import ParseResult, campus_from_text, jsonable, match_columns, parse_float, parse_int

TOGGLE_RE = re.compile(r"\s*[+▼▲]\s*$")
LIST_COLS = [("title", r"program|programme|degree|title"), ("duration", r"duration|years?"),
             ("credit_hours", r"credit")]
LEVELS = [("doctorate", r"doctor|ph\.?\s*d"), ("graduate", r"\bgraduate\b|master|\bms\b|mphil"),
          ("undergraduate", r"under\s*-?\s*graduate|bachelor|\bbs\b")]
PERCENT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
CGPA_RE = re.compile(r"(\d(?:\.\d{1,2})?)\s*(?:/\s*4(?:\.0+)?\s*)?cgpa|cgpa\s*(?:of\s*)?(\d(?:\.\d{1,2})?)", re.I)


def _level(doc: dict) -> Optional[str]:
    url = doc["source"].get("final_url") or doc["source"].get("url") or ""
    q = {k.lower(): v.lower() for k, v in parse_qsl(urlsplit(url).query)}
    text = q.get("programtype", "") + " " + (doc.get("title") or "")
    for level, pat in LEVELS:
        if re.search(pat, text, re.I):
            return level
    return None


def _roadmap_id(url: Optional[str]) -> Optional[int]:
    if not url:
        return None
    q = {k.lower(): v for k, v in parse_qsl(urlsplit(url).query)}
    v = q.get("roadmapid", "")
    return int(v) if v.isdigit() else None


def parse_catalogue(doc: dict, source_key: str) -> ParseResult:
    res = ParseResult("programmes")
    level = _level(doc)
    blocks = doc["blocks"]
    campus = campus_label = department = None
    n = 0
    for i, b in enumerate(blocks):
        if b["type"] in ("paragraph", "heading") and TOGGLE_RE.search(b.get("text", "")):
            label = TOGGLE_RE.sub("", one_line(b["text"]))
            nxt = blocks[i + 1] if i + 1 < len(blocks) else None
            if (nxt is not None and nxt["type"] == "nav") or re.search(r"\bcampus\b", label, re.I):
                campus_label, department = label, None
                campus, _ = campus_from_text(label)
            else:
                department = label
            continue
        if b["type"] != "table":
            continue
        cols = match_columns(b["header"], LIST_COLS)
        if "title" not in cols:
            res.tables_skipped.append({"block": b["id"], "reason": "no programme title column: "
                                       + " | ".join(one_line(h) for h in b["header"])[:160]})
            continue
        res.tables_parsed.append(b["id"])
        res.column_map[b["id"]] = {f: b["header"][i] for f, i in cols.items()}
        links = {one_line(l["text"]): l["href"] for l in b.get("links", [])}
        for ri, row in enumerate(b["rows"]):
            label = one_line(row[cols["title"]]) if cols["title"] < len(row) else ""
            if not label:
                continue
            flags = []
            href = links.get(label)
            credit, prob = parse_int(row[cols["credit_hours"]]) if "credit_hours" in cols else (None, None)
            if prob:
                flags.append(f"credit_hours:{prob}")
            duration = parse_float(row[cols["duration"]]) if "duration" in cols else None
            if campus is None:
                flags.append("campus_missing")
            if href is None:
                flags.append("info:no_detail_link")
            if level is None:
                flags.append("info:level_unknown")
            m = OfferingRow(programme_label_raw=label, level=level, campus=campus, campus_label_raw=campus_label,
                            department=department, duration_years=duration, credit_hours=credit,
                            roadmap_id=_roadmap_id(href), detail_url=href, source_key=source_key,
                            table_block=b["id"], row_index=ri, flags=flags)
            d = jsonable(m)
            d["_kind"] = "programme_row"
            res.facts.append(d)
            n += 1
    res.fact_kinds = {"programme_row": n}
    if n == 0:
        res.page_flags.append("empty_page: programme list parser found 0 programmes")
    return res


def parse_detail(doc: dict, source_key: str) -> ParseResult:
    res = ParseResult("programme_detail")
    title = one_line(doc.get("title") or "") or None
    roadmap = _roadmap_id(doc["source"].get("final_url"))
    in_eligibility = False
    n = 0
    for b in doc["blocks"]:
        if b["type"] == "heading":
            in_eligibility = bool(re.search(r"eligibility", b["text"], re.I))
            continue
        if not in_eligibility or b["type"] not in ("list", "paragraph"):
            continue
        items = b["items"] if b["type"] == "list" else [b["text"]]
        res.tables_parsed.append(b["id"])
        for ri, item in enumerate(items):
            text = one_line(item)
            if not text:
                continue
            flags = []
            pct = PERCENT_RE.search(text)
            minimum = float(pct.group(1)) if pct else None
            note = None
            cg = CGPA_RE.search(text)
            if cg:
                note = f"minimum CGPA {cg.group(1) or cg.group(2)}"
                flags.append("info:cgpa_requirement")
            if minimum is None and not cg:
                flags.append("info:no_minimum_stated")
            m = EligibilityRow(programme_label_raw=title, roadmap_id=roadmap, qualification=text,
                               minimum_percent=minimum, note=note, source_key=source_key,
                               table_block=b["id"], row_index=ri, flags=flags)
            d = jsonable(m)
            d["_kind"] = "eligibility_row"
            res.facts.append(d)
            n += 1
    res.fact_kinds = {"eligibility_row": n}
    if n == 0:
        res.page_flags.append("empty_page: no 'Eligibility Criteria' list found")
    return res
