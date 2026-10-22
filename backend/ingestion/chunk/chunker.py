"""A7 chunking (guide §6.10): cut an extracted page into pieces that make sense on their own.

Structure first, size second (the "ladder"). A page of CHUNK_MAX_WORDS or less is one chunk. A
longer page is cut at the strongest break it has, and only a piece that is still over
CHUNK_MAX_WORDS goes down to the next, weaker break:

  1 headings, and short labels that act as headings (a campus or department name just before a
    table or a menu, as on the programme lists)
  2 grouping columns inside a big table (columns whose values repeat, such as Campus and Department)
  3 between rows and paragraphs, never inside a table row
  4 between sentences, then words (last resort)

Small sections under the same parent share a chunk, each keeping its own label. Every table row is
written with its column names, so it makes sense alone. Long running PDF text overlaps by a
sentence or two; tables never do. Menus (nav), OCR crumbs and pii_blocked pages are skipped. Every
fee and charge row is also written as one plain sentence.

Each chunk's meta says where exactly it came from: page key and version, blocks, table rows, PDF
pages, and how it was cut (recipe, part n of m).

Every chunk must make sense with its neighbours taken away: what it is, where (campus), from which
page. So context is passed down to every chunk. The page gives its title (or, when it has none, the
text of the links that lead to it) and its campus (its sub-site, its title, its first lines). A table gives its own title lines, which are repeated in every part cut
from it. The campus is looked for from the nearest source outwards: grouping column, headings, table
title lines, then the page. `campus_source` says where it was found ("not stated" when nowhere), and
`gaps` lists what a chunk still lacks (see `find_gaps`).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from itertools import zip_longest
from typing import Optional

from ingestion import settings
from ingestion.extract.text_cleaning import one_line, word_count
from ingestion.facts.parsing_steps import aliases, campus_from_text

_ENDS_SENTENCE = re.compile(r"[.!?:;][\"')\]]*$")
_LABEL_TAIL = re.compile(r"\s*[+▼▲►▾▸]+\s*$")
_CONTENTS_LINE = re.compile(r"(?:\s?\.){4,}\s*\d{1,3}\s*$", re.M)     # "Preamble ........ 4"
_CONTENTS_HEADING = re.compile(r"^(?:table of\s+)?contents\b", re.I)
_CLAUSE = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){1,3})\.?\s")      # 1.2 / 4.3.1 at the start of a PDF paragraph
_TERM_OR_YEAR = re.compile(r"\b(?:fall|spring|summer)\b|\b20\d{2}\b", re.I)
_SITE_MENU = re.compile(r"Discovering Knowledge\s+(?:Students|Library|Alumni|Login|About|HOW TO)\b")
NOT_STATED = "not stated"


def _fmt(n: Optional[int]) -> str:
    return f"{n:,}" if isinstance(n, int) else "not listed"


def fee_sentence(f: dict) -> str:
    name = f["programme_label_raw"]
    if f.get("programme") and f["programme"] != name:
        name += f" [{f['programme']}]"
    camp = f.get("campus_label_raw") or "campus not listed"
    yrs = f.get("duration_years")
    yrs_s = f"{yrs:g} years" if yrs else "duration not listed"
    s = (f"{name}, campuses {camp}, {yrs_s}: PKR {_fmt(f.get('per_credit_hour'))} per credit hour; "
         f"first semester {_fmt(f.get('first_sem_credit_hours'))} credit hours; "
         f"tuition PKR {_fmt(f.get('first_sem_tuition'))}; misc PKR {_fmt(f.get('misc_per_semester'))}; "
         f"total PKR {_fmt(f.get('total_per_semester'))} per semester.")
    if f.get("section"):
        s = f"{f['section']}: " + s
    return s


def charge_sentence(f: dict) -> str:
    return f"{f['fee_head']}: PKR {_fmt(f.get('amount'))}" + (f" ({f['amount_raw']})" if f.get("amount") is None else "") + "."


# --- the page's own context (passed down to every chunk) ---------------------------------------------

def campuses_in(text: Optional[str]) -> list[str]:
    """Every campus code named in the text. 'E-8, Islamabad' is E8 only (the city adds nothing), a
    Department of Professional Psychology is not the institute (IPP), and one bare city is not a
    campus (settings.CITY_IS_A_CAMPUS_WHEN). Several places side by side ("Islamabad Lahore
    Campus Karachi") are a list of campuses and all count."""
    text = re.sub(settings.NOT_A_CAMPUS_NAME, " ", text or "", flags=re.I)
    a = aliases()
    found = [p["code"] for p in a["campus_patterns"] if re.search(p["pattern"], text, re.I)]
    cities = {a.get("campus_city", {}).get(code) for code in found}
    found = list(dict.fromkeys(code for code in found if code not in cities))
    if len(found) == 1 and found[0] in settings.CITY_IS_A_CAMPUS_WHEN:
        return found if re.search(settings.CITY_IS_A_CAMPUS_WHEN[found[0]], text, re.I) else []
    return found


def campus_name(code: Optional[str]) -> Optional[str]:
    return aliases().get("campus_names", {}).get(code) if code else None


def sub_site(url: Optional[str]) -> dict:
    """The sub-site a page belongs to, from the WebsiteID in its address ({} for the main site)."""
    m = re.search(settings.SUB_SITE_IN_URL, url or "", re.I)
    return settings.SUB_SITES.get(int(m.group(1)), {}) if m else {}


def _names_nothing(text: str, pattern: str) -> bool:
    return bool(re.match(pattern, one_line(text or ""), re.I))


def page_title(doc: dict, meta: dict, links: Optional[dict]) -> tuple[str, str]:
    """(title, where it came from). A page titled only "Bahria University", or a PDF with no title,
    is named by the text of the links that lead to it, else by its first heading."""
    title = one_line(doc.get("title") or meta.get("title") or "")
    if not _names_nothing(title, settings.GENERIC_PAGE_TITLES):
        return title, "page"
    for text in (links or {}).get("texts") or []:
        text = re.sub(settings.LINK_TEXT_TAIL, "", _clean_label(text), flags=re.I)
        if _names_nothing(text, settings.SITE_NAME_LINK_TEXTS):
            return title, "page"                 # linked as the site itself (the homepage): its title is right
        if word_count(text) <= 4 * settings.CHUNK_LABEL_MAX_WORDS and not _names_nothing(text, settings.GENERIC_LINK_TEXTS):
            return text, "link text"
    for b in doc.get("blocks", []):
        text = _clean_label(b.get("text") or "")
        if (b["type"] == "heading" and 0 < word_count(text) <= 2 * settings.CHUNK_LABEL_MAX_WORDS
                and not _names_nothing(text, settings.GENERIC_PAGE_TITLES)):
            return text, "first heading"
    return "", "none"


def _page_lead(doc: dict) -> str:
    """The first words of the page, with the title lines and the first rows of its tables (a
    teacher's profile starts with an e-mail address that carries the campus: name.bukc@…)."""
    words: list[str] = []
    for b in doc.get("blocks", []):
        if b["type"] == "nav":
            continue
        first_rows = [c for r in (b.get("rows") or [])[:3] for c in r]
        for text in [b.get("text"), b.get("caption")] + list(b.get("title_rows") or []) + list(b.get("items") or []) + first_rows:
            words += one_line(text or "").split() if isinstance(text, str) else []
        if len(words) >= settings.CHUNK_PAGE_LEAD_WORDS:
            break
    return " ".join(words[: settings.CHUNK_PAGE_LEAD_WORDS])


def page_campus(doc: dict, url: Optional[str], title: str, links: Optional[dict]) -> tuple[Optional[str], str, list[str]]:
    """(campus, where it was found, every campus named there) for the page as a whole. First hit
    wins: its sub-site, its title, its first lines."""
    code = sub_site(url).get("campus")
    if code:
        return code, "sub-site", [code]
    found = campuses_in(title)
    if found:
        return (found[0] if len(found) == 1 else None), "page title", found
    found = campuses_in(_page_lead(doc))
    if len(found) == 1:
        return found[0], "first lines of the page", found
    return None, NOT_STATED, []


def linked_from_campus(url: Optional[str], links: Optional[dict]) -> Optional[str]:
    """The one campus whose sub-site holds every content link to this page (a PDF linked only from
    Lahore's pages). A hint, not proof: a university-wide paper can be linked from one campus only.
    So it never fills `campus`; it is kept beside it and said in words on the chunk."""
    if sub_site(url):
        return None
    from_sites = [sub_site(u).get("campus") for u in (links or {}).get("from_urls") or []]
    return from_sites[0] if from_sites and all(from_sites) and len(set(from_sites)) == 1 else None


@dataclass
class PageContext:
    title: str
    title_from: str
    site_name: Optional[str]             # an office sub-site ("Alumni"), written before the title
    campus: Optional[str]
    campus_source: str
    campuses: list[str]
    linked_from: Optional[str] = None    # see linked_from_campus
    tables: dict = field(default_factory=dict)      # table block -> {"titles": [...], "no_column_names": bool}


# --- pieces ----------------------------------------------------------------------------------------

@dataclass
class Unit:
    """One piece that is never cut except as a last resort: a paragraph, a list item, or one table
    row written as a line."""
    text: str
    block: str
    row: Optional[int] = None            # 1-based row number in its table
    pdf_page: Optional[int] = None
    prose: bool = True                   # running text; only prose overlaps between parts
    title: bool = False                  # one of a table's own title lines (its caption, the lines above its header)

    @property
    def words(self) -> int:
        return word_count(self.text)


@dataclass
class Section:
    path: tuple[str, ...]                # headings and labels below the page title
    units: list[Unit] = field(default_factory=list)
    grouped_by: Optional[dict] = None    # a big table's group, e.g. {"campus": "KHI", "department": "…"}
    title_words: int = 0                 # words of the table title lines that will be put on top of its rows

    @property
    def words(self) -> int:
        return sum(u.words for u in self.units)


def row_ranges(numbers: set[int]) -> list[list[int]]:
    """{1, 2, 3, 7} -> [[1, 3], [7, 7]]: exactly which table rows a chunk holds."""
    out: list[list[int]] = []
    for n in sorted(numbers):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def _block_number(block_id: str) -> int:
    m = re.search(r"\d+", block_id or "")
    return int(m.group()) if m else 0


def _clean_label(text: str) -> str:
    return _LABEL_TAIL.sub("", one_line(text))


def _is_label(b: dict, nxt: Optional[dict]) -> bool:
    """A short paragraph just before a table or a menu names what follows (campus, department)."""
    text = (b.get("text") or "").strip()
    return (b["type"] == "paragraph" and nxt is not None and nxt["type"] in ("table", "nav")
            and not b.get("footnote_marker") and 0 < word_count(text) <= settings.CHUNK_LABEL_MAX_WORDS
            and not _ENDS_SENTENCE.search(_clean_label(text)))


def _is_crumb(text: str) -> bool:
    """OCR and PDF leftovers such as a lone page number."""
    return len(re.findall(r"[^\W\d_]", text)) < 2


def is_pdf(doc: dict) -> bool:
    return (doc.get("extraction") or {}).get("text_source") in ("pdf_text_layer", "ocr", "pdf") or any(
        b.get("page") for b in doc.get("blocks", []))


def prepare_blocks(doc: dict) -> tuple[list[dict], list[str]]:
    """Blocks ready for sectioning: menus and crumbs dropped, labels turned into headings, and (in
    PDFs) broken lines joined back into paragraphs."""
    notes, out = [], []
    blocks = doc.get("blocks", [])
    pdf = is_pdf(doc)
    menus = labels = joined = crumbs = contents = continued = 0
    ocr = (doc.get("extraction") or {}).get("text_source") == "ocr"
    for i, b in enumerate(blocks):
        nxt = blocks[i + 1] if i + 1 < len(blocks) else None
        kind = b["type"]
        if kind == "nav":
            menus += 1
            continue
        if kind in ("paragraph", "ocr_line") and _is_crumb(b.get("text") or ""):
            crumbs += 1
            continue
        if kind in ("paragraph", "ocr_line") and _CONTENTS_LINE.search(b.get("text") or ""):
            contents += 1                       # a table of contents line ("Preamble ........ 4")
            continue
        if _is_label(b, nxt):
            labels += 1
            out.append({"type": "heading", "id": b["id"], "text": _clean_label(b["text"]),
                        "level": 2 if nxt["type"] == "nav" else 3})
            continue
        if kind == "heading" and ocr and word_count(b.get("text") or "") > settings.CHUNK_LABEL_MAX_WORDS:
            kind = "paragraph"                      # a long OCR "heading" is usually misread body text
        if kind == "heading":
            text = _clean_label(b.get("text") or "")
            prev = out[-1] if out else None
            if pdf and prev and prev["type"] == "heading" and prev["level"] == (b.get("level") or 3):
                if text.lower() not in prev["text"].lower():
                    prev["text"] += " " + text      # a PDF title broken over several lines
                joined += 1
                continue
            out.append({"type": "heading", "id": b["id"], "text": text, "level": b.get("level") or 3})
            continue
        if kind in ("paragraph", "ocr_line"):
            text = (b.get("text") or "").strip()
            prev = out[-1] if out else None
            if (pdf and prev and prev["type"] == "paragraph" and not _ENDS_SENTENCE.search(prev["text"])
                    and not _CLAUSE.match(text) and word_count(prev["text"]) < settings.CHUNK_MAX_WORDS):
                prev["text"] = one_line(prev["text"] + " " + text)     # a PDF line, not a paragraph
                prev["ids"].append(b["id"])
                prev["pages"].append(b.get("page"))
                joined += 1
                continue
            out.append({"type": "paragraph", "ids": [b["id"]], "text": one_line(text), "pages": [b.get("page")]})
            continue
        if kind == "table":
            prev = out[-1] if out else None
            width = len(b.get("header") or [])
            if (pdf and prev and prev["type"] == "table" and width > 1 and len(prev.get("header") or []) == width
                    and b.get("page") and prev.get("last_page") and b["page"] == prev["last_page"] + 1):
                same_header = [one_line(h or "").lower() for h in b["header"]] == [
                    one_line(h or "").lower() for h in prev["header"]]
                prev["rows"] = prev["rows"] + ([] if same_header else [list(b["header"])]) + list(b.get("rows") or [])
                prev["last_page"] = b["page"]
                continued += 1                      # the same table, continued on the next PDF page
                continue
            out.append({**b, "rows": list(b.get("rows") or []), "last_page": b.get("page")})
            continue
        out.append(b)
    if menus:
        notes.append(f"{menus} menu block(s) skipped")
    if labels:
        notes.append(f"{labels} label(s) before a table or menu used as section titles")
    if joined:
        notes.append(f"{joined} broken PDF line(s) joined")
    if crumbs:
        notes.append(f"{crumbs} OCR/PDF crumb(s) skipped")
    if contents:
        notes.append(f"{contents} table-of-contents line(s) skipped")
    if continued:
        notes.append(f"{continued} table(s) continued on the next PDF page joined to the table before")
    return out, notes


# --- tables ------------------------------------------------------------------------------------------

def row_line(header: list[str], row: list[str], skip: tuple[int, ...] = ()) -> Optional[str]:
    """'Program: BS Public Health; Duration: 4 Years; Credit Hours: 133'. None for an empty row."""
    cells = [one_line(c or "") for c in row]
    filled = [c for c in cells if c]
    if not filled:
        return None
    if len(filled) > 1 and len(set(filled)) == 1:
        return filled[0]                                  # a full-width row (a sub-title)
    cells = [c if i == 0 or c != cells[i - 1] else "" for i, c in enumerate(cells)]   # a cell spanning columns: once
    parts = [f"{one_line(h)}: {c}" if one_line(h or "") else c
             for i, (h, c) in enumerate(zip_longest(header, cells, fillvalue="")) if c and i not in skip]
    return "; ".join(parts) or None


def grouping_columns(header: list[str], rows: list[list[str]]) -> list[int]:
    """Columns that act as hidden headings: short values repeated on many rows (Campus, Department).
    Fewest distinct values first."""
    n = len(rows)
    found = []
    for i, h in enumerate(header):
        h = one_line(h or "")
        if not h or re.search(settings.NOT_GROUPING_COLUMNS, h, re.I):
            continue
        values = [one_line(r[i]) if i < len(r) and r[i] else "" for r in rows]
        filled = [v for v in values if v]
        if len(filled) < 0.9 * n:
            continue
        distinct = set(filled)
        if not 2 <= len(distinct) <= max(2, settings.TABLE_GROUPING_MAX_SHARE * n):
            continue
        if sum(word_count(v) for v in filled) / len(filled) > 6:
            continue
        if sum(1 for v in filled if re.search(r"[^\W\d_]", v)) < 0.8 * len(filled):
            continue                                  # numbers (a choice number, a year) are not topics
        found.append((len(distinct), i))
    return [i for _, i in sorted(found)[: settings.TABLE_GROUPING_MAX_LEVELS]]


def _group_value(header: str, value: str) -> tuple[str, str, Optional[str]]:
    """(text for the breadcrumb, meta field, meta value): campus codes become campus names."""
    value = one_line(value)
    if re.search(r"campus", header, re.I):
        a = aliases()
        code = a.get("faculty_campus_codes", {}).get(value) or campus_from_text(value)[0]
        return a.get("campus_names", {}).get(code, value), "campus", code or value
    if re.search(r"department|faculty|school", header, re.I):
        name = re.sub(r"^department of\s+", "", value, flags=re.I)
        return name, "department", name
    return value, re.sub(r"\W+", "_", header.lower()).strip("_") or "group", value


def table_title_lines(b: dict, max_words: Optional[int] = settings.CHUNK_TABLE_TITLE_MAX_WORDS) -> list[str]:
    """The table's own title lines: its caption and the lines above its header ("BAHRIA UNIVERSITY
    LAHORE CAMPUS", "PROGRAM: BS (AI)"). With `max_words`, only the first lines that fit: that short
    form is what gets repeated on top of every later part of the table."""
    lines, words = [], 0
    for line in [b.get("caption")] + list(b.get("title_rows") or []):
        line = one_line(line or "")
        if not line or line in lines:
            continue
        words += word_count(line)
        if max_words and words > max_words:
            if not lines:
                lines.append(" ".join(line.split()[:max_words]) + " …")
            break
        lines.append(line)
    return lines


def table_sections(b: dict, path: tuple[str, ...]) -> tuple[list[Section], Optional[str]]:
    """A table as sections of row lines. A big table with grouping columns becomes one section per
    group (step 2 of the ladder); otherwise one section whose rows may be split later (step 3)."""
    header = [one_line(h or "") for h in b.get("header") or []]
    rows = b.get("rows") or []
    lines = [Unit(line, b["id"], prose=False, title=True) for line in table_title_lines(b, None)]
    for n, r in enumerate(rows, 1):
        line = row_line(header, r)
        if line:
            lines.append(Unit(line, b["id"], row=n, prose=False))
    if sum(u.words for u in lines) <= settings.CHUNK_MAX_WORDS:
        return [Section(path, lines)], None
    cols = grouping_columns(header, rows)
    if not cols:
        return [Section(path, lines)], None
    groups: dict[tuple[str, ...], Section] = {}
    for n, r in enumerate(rows, 1):
        line = row_line(header, r, skip=tuple(cols))
        if not line:
            continue
        crumbs, meta = [], {}
        for c in cols:
            text, field_name, value = _group_value(header[c], r[c] if c < len(r) else "")
            crumbs.append(text)
            meta[field_name] = value
        key = tuple(crumbs)
        if key not in groups:
            groups[key] = Section(path + key, grouped_by=meta, title_words=sum(word_count(t) for t in table_title_lines(b)))
        groups[key].units.append(Unit(line, b["id"], row=n, prose=False))
    note = (f"table {b['id']}: {len(rows):,} rows grouped by " + " > ".join(header[c] for c in cols)
            + f" into {len(groups)} groups")
    return list(groups.values()), note


# --- sections ------------------------------------------------------------------------------------------

def build_sections(blocks: list[dict], title: str, skip_tables: set[str]) -> tuple[list[Section], list[str], dict]:
    """(sections, notes, tables). `tables` says, per table block, its short title lines and whether
    its columns have names."""
    sections: list[Section] = []
    notes = []
    tables: dict[str, dict] = {}
    stack: list[tuple[int, str]] = []

    def current() -> Section:
        path = tuple(t for _, t in stack)
        if not sections or sections[-1].path != path or sections[-1].grouped_by:
            sections.append(Section(path))
        return sections[-1]

    for b in blocks:
        kind = b["type"]
        if kind == "heading":
            text, level = b["text"], b.get("level") or 3
            if not text or (level == 1 and one_line(text) == title):
                continue
            stack = [(lvl, t) for lvl, t in stack if lvl < level] + [(level, text)]
        elif kind == "table":
            if b["id"] in skip_tables:
                continue
            named = any(one_line(h or "") for h in b.get("header") or [])
            width = 0 if named else max((len((row_line([], r) or "").split("; ")) for r in b.get("rows") or []), default=0)
            tables[b["id"]] = {"titles": table_title_lines(b),       # two columns with no names are label and value
                               "no_column_names": width > 2 and len(b["rows"]) > 1}
            parts, note = table_sections(b, tuple(t for _, t in stack))
            if note:
                notes.append(note)
                sections.extend(parts)
            else:
                current().units.extend(parts[0].units)
        elif kind == "paragraph":
            pages = [p for p in b["pages"] if p]
            current().units.append(Unit(b["text"], b["ids"][0], pdf_page=pages[0] if pages else None))
        elif kind == "list":
            for item in b.get("items") or []:
                if one_line(item):
                    current().units.append(Unit("• " + one_line(item), b["id"], pdf_page=b.get("page")))
        elif b.get("text"):
            current().units.append(Unit(one_line(b["text"]), b["id"], pdf_page=b.get("page")))
    kept = [s for s in sections if s.units and not any(_CONTENTS_HEADING.match(p) for p in s.path)]
    if len(kept) < len([s for s in sections if s.units]):
        notes.append("table of contents skipped")
    return kept, notes, tables


def _can_share(group: list[Section], s: Section) -> bool:
    """Neighbouring sections share a chunk when they have the same parent and still fit, and either
    the parent is a real section (departments of one campus) or both are small."""
    first = group[0]
    if sum(x.words for x in group) + s.words > settings.CHUNK_MAX_WORDS - max(x.title_words for x in group + [s]):
        return False
    if bool(s.grouped_by) != bool(first.grouped_by):
        return False
    if not s.grouped_by and s.words < settings.CHUNK_TINY_WORDS and any(u.prose for u in s.units):
        return True                          # a few words alone make a poor chunk; the label keeps them apart
    if s.path[:-1] != first.path[:-1]:
        return False
    if s.grouped_by:                         # small groups of one big table, e.g. one-person departments
        return all(x.words <= settings.CHUNK_SMALL_SECTION_WORDS for x in group + [s])
    return len(s.path) >= 2 or all(x.words <= settings.CHUNK_SMALL_SECTION_WORDS for x in group + [s])


def _common_path(paths: list[tuple[str, ...]]) -> tuple[str, ...]:
    out = []
    for level in zip(*paths):
        if len(set(level)) != 1:
            break
        out.append(level[0])
    return tuple(out)


def _with_labels(group: list[Section], base: tuple[str, ...]) -> list[Unit]:
    """Units of sections sharing a chunk, each section keeping its own label (the part of its path
    below the shared breadcrumb)."""
    units = []
    for s in group:
        label = " > ".join(s.path[len(base):])
        if not label:
            units.extend(s.units)
            continue
        if any(u.prose for u in s.units):
            units.append(Unit(label + ":", s.units[0].block, prose=False))
        units.extend(u if u.prose else replace(u, text=f"{label}: {u.text}") for u in s.units)
    return units


def split_long(text: str, max_words: int) -> list[str]:
    """Between sentences, then words (the last steps of the ladder)."""
    if word_count(text) <= max_words:
        return [text]
    out, cur = [], []
    for s in re.split(r"(?<=[.!?])\s+", text):
        if cur and word_count(" ".join(cur + [s])) > max_words:
            out.append(" ".join(cur))
            cur = []
        while word_count(s) > max_words:
            w = s.split()
            out.append(" ".join(w[:max_words]))
            s = " ".join(w[max_words:])
        cur.append(s)
    if cur:
        out.append(" ".join(cur))
    return out


def split_into_parts(units: list[Unit], limit: int = settings.CHUNK_MAX_WORDS) -> list[list[Unit]]:
    """Nearly equal parts of at most `limit` words, cut only between units, and in PDFs preferably
    just before a numbered clause (1.2, 4.3.1) once a part is well filled."""
    pieces = []
    for u in units:
        if u.words <= limit:
            pieces.append(u)
        else:
            pieces += [replace(u, text=t) for t in split_long(u.text, limit)]
    total = sum(p.words for p in pieces)
    if total <= limit:
        return [pieces]
    target = total / math.ceil(total / limit)
    parts, cur, size = [], [], 0
    for p in pieces:
        clause_starts = p.prose and p.pdf_page and _CLAUSE.match(p.text) and size >= 0.8 * target
        if cur and (size + p.words > limit or size >= target or clause_starts):
            parts.append(cur)
            cur, size = [], 0
        cur.append(p)
        size += p.words
    if cur:
        parts.append(cur)
    tail = sum(u.words for u in parts[-1])
    if len(parts) > 1 and tail < 0.2 * limit and sum(u.words for u in parts[-2]) + tail <= limit:
        parts[-2].extend(parts.pop())               # no tiny last part
    return parts


def _overlap(prev_part: list[Unit]) -> str:
    """The end of the previous part (whole sentences, at most CHUNK_OVERLAP_WORDS)."""
    last = next((u for u in reversed(prev_part) if u.prose), None)
    if last is None:
        return ""
    tail = []
    for s in reversed(re.split(r"(?<=[.!?])\s+", last.text)):
        if word_count(" ".join([s] + tail)) > settings.CHUNK_OVERLAP_WORDS:
            break
        tail.insert(0, s)
    if not tail:
        tail = [" ".join(last.text.split()[-settings.CHUNK_OVERLAP_WORDS:])]
    return " ".join(tail)


# --- chunks --------------------------------------------------------------------------------------------

def _chunk_campus(ctx: PageContext, path: tuple[str, ...], units: list[Unit],
                  grouped_by: Optional[dict]) -> tuple[Optional[str], str, list[str]]:
    """(campus, where it was found, every campus named there), nearest source first: the table's
    grouping column, the headings above, the title lines of the chunk's tables, then the page."""
    if (grouped_by or {}).get("campus"):
        return grouped_by["campus"], "table column", [grouped_by["campus"]]
    tables = dict.fromkeys(u.block for u in units if u.row or u.title)
    for source, text in (("heading", " ".join(path)),
                         ("table title", " ".join(t for b in tables for t in ctx.tables.get(b, {}).get("titles", [])))):
        found = campuses_in(text)
        if found:
            return (found[0] if len(found) == 1 else None), source, found
    return ctx.campus, ctx.campus_source, ctx.campuses


def _text_chunk(ctx: PageContext, path: tuple[str, ...], units: list[Unit], part: int, parts: int, recipe: str,
                grouped_by: Optional[dict], overlap: str) -> dict:
    steps = [ctx.title] if ctx.title else []
    for step in path:                    # PDF titles often repeat as the next heading: keep one
        if not steps or step.lower() not in steps[-1].lower():
            steps = steps[:-1] + [step] if steps and steps[-1].lower() in step.lower() else steps + [step]
    campus, campus_source, campuses = _chunk_campus(ctx, path, units, grouped_by)
    front = [ctx.site_name] if ctx.site_name and ctx.site_name.lower() not in " ".join(steps).lower() else []
    if campus_name(campus) and campus not in campuses_in(" > ".join(steps)):
        front.append(campus_name(campus))            # the campus is known but the titles do not say it
    crumb = " > ".join(front + steps) or "(untitled page)"
    clauses = [m.group(1) for u in units if u.pdf_page and (m := _CLAUSE.match(u.text))]
    head = crumb + (f" (part {part} of {parts})" if parts > 1 else "") + (
        f" · clauses {clauses[0]}–{clauses[-1]}" if len(clauses) > 1 else f" · clause {clauses[0]}" if clauses else "")
    hint = ctx.linked_from if not campus and not campuses else None
    if hint:
        head += f"\nLinked from the {campus_name(hint) or hint} pages of the website."
    lines = [f"… {overlap}"] if overlap else []
    titled = {u.block for u in units if u.title}
    repeated = []
    for u in units:
        if u.row and u.block not in titled:          # rows cut off from their table's title lines: repeat them
            titled.add(u.block)
            titles = ctx.tables.get(u.block, {}).get("titles") or []
            lines += titles
            if titles:
                repeated.append(u.block)
        lines.append(u.text)
    body = "\n".join(lines)
    numbers: dict[str, set[int]] = {}
    for u in units:
        if u.row:
            numbers.setdefault(u.block, set()).add(u.row)
    rows = {b: row_ranges(n) for b, n in numbers.items()}
    pages = sorted({u.pdf_page for u in units if u.pdf_page})
    return {"kind": "text", "breadcrumb": crumb, "text": f"{head}\n\n{body}", "body_words": word_count(body),
            "blocks": sorted({u.block for u in units}, key=_block_number),
            "detail": {"recipe": recipe, "part": part, "parts": parts, "campus": campus,
                       "campus_source": campus_source, "campuses": campuses if len(campuses) > 1 else None,
                       "linked_from_campus": hint, "department": (grouped_by or {}).get("department"), "table_rows": rows or None,
                       "table_titles_repeated": repeated or None,
                       "pdf_pages": [pages[0], pages[-1]] if pages else None,
                       "clauses": [clauses[0], clauses[-1]] if clauses else None,
                       "overlap_words": word_count(overlap) if overlap else 0}}


def _repeated_title_words(units: list[Unit], ctx: PageContext) -> int:
    """Words `_text_chunk` will add on top of these units' rows (title lines of tables cut off from theirs)."""
    titled = {u.block for u in units if u.title}
    return sum(word_count(t) for b in dict.fromkeys(u.block for u in units if u.row) if b not in titled
               for t in ctx.tables.get(b, {}).get("titles") or [])


def find_gaps(chunk: dict, meta: dict, ctx: PageContext) -> list[str]:
    """What this chunk lacks to make sense on its own. An empty list is the aim; the `chunk`
    command counts and lists the rest. (A campus that is simply not stated anywhere is not a gap:
    most pages are for the whole university. It is recorded as campus_source "not stated".)"""
    detail, text, gaps = chunk["detail"], chunk["text"], []
    if not ctx.title:
        gaps.append("no page title")
    if _SITE_MENU.search(text):
        gaps.append("site menu in the text")
    rows = detail.get("table_rows") or {} if chunk["kind"] == "text" else {}
    if any(ctx.tables.get(b, {}).get("no_column_names") for b in rows):
        gaps.append("table rows without column names")
    if detail["part"] > 1 and any((t := ctx.tables.get(b, {}).get("titles")) and t[0] not in text for b in rows):
        gaps.append("later part without its table title")
    if sub_site(meta.get("url")).get("campus") and not detail.get("campus") and not detail.get("campuses"):
        gaps.append("campus sub-site page without a campus")
    if (meta.get("page_type") in settings.PAGE_TYPES_NEEDING_A_TERM and (rows or chunk["kind"] == "fact_sentence")
            and not meta.get("terms") and not _TERM_OR_YEAR.search(text)):
        gaps.append("no term or year")           # rows of a fee table or a merit list, and nothing says for when
    return gaps


def make_chunks(doc: dict, meta: dict, parse: Optional[dict], pii_blocked: bool,
                links: Optional[dict] = None) -> tuple[list[dict], list[str]]:
    """(chunks, notes). `meta` describes the page (source_key, page_type, terms, url, …) and is
    copied onto every chunk together with that chunk's own details. `links` is what the links
    leading to the page say about it: {"texts": their texts, most used first, "from_urls": the
    address of each page that links to it}; without it a page is described from its own content only."""
    if pii_blocked:
        return [], ["pii_blocked page: no chunks (title and link only)"]
    title, title_from = page_title(doc, meta, links)
    campus, campus_source, campuses = page_campus(doc, meta.get("url"), title, links)
    ctx = PageContext(title, title_from, sub_site(meta.get("url")).get("name"), campus, campus_source, campuses,
                      linked_from_campus(meta.get("url"), links))
    meta = {**meta, "title": title or meta.get("title"), "title_from": title_from}
    facts = (parse or {}).get("facts", [])
    skip_tables = set((parse or {}).get("tables_parsed", [])) if (parse or {}).get("parser") == "fees" else set()
    blocks, notes = prepare_blocks(doc)
    sections, table_notes, ctx.tables = build_sections(blocks, title, skip_tables)
    notes += table_notes
    if title_from not in ("page", "none"):
        notes.append(f"page title taken from its {title_from}")
    if skip_tables:
        notes.append("fee tables written as one sentence per row instead")
    pdf = is_pdf(doc)

    chunks: list[dict] = []
    base = _common_path([s.path for s in sections]) if sections else ()
    whole = _with_labels(sections, base)
    if sections and sum(u.words for u in whole) <= settings.CHUNK_MAX_WORDS and not any(s.grouped_by for s in sections):
        chunks.append(_text_chunk(ctx, base, whole, 1, 1, "whole_page", None, ""))
        notes.append("short page: one chunk")
    else:
        groups: list[list[Section]] = []
        for s in sections:
            if groups and _can_share(groups[-1], s):
                groups[-1].append(s)
            else:
                groups.append([s])
        for group in groups:
            base = _common_path([s.path for s in group])
            grouped_by = ({k: v for k, v in group[0].grouped_by.items() if all(x.grouped_by.get(k) == v for x in group)}
                          if group[0].grouped_by else None)
            recipe = "table_group" if grouped_by else "pdf_section" if pdf else "section"
            limit = settings.CHUNK_MAX_WORDS - (settings.CHUNK_OVERLAP_WORDS if pdf else 0)
            units = _with_labels(group, base)
            parts = split_into_parts(units, limit)
            extra = max(_repeated_title_words(part, ctx) for part in parts)
            if any(sum(u.words for u in part) + _repeated_title_words(part, ctx) > limit for part in parts):
                parts = split_into_parts(units, limit - extra)      # leave room for the repeated title lines
            for i, part in enumerate(parts, 1):
                overlap = _overlap(parts[i - 2]) if pdf and i > 1 and part[0].prose else ""
                chunks.append(_text_chunk(ctx, base, part, i, len(parts), recipe, grouped_by, overlap))
    if any(c["detail"]["table_titles_repeated"] for c in chunks):
        notes.append("table title lines repeated in every part of the table")

    name = " > ".join(([ctx.site_name] if ctx.site_name else []) + ([title] if title else [])) or "(untitled page)"
    for f in facts:
        if f.get("_kind") == "fee_row" and (f.get("total_per_semester") or f.get("per_credit_hour")):
            s = fee_sentence(f)
        elif f.get("_kind") == "charge_row" and f.get("amount") is not None:
            s = charge_sentence(f)
        else:
            continue                         # a row with no readable amount says nothing on its own
        codes = f.get("campus_codes") or []
        where = ((codes[0] if len(codes) == 1 else None), "fact row", codes) if codes else (campus, campus_source, campuses)
        chunks.append({"kind": "fact_sentence", "breadcrumb": name, "text": f"{name}\n\n{s}",
                       "body_words": word_count(s), "blocks": [f["table_block"]] if f.get("table_block") else [],
                       "detail": {"recipe": "fact_sentence", "part": 1, "parts": 1,
                                  "campus": where[0], "campus_source": where[1],
                                  "campuses": where[2] if len(where[2]) > 1 else None, "linked_from_campus": None,
                                  "campus_codes": codes,
                                  "department": None, "table_rows": {f["table_block"]: [[f["row_index"], f["row_index"]]]}
                                  if f.get("table_block") and f.get("row_index") is not None else None,
                                  "table_titles_repeated": None,
                                  "pdf_pages": None, "clauses": None, "overlap_words": 0}})
    if not chunks:
        notes.append("no text to chunk")
    for i, c in enumerate(chunks, 1):
        c["chunk_id"] = f"{meta['source_key']}#c{i}"
        gaps = find_gaps(c, meta, ctx)
        c["meta"] = {**meta, **c.pop("detail"), "gaps": gaps}
    return chunks, notes
