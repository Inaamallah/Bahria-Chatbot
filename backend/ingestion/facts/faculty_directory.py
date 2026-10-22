"""faculty_directory parser (guide §6.7, §7.3 faculty_member).

The directory (/Home/Faculty) is one table: Name | Campus | Department | Designation | Research
Areas. The campus column uses the site's own codes (BUIC_E8, BUKC, BUHS_KCH, ...), mapped with
`faculty_campus_codes` in programme-and-campus-aliases.json. Each name links to a profile page.
Only name, designation, department, campus and the profile link are kept (guide §7.3).
"""
from __future__ import annotations

import re
import unicodedata

from ingestion.extract.text_cleaning import one_line
from ingestion.facts.fact_rows import FacultyRow
from ingestion.facts.parsing_steps import ParseResult, aliases, campus_from_text, jsonable, match_columns

COLS = [("name", r"^name|faculty\s*member|^names?$"), ("campus", r"campus"), ("department", r"department|dept"),
        ("designation", r"designation|title|rank|position")]
TITLE_WORDS = re.compile(r"^(dr|prof|professor|engr|engineer|mr|mrs|ms|miss|brig|col|lt|maj|capt|cdr|cdre|"
                         r"surg|retd|phil|sir|madam|syed|hafiz)\.?$", re.I)


def normalise_name(name: str) -> str:
    """'Engr. Prof. Dr. Haroon Rasheed' -> 'haroon rasheed' (for fuzzy name matching later)."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"\([^)]*\)", " ", s)
    words = [w for w in re.split(r"[\s.,]+", s) if w and not TITLE_WORDS.match(w)]
    return " ".join(words)


def campus_code(label: str) -> tuple[str | None, str | None]:
    table = aliases().get("faculty_campus_codes", {})
    key = one_line(label).upper()
    if key in table:
        return table[key], None
    return campus_from_text(label.replace("_", " "))


def parse(doc: dict, source_key: str) -> ParseResult:
    res = ParseResult("faculty")
    n = 0
    for b in doc["blocks"]:
        if b["type"] != "table":
            continue
        cols = match_columns(b["header"], COLS)
        if "name" not in cols or not ({"department", "designation"} & set(cols)):
            res.tables_skipped.append({"block": b["id"], "reason": "no name + department/designation columns: "
                                       + " | ".join(one_line(h) for h in b["header"])[:160]})
            continue
        res.tables_parsed.append(b["id"])
        res.column_map[b["id"]] = {f: b["header"][i] for f, i in cols.items()}
        links = {}
        for l in b.get("links", []):
            links.setdefault(one_line(l["text"]), l["href"])

        def cell(row, f):
            return one_line(row[cols[f]]) if f in cols and cols[f] < len(row) else ""
        for ri, row in enumerate(b["rows"]):
            name = cell(row, "name")
            if not name:
                continue
            flags = []
            label = cell(row, "campus") or None
            code = None
            if label:
                code, _ = campus_code(label)
                if code is None:
                    flags.append("campus_code_unknown")
            else:
                flags.append("campus_missing")
            m = FacultyRow(name=name, normalised_name=normalise_name(name),
                           designation=cell(row, "designation") or None, department=cell(row, "department") or None,
                           campus=code, campus_label_raw=label, profile_url=links.get(name),
                           source_key=source_key, table_block=b["id"], row_index=ri, flags=flags)
            d = jsonable(m)
            d["_kind"] = "faculty_row"
            res.facts.append(d)
            n += 1
    res.fact_kinds = {"faculty_row": n}
    if n == 0:
        res.page_flags.append("empty_page: faculty parser found 0 people")
    return res
