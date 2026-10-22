"""A4 classify (guide §6.7): page type by CONTENT, not by a fixed list of IDs.

Three signals, added together: title words, table shape, URL shape (hint only).
Also: term detection (current / upcoming / archived, Asia/Karachi) and the
personal-data scan that marks merit lists and other name lists pii_blocked.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from ingestion import settings
from ingestion.extract.html_pages import block_text

# (pattern, weight) per type; matched against the title (x1) and the first text (x0.5)
TITLE_WORDS: dict[str, list[tuple[str, float]]] = {
    "fee_structure": [(r"\bfee\s*structure\b", 4), (r"\bfees?\b", 2), (r"\btuition\b", 2)],
    "academic_calendar": [(r"\bacademic\s+calendar\b", 4), (r"\bcalendar\b", 2)],
    "admission_plan": [(r"\badmission\s+(plan|schedule)\b", 4), (r"\badmissions?\b", 1),
                       (r"\bentrance\s+test\b|\bbuet\b", 1)],
    "scholarship": [(r"\bscholarships?\b", 4), (r"\bfinancial\s+aid\b|\bneed[- ]based\b", 2)],
    "merit_list": [(r"\bmerit\s+list\b", 5), (r"\bhonou?rs?\s+(list|roll)\b|\bdean'?s\s+list\b|\bshortlist", 4),
                   (r"\bselected\s+candidates\b|\bsuccessful\s+candidates\b|\bresult\b", 2)],
    "faculty_directory": [(r"\bfaculty\b", 3), (r"\bstaff\s+directory\b", 3)],
    "programme_detail": [(r"\b(bs|bba|mba|ms|mphil|phd|bsc|msc|llb|mbbs|bds|pharm-?d|dpt)\b", 1),
                         (r"\bprogramme|program\b", 1)],
    "programme_catalogue": [(r"\bprograms?\s+offered\b|\bprogrammes\b|\bundergraduate\s+programs\b", 3)],
    "contact": [(r"\bcontact\s+us\b|\bcontacts?\b", 3)],
    "news_event": [(r"\bnews\b|\bevents?\b|\bseminar\b|\bworkshop\b|\bconference\b|\bcelebrat", 2)],
    "policy_document": [(r"\bpolicy\b|\brules\b|\bregulations?\b|\bhandbook\b|\bprospectus\b|\bstatutes?\b", 3)],
}
# header keywords per type (table shape)
TABLE_SHAPE: dict[str, list[tuple[str, float]]] = {
    "fee_structure": [(r"per\s*cr|credit\s*hour|cr\.?\s*hr", 2), (r"tuition", 2), (r"total\s+fee|total", 1),
                      (r"misc", 1)],
    "academic_calendar": [(r"academic\s+activit|activit(y|ies)", 2), (r"\b(fall|spring|summer)\b", 2)],
    "admission_plan": [(r"\bday\b", 1), (r"\bdate\b", 1), (r"activit|event|description|schedule", 1),
                       (r"programme\s+for|program\s+for", 3)],
    "merit_list": [(r"\bname\b", 1), (r"father|guardian", 2), (r"cnic|b-?form", 2), (r"roll|enrol+ment|reg", 1),
                   (r"merit|aggregate|marks|score", 2)],
    "faculty_directory": [(r"designation", 2), (r"qualification", 2), (r"email", 1)],
    # one teacher's own page: a "Personal Information" box and a "Qualification" table, no list of people
    "faculty_profile": [(r"personal\s+information", 3), (r"qualification", 1)],
}
URL_HINTS: list[tuple[str, str, float]] = [
    (r"roadmapid=", "programme_detail", 2), (r"programtype=", "programme_catalogue", 2),
    (r"/home/faculty(?!details)", "faculty_directory", 2), (r"/home/facultydetails", "faculty_profile", 4),
    (r"\.pdf($|\?)", "policy_document", 1),
    (r"/home/campus", "contact", 1),
]
TERM_RE = re.compile(r"\b(fall|spring|summer)\s*[-–,]?\s*(20\d{2}|\d{2})(?!\d)", re.I)
CNIC_RE = re.compile(r"\b\d{5}-\d{7}-\d\b")
ENROLL_RE = re.compile(r"\b\d{2}-\d{6}-\d{3}\b")


@dataclass
class Classification:
    page_type: str
    score: float
    runner_up: Optional[str]
    runner_up_score: float
    signals: dict[str, dict[str, float]]
    terms: list[dict]
    term_status: Optional[str]
    pii_blocked: bool
    pii_reasons: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def term_status(season: str, year: int, today: date) -> str:
    (sm, sd), (em, ed) = settings.TERM_WINDOWS[season]
    start = date(year, sm, sd)
    end = date(year + (1 if (em, ed) < (sm, sd) else 0), em, ed)
    if today < start:
        return "upcoming"
    return "archived" if today > end else "current"


def detect_terms(text: str, today: date, where: str) -> list[dict]:
    out, seen = [], set()
    for m in TERM_RE.finditer(text):
        season = m.group(1).lower()
        y = int(m.group(2))
        y = 2000 + y if y < 100 else y
        label = f"{season.title()} {y}"
        if label in seen:
            continue
        seen.add(label)
        out.append({"term": label, "status": term_status(season, y, today), "found_in": where})
    return out


def _score(patterns, text: str, weight: float = 1.0) -> float:
    return sum(w * weight for p, w in patterns if re.search(p, text, re.I))


def classify(doc_title: Optional[str], blocks: list[dict], url: str, today: date,
             content_type: str = "text/html") -> Classification:
    title = doc_title or ""
    first = " ".join(block_text(b) for b in blocks if b["type"] in ("paragraph", "heading", "ocr_line"))[:600]
    headers = " | ".join(
        " ".join([b.get("caption") or ""] + b.get("header", [])) for b in blocks if b["type"] == "table")
    signals: dict[str, dict[str, float]] = {}
    for t in set(TITLE_WORDS) | set(TABLE_SHAPE) | {h[1] for h in URL_HINTS}:
        s = {
            "title_words": _score(TITLE_WORDS.get(t, []), title),
            "body_words": _score(TITLE_WORDS.get(t, []), first, 0.5),
            "table_shape": _score(TABLE_SHAPE.get(t, []), headers),
            "url_hint": sum(w for p, tt, w in URL_HINTS if tt == t and re.search(p, url, re.I)),
        }
        if any(s.values()):
            signals[t] = s
    totals = sorted(((sum(s.values()), t) for t, s in signals.items()), reverse=True)
    notes = []
    if totals and totals[0][0] >= 3:
        score, page_type = totals[0]
    else:
        score, page_type = (totals[0][0] if totals else 0.0), "general"
        notes.append("no type scored >= 3; classified as general")
    runner = next(((s, t) for s, t in totals if t != page_type), (0.0, None))

    terms = detect_terms(title, today, "title")
    if not terms:
        terms = detect_terms(headers, today, "table_headers") or detect_terms(first, today, "body_start")
    statuses = {t["status"] for t in terms}
    tstat = "current" if "current" in statuses else ("upcoming" if "upcoming" in statuses
                                                     else ("archived" if statuses else None))

    # personal-data scan (§6.9): CNIC / roll-number patterns, long name lists
    all_text = "\n".join(block_text(b) for b in blocks)
    pii = []
    cn, en = len(CNIC_RE.findall(all_text)), len(ENROLL_RE.findall(all_text))
    if cn >= 5:
        pii.append(f"{cn} CNIC-like numbers")
    if en >= 10:
        pii.append(f"{en} enrolment-number patterns")
    for b in blocks:
        if b["type"] == "table" and len(b["rows"]) >= 15:
            h = " ".join(b["header"]).lower()
            if re.search(r"\bname\b", h) and re.search(r"father|cnic|roll|enrol|reg|merit|marks|aggregate|s\.?\s*no", h):
                pii.append(f"table {b['id']}: {len(b['rows'])} rows with a name column")
    if page_type == "merit_list":
        pii.append("page type is merit_list / name list")
    if pii and not settings.BLOCK_PERSONAL_DATA_PAGES:
        notes.append("lists people; published openly by BU, so kept (settings.BLOCK_PERSONAL_DATA_PAGES is off)")
    return Classification(page_type, round(score, 2), runner[1], round(runner[0], 2), signals, terms, tstat,
                          bool(pii) and settings.BLOCK_PERSONAL_DATA_PAGES, pii, notes)
