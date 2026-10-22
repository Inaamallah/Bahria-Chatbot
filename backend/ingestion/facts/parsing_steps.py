"""Shared parser steps (guide §6.8): columns by name, aliases, numbers, footnotes, splits."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from ingestion.extract.text_cleaning import one_line

ALIASES_PATH = Path(__file__).with_name("programme-and-campus-aliases.json")
EMPTY_VALUES = {"", "-", "--", "—", "–", "n/a", "na", "nil", "none", "x", "n.a"}


@dataclass
class ParseResult:
    parser: str
    facts: list[dict] = field(default_factory=list)          # typed rows (model_dump)
    fact_kinds: dict[str, int] = field(default_factory=dict)
    tables_parsed: list[str] = field(default_factory=list)
    tables_skipped: list[dict] = field(default_factory=list)  # {"block", "reason"}
    page_flags: list[str] = field(default_factory=list)
    footnotes: dict[str, dict[str, str]] = field(default_factory=dict)   # block -> field -> text
    column_map: dict[str, dict[str, str]] = field(default_factory=dict)  # block -> field -> header
    notes: list[str] = field(default_factory=list)

    def dump(self) -> dict:
        return {
            "parser": self.parser, "fact_kinds": self.fact_kinds, "tables_parsed": self.tables_parsed,
            "tables_skipped": self.tables_skipped, "page_flags": self.page_flags,
            "column_map": self.column_map, "footnotes": self.footnotes, "notes": self.notes,
            "facts": self.facts,
        }


@lru_cache(maxsize=1)
def aliases() -> dict:
    return json.loads(ALIASES_PATH.read_text(encoding="utf-8"))


def norm_header(h: str) -> str:
    h = h.lower().replace("\n", " ")
    h = re.sub(r"[*†‡]+", " ", h)
    return " ".join(h.split())


def match_columns(header: list[str], spec: list[tuple[str, str]]) -> dict[str, int]:
    """Columns by NAME, not position. `spec` = [(field, regex)] in priority order;
    each header column is used at most once."""
    used: set[int] = set()
    out: dict[str, int] = {}
    normed = [norm_header(h) for h in header]
    for fld, pat in spec:
        if fld in out:
            continue
        for i, h in enumerate(normed):
            if i not in used and h and re.search(pat, h, re.I):
                out[fld] = i
                used.add(i)
                break
    return out


def parse_int(s: Optional[str]) -> tuple[Optional[int], Optional[str]]:
    """'10,063' -> 10063; 'Rs. 1,000/-' -> 1000; '' / '-' -> None. Returns (value, problem)."""
    if s is None:
        return None, None
    t = one_line(s).lower().strip()
    if t in EMPTY_VALUES:
        return None, None
    nums = re.findall(r"\d[\d,]*(?:\.\d+)?", t)
    if not nums:
        return None, f"not_a_number:{one_line(s)[:30]}"
    if len(nums) > 1:
        return None, f"several_numbers_in_cell:{one_line(s)[:30]}"
    n = nums[0].replace(",", "")
    if "." in n:
        f = float(n)
        if f != int(f):
            return None, f"not_a_whole_number:{n}"
        n = str(int(f))
    return int(n), None


def parse_float(s: Optional[str]) -> Optional[float]:
    if not s:
        return None
    m = re.search(r"\d+(?:\.\d+)?", s)
    return float(m.group(0)) if m else None


def programme_name(label: str) -> Optional[str]:
    """Alias table first; 'BS (Clinical Psychology)' -> 'BS Clinical Psychology'; else None."""
    lab = one_line(label)
    table = aliases()["programmes"]
    if lab in table:
        return table[lab]
    key = re.sub(r"\s+", "", lab).upper()
    for k, v in table.items():
        if re.sub(r"\s+", "", k).upper() == key:
            return v
    m = re.match(r"^([A-Za-z.\-]+)\s*\((.+)\)\s*$", lab)
    if m and re.search(r"[a-z]{3,}", m.group(2)):          # full words, not an acronym
        return f"{m.group(1)} {m.group(2)}"
    return None


def campus_codes_written(label: str) -> list[str]:
    """'ISB/LHR/KHI' -> ['ISB', 'LHR', 'KHI'] exactly as written (aliases resolve later)."""
    toks = re.split(r"\s*(?:/|,|&|\band\b|\n)\s*", one_line(label).replace("\n", "/"))
    return [t.strip().upper() for t in toks if t.strip() and t.strip().lower() not in EMPTY_VALUES]


def campus_from_text(text: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """Find a campus code in free text (button, caption, heading). Returns (code, note)."""
    if not text:
        return None, None
    for p in aliases()["campus_patterns"]:
        if re.search(p["pattern"], text, re.I):
            return p["code"], p.get("note")
    return None, None


def column_footnotes(header: list[str], blocks: list[dict]) -> dict[int, dict]:
    """Header '*** Misc. Charges per Semester' -> the paragraph starting '*** Misc. charges includes…'."""
    notes = [b for b in blocks if b["type"] == "paragraph" and b.get("footnote_marker")]
    out = {}
    for i, h in enumerate(header):
        m = re.match(r"^\s*(\*{1,4}|†{1,3}|‡)", h) or re.search(r"(\*{1,4}|†{1,3}|‡)\s*$", h)
        if not m:
            continue
        marker = m.group(1)
        hit = next((b for b in notes if b["footnote_marker"] == marker), None)
        if hit:
            out[i] = {"marker": marker, "block": hit["id"], "text": hit["text"]}
    return out


def split_multiline(row: list[str], cols: list[int]) -> tuple[list[list[str]], Optional[str]]:
    """A row whose cells hold several values on separate lines becomes several rows.

    Only splits when every multi-line cell among `cols` has the same number of
    lines; otherwise returns the row unchanged with a problem note.
    """
    counts = {i: len(row[i].split("\n")) for i in cols if i < len(row) and "\n" in row[i]}
    if not counts:
        return [row], None
    ks = set(counts.values())
    if len(ks) != 1:
        return [row], "multiline_cells_do_not_line_up: " + ", ".join(f"col{i}={k}" for i, k in counts.items())
    k = ks.pop()
    out = []
    for n in range(k):
        out.append([row[i].split("\n")[n].strip() if i in counts else row[i] for i in range(len(row))])
    return out, None


def is_section_row(block: dict, i: int) -> bool:
    row = block["rows"][i]
    if i in block["grid_meta"].get("full_width_rows", []):
        return True
    vals = {one_line(c) for c in row if one_line(c)}
    return len(vals) == 1 and len(row) > 2 and not re.search(r"\d{3}", next(iter(vals)))


def context_headings(blocks: list[dict]) -> dict[str, list[str]]:
    """For each block id: the heading texts (incl. collapsible buttons) above it, nearest last."""
    ctx: dict[str, list[str]] = {}
    stack: list[tuple[int, str]] = []
    for b in blocks:
        if b["type"] == "heading":
            lvl = b.get("level") or 3
            stack = [(l, t) for l, t in stack if l < lvl] + [(lvl, b["text"])]
        ctx[b["id"]] = [t for _, t in stack]
    return ctx


def jsonable(model: Any) -> dict:
    return model.model_dump(mode="json")
