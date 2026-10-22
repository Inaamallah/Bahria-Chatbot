"""Quality analysis for the test report. Reads a PageResult; changes nothing in it.

Test-only tooling: it inspects what the production pipeline produced.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from collections import Counter
from typing import Any, Optional

from ingestion import settings
from ingestion.extract import plain_text
from ingestion.extract.html_pages import block_hash, block_text, region_of, segment_body
from ingestion.extract.text_cleaning import one_line, word_count
from ingestion.page_pipeline import PageResult

NOISE_RE = re.compile(r"\b(read more|click here|learn more|view all|view more|see more|more info|download now)\b", re.I)
COPYRIGHT_RE = re.compile(r"©|\bcopyright\b|all rights reserved", re.I)
UAN_RE = re.compile(r"\bUAN\b|111[- ]?\d{3}[- ]?\d{3}", re.I)
CODE_RE = re.compile(r"function\s*\(|\bvar\s+\w+\s*=|document\.(getElement|write|querySelector)|window\.\w+|"
                     r"\$\(\s*['\"#.]|@media|\{\s*[a-z-]+\s*:\s*[^;{}]+;|<\/?(div|span|script|style)\b|"
                     r"=>\s*\{|\bjQuery\b", re.I)
MOJIBAKE_RE = re.compile(r"Ã.|â€|Â[\s\xa0]|�|Ø[\x80-\xbf]")
ENTITY_RE = re.compile(r"&(nbsp|amp|lt|gt|quot|apos|#\d+|#x[0-9a-f]+);", re.I)
URDU_WORD_RE = re.compile(r"[؀-ۿݐ-ݿ]+")


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^\w؀-ۿ]+", " ", s.lower()).split())


def kept_blocks(pr: PageResult) -> list[dict]:
    return [b for b in (pr.doc or {}).get("blocks", []) if b["type"] != "nav"]


def kept_text(pr: PageResult) -> str:
    return plain_text(kept_blocks(pr))


# --- 2 coverage --------------------------------------------------------------

def coverage(pr: PageResult) -> Optional[dict]:
    res = pr.html
    if res is None:
        return None
    segs = segment_body(res.soup, pr.fetch.final_url)
    nav_hashes = {block_hash(b) for b in pr.doc["blocks"] if b["type"] == "nav"}
    kept_norm = _norm(plain_text(pr.doc["blocks"]))
    fallback = res.method.startswith("fallback")
    rows = []
    for s in segs:
        text = block_text(s)
        if not one_line(text):
            continue
        reg = region_of(s["_el"], res.regions)
        if fallback and reg in ("header", "footer") and _norm(text) and _norm(text) in kept_norm                 and word_count(text) >= 3:
            label = f"kept, but it is {reg} text"
        elif reg == "header":
            label = "cut: header"
        elif reg == "footer":
            label = "cut: footer"
        elif reg == "main" and not fallback:
            label = "cut: nav" if (s["type"] == "nav" or block_hash(s) in nav_hashes) else "kept"
        else:
            n = _norm(text)
            if fallback and n and n in kept_norm:
                label = "kept"
            elif reg == "main":
                label = "not kept anywhere"          # main box exists but the fallback dropped it
            else:
                label = "not kept anywhere"
        rows.append({"label": label, "type": s["type"], "text": text, "words": word_count(text),
                     "region": reg})
    counts = Counter(r["label"] for r in rows)
    words = Counter()
    for r in rows:
        words[r["label"]] += r["words"]
    return {"rows": rows, "counts": dict(counts), "words": dict(words),
            "not_kept": [r for r in rows if r["label"] == "not kept anywhere"]}


def region_texts(pr: PageResult) -> dict[str, str]:
    res = pr.html
    out = {}
    for name in ("header", "footer"):
        el = res.regions.get(name) if res else None
        out[name] = "\n".join(block_text(b) for b in segment_body_el(el, pr)) if el is not None else ""
    return out


def segment_body_el(el, pr: PageResult) -> list[dict]:
    from ingestion.extract.html_pages import walk_blocks
    blocks, _ = walk_blocks(el, pr.fetch.final_url)
    return blocks


def header_menu_items(pr: PageResult) -> set[str]:
    res = pr.html
    if not res or res.regions.get("header") is None:
        return set()
    items = set()
    for a in res.regions["header"].find_all("a"):
        t = one_line(a.get_text(" "))
        if t and len(t.split()) <= 5:
            items.add(t.lower())
    return items


# --- 3 leaks -------------------------------------------------------------

def leaks(pr: PageResult) -> list[dict]:
    text = kept_text(pr)
    found = []
    if not text:
        return found
    if settings.FOOTER_CANARY.lower() in text.lower():
        found.append({"kind": "footer canary", "detail": settings.FOOTER_CANARY})
    for m in COPYRIGHT_RE.finditer(text):
        found.append({"kind": "copyright line", "detail": _ctx(text, m)})
    for m in UAN_RE.finditer(text):
        found.append({"kind": "UAN number", "detail": _ctx(text, m)})
    footer = region_texts(pr).get("footer", "") if pr.html else ""
    kn = _norm(text)
    for line in {one_line(l) for l in footer.split("\n")}:
        if word_count(line) >= 4 and _norm(line) and _norm(line) in kn:
            found.append({"kind": "footer text (campus address / links)", "detail": line[:200]})
    menu = header_menu_items(pr)
    if menu:
        for b in kept_blocks(pr):
            hits = [l["text"] for l in b.get("links", []) if l["text"].lower() in menu]
            if len(hits) < 3:        # fallback blocks carry no links: look for the menu words in the text
                bn = f" {_norm(block_text(b))} "
                hits = [m for m in sorted(menu) if _norm(m) and f" {_norm(m)} " in bn]
            if len(hits) >= 3:
                found.append({"kind": "top-menu items", "detail": f"{b['id']}: " + " · ".join(hits[:8])})
    for m in NOISE_RE.finditer(text):
        found.append({"kind": "noise phrase", "detail": _ctx(text, m)})
    seen = Counter(block_hash(b) for b in kept_blocks(pr) if word_count(block_text(b)) >= 5)
    for b in kept_blocks(pr):
        if seen.get(block_hash(b), 0) > 1:
            found.append({"kind": "repeated block", "detail": f"{b['id']}: {one_line(block_text(b))[:120]}"})
    for m in CODE_RE.finditer(text):
        found.append({"kind": "script/CSS fragment", "detail": _ctx(text, m)})
    return found


def _ctx(text: str, m: re.Match, w: int = 50) -> str:
    return one_line(text[max(0, m.start() - w): m.end() + w])


# --- 4 word diff -------------------------------------------------------------

def word_diff(pr: PageResult) -> Optional[dict]:
    if pr.html is not None:
        src, label = pr.html.main_text, "main box text"
    elif pr.pdf is not None:
        src, label = pr.pdf.main_text, "PyMuPDF full page text"
    else:
        return None
    if not src:
        return {"label": label, "ops": [], "missing": 0, "extra": 0, "note": "no main box on this page"}
    ext = plain_text([b for b in pr.doc["blocks"] if b["type"] != "ocr_line"])
    a, b = src.split(), ext.split()
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    ops, missing, extra = [], 0, 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            ops.append(("eq", " ".join(a[i1:i2])))
        else:
            if i2 > i1:
                ops.append(("del", " ".join(a[i1:i2])))
                missing += i2 - i1
            if j2 > j1:
                ops.append(("ins", " ".join(b[j1:j2])))
                extra += j2 - j1
    return {"label": label, "ops": ops, "missing": missing, "extra": extra,
            "src_words": len(a), "ext_words": len(b)}


# --- 5 second opinion ----------------------------------------------------------

def second_opinion(pr: PageResult, raw_html: Optional[str]) -> Optional[dict]:
    if pr.html is None or raw_html is None:
        return None
    import trafilatura
    theirs = trafilatura.extract(raw_html, url=pr.fetch.final_url, include_tables=True, favor_recall=True) or ""
    ours = plain_text(pr.doc["blocks"])
    ca, cb = Counter(_norm(ours).split()), Counter(_norm(theirs).split())
    common = sum((ca & cb).values())
    on = _norm(ours)
    tn = _norm(theirs)
    only_theirs = [l for l in {one_line(x) for x in theirs.split("\n")} if _norm(l) and _norm(l) not in on]
    only_ours = [one_line(block_text(b)) for b in pr.doc["blocks"]
                 if _norm(block_text(b)) and _norm(block_text(b)) not in tn and b["type"] != "table"]
    tables_only_ours = [b["id"] for b in pr.doc["blocks"] if b["type"] == "table"
                        and not all(_norm(" ".join(r)) in tn for r in b["rows"][:3] if _norm(" ".join(r)))]
    return {"ours_words": sum(ca.values()), "theirs_words": sum(cb.values()), "common_words": common,
            "pct_of_ours_in_theirs": round(100 * common / max(1, sum(ca.values())), 1),
            "pct_of_theirs_in_ours": round(100 * common / max(1, sum(cb.values())), 1),
            "only_theirs": sorted(only_theirs, key=len, reverse=True)[:60],
            "only_ours": only_ours[:60], "tables_only_ours": tables_only_ours}


# --- 6 tables -------------------------------------------------------------

def tables(pr: PageResult) -> list[dict]:
    out = []
    facts = (pr.parse or {}).get("facts", [])
    els = {}
    if pr.html is not None:
        for b in pr.html.blocks:
            if b["type"] == "table" and b.get("_el") is not None:
                els[b["id"]] = b["_el"]
    for b in pr.doc["blocks"] if pr.doc else []:
        if b["type"] != "table":
            continue
        meta = b.get("grid_meta", {})
        ncols = len(b["header"])
        issues = []
        for i, row in enumerate(b["rows"]):
            written = (meta.get("cells_written") or [None] * len(b["rows"]))[i] if i < len(meta.get("cells_written") or []) else None
            copied = [c for r, c in meta.get("copied", []) if r == i]
            missing = [c for r, c in meta.get("missing", []) if r == i]
            if written is not None and written != ncols and i not in meta.get("full_width_rows", []):
                what = "completed by the grid builder" if copied and not missing else \
                    ("still short after the grid builder" if missing else "different cell count")
                issues.append({"row": i, "kind": "cell count differs from header",
                               "detail": f"{written} cells written vs {ncols} header columns — {what}"})
            empties = [c for c, v in enumerate(row) if not one_line(v) and c not in missing]
            if empties and i not in meta.get("full_width_rows", []):
                issues.append({"row": i, "kind": "empty cells",
                               "detail": ", ".join(b["header"][c] or f"col {c}" for c in empties)})
        for r, c in meta.get("multiline", []):
            issues.append({"row": r, "kind": "cell with a line break",
                           "detail": f"{b['header'][c] or f'col {c}'}: " + b["rows"][r][c].replace("\n", " ⏎ ")})
        tfacts = [f for f in facts if f.get("table_block") == b["id"]]
        raw_html = None
        if b["id"] in els:
            raw_html = _raw_table_html(els[b["id"]], pr.fetch.final_url)
        out.append({"block": b, "raw_html": raw_html, "issues": issues, "facts": tfacts,
                    "parsed": b["id"] in (pr.parse or {}).get("tables_parsed", []),
                    "skip_reason": next((s["reason"] for s in (pr.parse or {}).get("tables_skipped", [])
                                         if s["block"] == b["id"]), None)})
    return out


def _raw_table_html(el, base: str) -> str:
    import copy
    from urllib.parse import urljoin
    t = copy.copy(el)
    for x in t.find_all(True):
        for attr in list(x.attrs):
            if attr.lower().startswith("on") or attr in ("style", "class", "id", "width", "height", "bgcolor"):
                del x.attrs[attr]
        if x.name == "img":
            x.replace_with(f"[image: {x.get('alt') or ''}]")
        elif x.get("href"):
            x["href"] = urljoin(base, x["href"])
    return str(t)


# --- 8 chunks ----------------------------------------------------------------

def chunk_checks(pr: PageResult) -> list[dict]:
    menu = header_menu_items(pr)
    out = []
    for c in pr.chunks:
        body = c["text"].split("\n\n", 1)[-1]
        words = body.split()
        flags = []
        n = c["body_words"]
        if c["kind"] == "text":
            if n < 50:
                flags.append("under 50 words")
            elif n < settings.CHUNK_MIN_WORDS:
                flags.append(f"under {settings.CHUNK_MIN_WORDS} words (end of page / section)")
        if n > 600:
            flags.append("over 600 words")
        nums = sum(1 for w in words if re.fullmatch(r"[\d,.\-/:%()]+", w))
        if words and nums / len(words) > 0.5:
            flags.append("mostly bare numbers")
        if menu:
            lines = [one_line(l).lower() for l in body.split("\n")]
            menu_lines = sum(1 for l in lines if l in menu)
            if lines and menu_lines / len(lines) > 0.5:
                flags.append("mostly menu text")
        out.append({**{k: v for k, v in c.items() if k != "embedding"}, "flags": flags,
                    "has_embedding": "embedding" in c})
    return out


# --- 9 hygiene -------------------------------------------------------------

def hygiene(pr: PageResult, raw_main_text: str) -> list[dict]:
    blocks = pr.doc["blocks"] if pr.doc else []
    texts = [block_text(b) for b in blocks]
    alltext = "\n".join(texts)
    res = []

    def add(name, ok, detail=""):
        res.append({"check": name, "result": "PASS" if ok is True else ("n/a" if ok is None else "FAIL"),
                    "detail": detail})
    m = MOJIBAKE_RE.findall(alltext)
    add("No mojibake (Ã, â€, �)", not m, ", ".join(sorted(set(m)))[:200])
    e = ENTITY_RE.findall(alltext)
    add("No leftover HTML entities (&nbsp;, &amp;)", not e, ", ".join(sorted({f'&{x};' for x in e})))
    raw_u = URDU_WORD_RE.findall(raw_main_text)
    ext_u = URDU_WORD_RE.findall(alltext)
    if not raw_u:
        add("Urdu script kept, in the right order", None, "no Urdu on this page")
    else:
        kept = Counter(ext_u) & Counter(raw_u)
        lost = sum((Counter(raw_u) - Counter(ext_u)).values())
        rev = len(raw_u) > 1 and ext_u == list(reversed(raw_u))
        order_ok = difflib.SequenceMatcher(None, raw_u, ext_u).ratio() > 0.9
        add("Urdu script kept, in the right order", (not rev) and order_ok and lost == 0,
            f"{sum(kept.values())}/{len(raw_u)} Urdu words kept" + ("; order REVERSED" if rev else "")
            + ("" if order_ok else "; order differs"))
    nfc_bad = [t[:60] for t in texts if unicodedata.normalize("NFC", t) != t]
    add("Unicode normalised to NFC", not nfc_bad, "; ".join(nfc_bad[:3]))
    ws_bad = [b["id"] for b, t in zip(blocks, texts) if re.search(r"\n\s*\n\s*\n", t) or re.search(r" {3,}", t)]
    add("No runs of blank lines or 3+ spaces", not ws_bad, ", ".join(ws_bad[:10]))
    dup = [h for h, n in Counter(block_hash(b) for b in blocks if word_count(block_text(b)) >= 8).items() if n > 1]
    sents = Counter(one_line(s) for t in texts for s in re.split(r"(?<=[.!?])\s+", t) if word_count(s) >= 10)
    dup_s = [s for s, n in sents.items() if n > 1]
    add("No text duplicated inside the document", not dup and not dup_s,
        (f"{len(dup)} repeated block(s); " if dup else "") + ("; ".join(s[:80] for s in dup_s[:3])))
    facts = (pr.parse or {}).get("facts", [])
    if not facts:
        add("Every number in a parsed row appears in the raw text", None, "no parsed rows")
    else:
        digits = set(re.findall(r"\d+", raw_main_text.replace(",", "")))
        missing = []
        for f in facts:
            for k, v in f.items():
                if isinstance(v, int) and not isinstance(v, bool) and k not in ("row_index", "programme_id"):
                    if str(v) not in digits:
                        missing.append(f"{k}={v} ({f.get('programme_label_raw') or f.get('fee_head') or ''})")
            d = f.get("date")
            if isinstance(d, dict) and d.get("raw_text") and _norm(d["raw_text"]) not in _norm(raw_main_text):
                missing.append(f"date '{d['raw_text']}'")
        add("Every number in a parsed row appears in the raw text", not missing, "; ".join(missing[:10]))
    return res


# --- known answers -------------------------------------------------------

def _fee(facts, label_re, campus_re=None):
    return [f for f in facts if f.get("_kind") == "fee_row" and re.search(label_re, f["programme_label_raw"], re.I)
            and (campus_re is None or re.search(campus_re, f.get("campus_label_raw") or "", re.I))]


def known_answers(pr: PageResult) -> list[dict]:
    """Guide Appendix A answers (observed 23 Sep 2026) for the pages they cover."""
    out = []
    key, url = pr.key or "", pr.url.lower()
    facts = (pr.parse or {}).get("facts", [])
    warnings = (pr.doc or {}).get("warnings", [])

    def chk(page, what, expected, observed, ok, note=""):
        out.append({"page": page, "check": what, "expected": expected, "observed": observed,
                    "status": "match" if ok is True else ("not tested" if ok is None else "differs"), "note": note})

    if key == "page:4666":
        p = "Fee structure 4666"
        chk(p, "title", "Fee Structure Fall - 2026 & Spring - 2027", pr.doc.get("title"),
            one_line(pr.doc.get("title") or "") == "Fee Structure Fall - 2026 & Spring - 2027")
        n = sum(1 for f in facts if f.get("_kind") == "fee_row")
        chk(p, "fee rows", "46", str(n), n == 46)
        bba = _fee(facts, r"^BBA$", r"LHR.*KHI")
        tbl = next((b for b in pr.doc["blocks"] if bba and b["id"] == bba[0]["table_block"]), None)
        copied = tbl and any(r == bba[0]["row_index"] for r, c in tbl["grid_meta"]["copied"])
        chk(p, "BBA second row (LHR/KHI) completed by the grid builder",
            "row exists; S.No + programme filled from the row above",
            (f"{len(bba)} row(s); cells copied: {bool(copied)}; " + (f"per cr {bba[0]['per_credit_hour']}, total {bba[0]['total_per_semester']}" if bba else "")),
            bool(bba) and bool(copied))
        cs = _fee(facts, r"^BS\s*\(CS\)$")
        if cs:
            f = cs[0]
            obs = f"{f['per_credit_hour']} × {f['first_sem_credit_hours']} = {f['first_sem_tuition']}; + {f['misc_per_semester']} = {f['total_per_semester']}"
            chk(p, "BS (CS) maths", "10,063 × 17 = 171,071; + 14,000 = 185,071", obs,
                (f["per_credit_hour"], f["first_sem_credit_hours"], f["first_sem_tuition"], f["misc_per_semester"],
                 f["total_per_semester"]) == (10063, 17, 171071, 14000, 185071)
                and not any("maths" in x for x in f["flags"]))
        else:
            chk(p, "BS (CS) maths", "10,063 × 17 = 171,071; + 14,000 = 185,071", "no BS (CS) row found", False)
        cp = _fee(facts, r"clinical\s*psych", r"LHR")
        chk(p, "BS (Clinical Psychology) LHR: no misc charge -> flagged", "misc empty, flagged",
            "; ".join(f"misc={f['misc_per_semester']} flags={f['flags']}" for f in cp) or "row not found",
            bool(cp) and all(f["misc_per_semester"] is None and "misc_empty" in f["flags"] for f in cp))
        dip = [f for f in facts if f.get("_kind") == "fee_row" and re.search(r"diploma", f["programme_label_raw"], re.I)
               and "campus_missing" in f["flags"]]
        chk(p, "Two diplomas list no campus -> flagged", "2 rows flagged campus_missing",
            f"{len(dip)}: " + "; ".join(f["programme_label_raw"] for f in dip), len(dip) == 2)
        ch = [f for f in facts if f.get("_kind") == "charge_row" and f.get("split_from_multiline")]
        amts = sorted(f["amount"] for f in ch if f["amount"] is not None)
        chk(p, "Allied-charges cell '15,000<br>10,000' becomes two rows", "two rows: 15,000 and 10,000",
            "; ".join(f"{f['fee_head']} = {f['amount']}" for f in ch) or "no split rows",
            15000 in amts and 10000 in amts)
        fn = next(iter((pr.parse or {}).get("footnotes", {}).values()), {})
        chk(p, "*** footnote attached to the misc column", "misc_per_semester -> '*** Misc. charges includes…'",
            (fn.get("misc_per_semester") or "not attached")[:120],
            bool(fn.get("misc_per_semester", "").startswith("***")))
    if "redirecttopagetemplate" in url and "pagecontentid=8895" in url:
        chk("Redirect 8895", "lands on page 5546", "page:5546", f"{key} via {len(pr.fetch.hops)} hop(s)", key == "page:5546")
    if key == "page:8895" and "pagetemplate" in url and "redirect" not in url:
        flagged = any(w.startswith(("failed_safety_checks", "very_little_text", "needs_js")) for w in warnings)
        chk("PageTemplate4 8895 opened directly", "near-empty page gets flagged",
            "failed_safety_checks / very_little_text / needs_js", "; ".join(warnings) or "no warnings", flagged)
    if key == "page:5546":
        p = "Admission plan 5546"
        ap = [f for f in facts if f.get("_kind") == "admission_plan_row"]
        ctx = {(f["programme"], f["term"], f["campus"]) for f in ap}
        chk(p, "programme, term and campus from the title row", "all three filled",
            "; ".join(str(c) for c in list(ctx)[:6]) or "no rows",
            bool(ap) and all(all(c) for c in ctx))
        wef = [f for f in ap if "24-oct-2026" in f["date"]["raw_text"].lower().replace(" ", "")]
        chk(p, "'w.e.f 24-Oct-2026' -> date + with_effect_from", "2026-10-24, with_effect_from",
            "; ".join(f"{f['date']['dates']} {f['date']['qualifier']}" for f in wef) or "text not found",
            bool(wef) and all(f["date"]["dates"] == ["2026-10-24"] and f["date"]["qualifier"] == "with_effect_from" for f in wef))
        wd = [f["weekday_check"] for f in ap if f["weekday_check"] in ("pass", "fail")]
        chk(p, "weekday cross-check", "all pass (4 rows in the guide)",
            f"{wd.count('pass')} pass, {wd.count('fail')} fail", bool(wd) and "fail" not in wd)
    if key == "page:3172":
        p = "Academic calendar 3172"
        toggles = [b for b in pr.doc["blocks"] if b["type"] == "heading" and b.get("from") == "toggle"]
        tables_n = sum(1 for b in pr.doc["blocks"] if b["type"] == "table")
        chk(p, "9 collapsible sections", "9", f"{len(toggles)} toggle headings, {tables_n} tables", len(toggles) == 9)
        cal = [f for f in facts if f.get("_kind") == "calendar_row"]
        labels = sorted({f["campus_label_raw"] or "—" for f in cal})
        chk(p, "campus from the button text", "e.g. 'Activities/ Events — BUIC (E-8)' -> E8",
            "; ".join(labels)[:300], bool(cal) and all(f["campus"] for f in cal))
        two = [f for f in cal if re.search(r"20\s*jun\s*&\s*25\s*jul\s*26", f["date"]["raw_text"], re.I)]
        chk(p, "'20 Jun & 25 Jul 26' -> two dates", "2026-06-20, 2026-07-25",
            "; ".join(str(f["date"]["dates"]) for f in two) or "text not found",
            bool(two) and all(f["date"]["dates"] == ["2026-06-20", "2026-07-25"] for f in two))
        conv = [f for f in cal if re.search(r"as convenient", f["date"]["raw_text"], re.I)]
        chk(p, "'As convenient' -> status tbd", "tbd", ", ".join({f["date"]["status"] for f in conv}) or "text not found",
            bool(conv) and all(f["date"]["status"] == "tbd" for f in conv))
    if "pagetemplate5" in (pr.fetch.final_url or "").lower() or \
            re.search(r"\blibrary\b", (pr.doc or {}).get("title") or "", re.I):
        p = "Library page"
        chk(p, "different layout -> fallback with an alert", "fallback + no_template_match",
            f"{pr.doc['extraction']['method']}; " + "; ".join(w for w in warnings if "template" in w or "fallback" in w),
            pr.doc["extraction"]["method"].startswith("fallback"))
        st = pr.stability
        chk(p, "visitor counter does not change the fingerprint", "stable",
            "stable" if st.get("stable") else ("NOT stable" if st.get("stable") is False else st.get("note", "")),
            st.get("stable") if st.get("tested") or st.get("stable") is not None else None)
    if pr.kind == "pdf" and re.search(r"admission", (pr.doc.get("title") or "") + url, re.I) \
            and re.search(r"polic", (pr.doc.get("title") or "") + url, re.I):
        p = "Admission Policy PDF"
        prod = " ".join(f"{k}={v}" for k, v in pr.pdf.metadata.items() if k in ("producer", "creator"))
        chk(p, "producer ABBYY FineReader -> ocr: true + warning", "ocr true, text_layer_is_ocr_trust_numbers_less",
            f"{prod}; ocr={pr.doc['extraction']['ocr']}",
            pr.doc["extraction"]["ocr"] and "text_layer_is_ocr_trust_numbers_less" in warnings)
    if re.search(r"scholarship", (pr.doc or {}).get("title") or "", re.I) and pr.embedded_images:
        st = Counter(i.get("status") for i in pr.embedded_images)
        chk("Scholarships page", "portrait photos -> no_text_found_skipped", "all photos skipped",
            ", ".join(f"{k}: {v}" for k, v in st.items()),
            None if st.get("not_tested") else st.get("no_text_found_skipped", 0) > 0 and not st.get("ocr"))
    return out


# --- problems, ranked -------------------------------------------------------

RANK_NAMES = {1: "wrong numbers or dates", 2: "lost content", 3: "junk and noise", 4: "pipeline / other"}


def problems(pr: PageResult, a: dict) -> list[dict]:
    P = []

    def add(rank, text):
        P.append({"rank": rank, "category": RANK_NAMES[rank], "problem": text})
    if pr.error:
        add(2, f"not processed: {pr.error}")
        return P
    v = pr.validation
    for r in (v.rows if v else []):
        if r["outcome"] != "PASS":
            num = any(k in " ".join(r["reasons"]) for k in ("maths", "range", "number", "jump", "multiline", "date_unparsed", "weekday", "ocr"))
            add(1 if num else 4, f"row {r['index']} [{r['label']}] {r['outcome']}: {', '.join(r['reasons'])}")
    for r in (v.page_reasons if v else []):
        rank = 1 if any(k in r["check"] for k in ("Maths", "range", "jump", "OCR", "Day of week")) else \
            2 if any(k in r["check"] for k in ("Empty", "fallback", "JavaScript", "Layout")) else 4
        add(rank, f"{r['check']}: {r['outcome']} — {r['detail']}")
    for h in a.get("hygiene", []):
        if h["result"] == "FAIL":
            add(1 if "number" in h["check"] else 3, f"hygiene: {h['check']} — {h['detail']}")
    for k in a.get("known", []):
        if k["status"] == "differs":
            rank = 1 if any(x in k["check"].lower() for x in ("maths", "date", "misc", "row", "two")) else 2
            add(rank, f"known answer differs — {k['page']}: {k['check']} (expected {k['expected']}; got {k['observed']})")
    cov = a.get("coverage")
    for r in (cov or {}).get("rows", []):
        if r["label"].startswith("kept, but"):
            add(3, f"fallback kept {r['region']} text: {one_line(r['text'])[:120]}")
    if cov and cov["not_kept"]:
        w = sum(r["words"] for r in cov["not_kept"])
        add(2, f"{len(cov['not_kept'])} text block(s) ({w} words) not kept anywhere (outside header/main/footer)")
    wd = a.get("diff")
    if wd and wd.get("missing"):
        add(2, f"word diff: {wd['missing']} word(s) of the {wd['label']} missing from the extraction")
    for t in a.get("tables", []):
        for i in t["issues"]:
            if i["kind"] == "cell count differs from header" and "still short" in i["detail"]:
                add(2 if not t["parsed"] else 1, f"table {t['block']['id']} row {i['row']}: {i['detail']}")
        if not t["parsed"] and t["skip_reason"] and pr.parse is not None:
            add(4, f"table {t['block']['id']} not parsed: {t['skip_reason']}")
    for l in a.get("leaks", []):
        add(3, f"leak: {l['kind']} — {l['detail']}")
    for c in a.get("chunks", []):
        for f in c["flags"]:
            if "end of page" not in f:
                add(3, f"chunk {c['chunk_id']}: {f}")
    st = pr.stability
    if st.get("tested") and st.get("stable") is False:
        add(4, "fingerprint NOT stable between two fetches 5 s apart — change detection would fire every run")
    for w in (pr.doc or {}).get("warnings", []):
        if w.startswith(("no_template_match", "failed_safety_checks", "very_little_text", "needs_js", "fallback_found_no")):
            add(2, f"warning: {w}")
    for n in pr.not_tested:
        add(4, n)
    if pr.parser_note and "not built" in pr.parser_note:
        add(4, pr.parser_note)
    P.sort(key=lambda p: p["rank"])
    return P


def analyze(pr: PageResult, raw_html: Optional[str]) -> dict[str, Any]:
    a: dict[str, Any] = {}
    if pr.error or pr.doc is None:
        a["problems"] = problems(pr, a)
        return a
    a["coverage"] = coverage(pr)
    a["leaks"] = leaks(pr)
    a["diff"] = word_diff(pr)
    a["second"] = second_opinion(pr, raw_html)
    a["tables"] = tables(pr)
    a["chunks"] = chunk_checks(pr)
    raw_main = pr.html.main_text if pr.html and pr.html.main_text else \
        (pr.pdf.main_text if pr.pdf else plain_text(pr.doc["blocks"]))
    if pr.html is not None and pr.html.method.startswith("fallback") and raw_html:
        raw_main = one_line(pr.html.soup.get_text(" "))
    a["hygiene"] = hygiene(pr, raw_main)
    a["known"] = known_answers(pr)
    a["problems"] = problems(pr, a)
    return a
