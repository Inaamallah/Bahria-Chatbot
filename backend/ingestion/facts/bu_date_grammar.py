"""BU date grammar (guide §6.8 step 6).

    16 Mar 26            -> 2026-03-16
    20 Jun & 25 Jul 26   -> 2026-06-20, 2026-07-25   (the year is shared)
    16-20 Mar 26         -> range 2026-03-16 .. 2026-03-20
    w.e.f 24-Oct-2026    -> 2026-10-24, qualifier with_effect_from
    As convenient        -> status tbd, no date
    -                    -> no event
    01-Mar               -> --03-01, year_known = false (never "upcoming")
"""
from __future__ import annotations

import re
from datetime import date
from typing import Optional

from ingestion.facts.fact_rows import DateFact

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
MON = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
ORD = r"(?:st|nd|rd|th)?"
WEEKDAY_RE = re.compile(r"\b(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)(?:day|nesday|sday|rsday|urday)?\b\.?", re.I)
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

ATOM_RE = re.compile(
    rf"(?P<C>(?P<cd>\d{{1,2}})[/.\-](?P<cm>\d{{1,2}})[/.\-](?P<cy>\d{{4}}|\d{{2}})(?!\d))"
    rf"|(?P<D>\b(?P<dd>\d{{1,2}}){ORD}\s*(?P<dconn>-|to|&|and|,)\s*(?=\d{{1,2}}{ORD}[\s\-/.]*{MON}\b))"
    rf"|(?P<A>\b(?P<ad>\d{{1,2}}){ORD}[\s\-/.]*(?P<am>{MON})\b\.?(?:[\s\-/.,']*(?P<ay>\d{{4}}|\d{{2}})(?![\d:]))?)"
    rf"|(?P<B>\b(?P<bm>{MON})\b\.?[\s\-]*(?P<bd>\d{{1,2}}){ORD},?\s*(?P<by>\d{{4}})\b)"
    rf"|(?P<E>\b(?P<em>{MON})\b\.?[\s\-,']*(?P<ey>\d{{4}})\b)",
    re.I,
)
TBD_RE = re.compile(r"as convenient|to be (announced|notified|decided|confirmed)|will be (announced|notified)|\btba\b|\btbd\b|\btbc\b", re.I)
WEF_RE = re.compile(r"\bw\.?\s*e\.?\s*f\.?(?=\s|\d|$)|with effect from", re.I)
ONWARDS_RE = re.compile(r"\bonwards?\b", re.I)
DEADLINE_RE = re.compile(r"\b(till|until|up ?to|last date|not later than|before)\b", re.I)
TENTATIVE_RE = re.compile(r"\btentative(ly)?\b|\(t\)", re.I)
TIME_RE = re.compile(r"\b\d{1,2}(:\d{2})?\s*(am|pm|a\.m\.|p\.m\.)|\b\d{1,2}:\d{2}\b", re.I)
EMPTY = {"", "-", "--", "---", "—", "–", "n/a", "na", "nil", "none", "x"}


def _year(y: Optional[str]) -> Optional[int]:
    if not y:
        return None
    y = int(y)
    return 2000 + y if y < 100 else y


def _mon(s: str) -> int:
    return MONTHS[s[:3].lower()]


def parse_bu_date(text: str) -> DateFact:
    raw = text or ""
    s = raw.replace("–", "-").replace("—", "-").replace("‒", "-")
    s = " ".join(s.split())
    fact = DateFact(raw_text=raw)
    if s.lower().strip(" .") in EMPTY:
        fact.status = "none"
        return fact

    if WEF_RE.search(s):
        fact.qualifier = "with_effect_from"
        s = WEF_RE.sub(" ", s)
    elif ONWARDS_RE.search(s):
        fact.qualifier = "onwards"
        s = ONWARDS_RE.sub(" ", s)
    elif DEADLINE_RE.search(s):
        fact.qualifier = "deadline"
    tentative = bool(TENTATIVE_RE.search(s))
    s = TENTATIVE_RE.sub(" ", s)
    wd = WEEKDAY_RE.search(s)
    if wd:
        fact.weekday_raw = wd.group(0).strip(" .")
        s = WEEKDAY_RE.sub(" ", s)
    s = TIME_RE.sub(" ", s)
    s = s.replace("(", " ").replace(")", " ")

    atoms: list[dict] = []   # {d, m, y, kind, start, end}
    for m in ATOM_RE.finditer(s):
        if m.group("C"):
            atoms.append({"d": int(m.group("cd")), "m": int(m.group("cm")), "y": _year(m.group("cy")),
                          "span": m.span()})
        elif m.group("D"):
            atoms.append({"d": int(m.group("dd")), "m": None, "y": None, "span": m.span(),
                          "conn": m.group("dconn").lower(), "bare": True})
        elif m.group("A"):
            atoms.append({"d": int(m.group("ad")), "m": _mon(m.group("am")), "y": _year(m.group("ay")),
                          "span": m.span()})
        elif m.group("B"):
            atoms.append({"d": int(m.group("bd")), "m": _mon(m.group("bm")), "y": _year(m.group("by")),
                          "span": m.span()})
        elif m.group("E"):
            atoms.append({"d": None, "m": _mon(m.group("em")), "y": _year(m.group("ey")),
                          "span": m.span(), "month_only": True})

    if not atoms:
        if TBD_RE.search(s):
            fact.status = "tbd"
        else:
            fact.status = "unparsed"
        return fact

    # bare days ("16-" in "16-20 Mar 26") take month from the next atom
    for i, a in enumerate(atoms):
        if a.get("bare"):
            nxt = next((b for b in atoms[i + 1:] if b["m"]), None)
            if nxt:
                a["m"] = nxt["m"]
    # a missing year is shared from the next atom that has one, else the previous one
    for i, a in enumerate(atoms):
        if a["y"] is None:
            nxt = next((b["y"] for b in atoms[i + 1:] if b["y"]), None)
            prv = next((b["y"] for b in reversed(atoms[:i]) if b["y"]), None)
            a["y"] = nxt or prv
            a["year_from"] = "shared" if (nxt or prv) else None

    # connector between atoms: range or list
    kinds = []
    for a, b in zip(atoms, atoms[1:]):
        between = s[a["span"][1]:b["span"][0]].lower()
        conn = a.get("conn") or between
        kinds.append("range" if re.search(r"-|\bto\b|\btill\b|\buntil\b", conn) else "list")

    iso: list[str] = []
    year_known = True
    for a in atoms:
        if a["m"] is None:
            continue
        if a["y"] is None:
            year_known = False
            iso.append(f"--{a['m']:02d}-{a['d']:02d}" if a["d"] else f"--{a['m']:02d}")
            continue
        if a.get("month_only"):
            iso.append(f"{a['y']:04d}-{a['m']:02d}")
            continue
        try:
            iso.append(date(a["y"], a["m"], a["d"]).isoformat())
        except ValueError:
            fact.status = "unparsed"
            fact.dates = []
            return fact
    # a range like "28 Dec - 3 Jan 27" starts in the previous year
    if len(iso) == 2 and kinds == ["range"] and year_known and iso[0] > iso[1] \
            and atoms[0].get("year_from") == "shared":
        y, rest = iso[0].split("-", 1)
        iso[0] = f"{int(y) - 1}-{rest}"

    fact.dates = iso
    fact.year_known = year_known
    if len(iso) == 1:
        fact.date_kind = "month" if atoms[-1].get("month_only") else "single"
    elif len(iso) == 2 and kinds == ["range"]:
        fact.date_kind = "range"
    else:
        fact.date_kind = "list"
    fact.status = "tentative" if tentative else "confirmed"
    return fact


def weekday_check(iso: str, weekday_raw: Optional[str]) -> str:
    """'pass' / 'fail' / 'n/a' — is '15-Sep-2026 Tuesday' really a Tuesday?"""
    if not weekday_raw or not iso or iso.startswith("--") or len(iso) != 10:
        return "n/a"
    w = weekday_raw.lower()[:3]
    if w not in WEEKDAYS:
        return "n/a"
    return "pass" if date.fromisoformat(iso).weekday() == WEEKDAYS.index(w) else "fail"


def timing(fact: DateFact, today: date) -> str:
    if fact.status in ("tbd", "none", "unparsed") or not fact.dates or not fact.year_known:
        return "unknown"
    ds = [date.fromisoformat(d) for d in fact.dates if len(d) == 10]
    if not ds:
        return "unknown"
    if fact.date_kind == "range":
        if ds[-1] < today:
            return "past"
        return "upcoming" if ds[0] > today else "ongoing"
    if max(ds) < today:
        return "past"
    if min(ds) >= today:
        return "upcoming"
    return "partly_past"
