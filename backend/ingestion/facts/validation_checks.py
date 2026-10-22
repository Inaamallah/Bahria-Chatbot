"""A6 validate (guide §6.9): checks before trusting. Outcome per row and per page.

PASS -> published; PASS WITH FLAG -> published with a note;
QUARANTINE -> waits for an admin, old verified data keeps serving.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ingestion import settings

PASS, FLAG, QUAR = "PASS", "PASS WITH FLAG", "QUARANTINE"
RANK = {PASS: 0, FLAG: 1, QUAR: 2}

QUARANTINE_FLAGS = ("tuition_maths_mismatch", "total_maths_mismatch", "per_credit_hour_out_of_range",
                    "big_jump", "not_a_number", "several_numbers_in_cell", "not_a_whole_number",
                    "multiline_cells_do_not_line_up", "ocr_numbers_need_human_approval")
FLAG_FLAGS = ("misc_empty", "campus_missing", "term_missing", "weekday_mismatch", "date_unparsed",
              "_missing", "amount_missing")


def flag_outcome(flag: str) -> str:
    if flag.startswith("info:") or flag.startswith("split_from_multiline_cell"):
        return PASS
    if any(q in flag for q in QUARANTINE_FLAGS):
        return QUAR
    return FLAG


def worst(outcomes) -> str:
    return max(outcomes, key=lambda o: RANK[o], default=PASS)


@dataclass
class Validation:
    page_outcome: str
    page_reasons: list[dict]                 # {"check", "outcome", "detail"}
    rows: list[dict]                         # {"index", "kind", "label", "outcome", "reasons"}
    publish_gate: dict
    searchable: bool
    checks: list[dict] = field(default_factory=list)   # every check: ran / not applicable

    def dump(self) -> dict:
        return {"page_outcome": self.page_outcome, "page_reasons": self.page_reasons,
                "publish_gate": self.publish_gate, "searchable": self.searchable,
                "checks": self.checks, "rows": self.rows}


def _row_label(f: dict) -> str:
    k = f.get("_kind")
    if k == "fee_row":
        return f"{f['programme_label_raw']} · {f.get('campus_label_raw') or '(no campus)'}"
    if k == "charge_row":
        return f"{f['fee_head']} = {f.get('amount_raw')}"
    if k == "programme_row":
        return f"{f['programme_label_raw']} · {f.get('campus') or '(no campus)'} · {f.get('department') or ''}"
    if k == "eligibility_row":
        return f"{f.get('programme_label_raw') or ''}: {f['qualification'][:60]}"
    if k == "faculty_row":
        return f"{f['name']} · {f.get('campus') or f.get('campus_label_raw') or '(no campus)'}"
    if k == "contact_row":
        return f"{f.get('office') or ''} · {f.get('email') or f.get('phone') or ''}"
    return f"{f.get('activity', '')[:60]} · {f.get('term') or ''} · {f.get('campus') or ''}"


def validate(*, key: str, page_type: str, extraction_method: str, warnings: list[str], ocr: bool,
             pii_blocked: bool, pii_reasons: list[str], terms: list[str], parse: Optional[dict],
             previous: Optional[dict], others: dict[str, dict], table_headers: dict[str, list[str]],
             fingerprint_changed: Optional[bool]) -> Validation:
    reasons: list[dict] = []
    checks: list[dict] = []
    critical = page_type in settings.CRITICAL_PAGE_TYPES

    def check(name, applies, outcome=PASS, detail=""):
        checks.append({"check": name, "ran": applies, "outcome": outcome if applies else None, "detail": detail})
        if applies and outcome != PASS:
            reasons.append({"check": name, "outcome": outcome, "detail": detail})

    # rows ------------------------------------------------------------------
    rows = []
    facts = (parse or {}).get("facts", [])
    prev_facts = {}
    if previous and previous.get("fee_index"):
        prev_facts = previous["fee_index"]
    maths_fail = range_fail = jump_fail = 0
    for i, f in enumerate(facts):
        flags = list(f.get("flags", []))
        if f.get("_kind") == "fee_row":
            pch = f.get("per_credit_hour")
            lo, hi = settings.PER_CREDIT_HOUR_RANGE
            if pch is not None and not (lo <= pch <= hi):
                flags.append(f"per_credit_hour_out_of_range ({pch:,} not in {lo:,}–{hi:,})")
                range_fail += 1
            k = f"{f['programme_label_raw']}|{f.get('campus_label_raw')}"
            old = prev_facts.get(k)
            if old:
                for fld in ("per_credit_hour", "total_per_semester"):
                    a, b = old.get(fld), f.get(fld)
                    if a and b and abs(b - a) / a > settings.BIG_JUMP_RATIO:
                        flags.append(f"big_jump: {fld} {a:,} -> {b:,}")
                        jump_fail += 1
            if any("maths_mismatch" in x for x in flags):
                maths_fail += 1
        if ocr:
            flags.append("ocr_numbers_need_human_approval")
        outcome = worst(flag_outcome(x) for x in flags) if flags else PASS
        rows.append({"index": i, "kind": f.get("_kind"), "label": _row_label(f), "outcome": outcome,
                     "reasons": [x for x in flags if not x.startswith("info:")],
                     "info": [x[5:] for x in flags if x.startswith("info:")]})

    is_fee = page_type == "fee_structure" and parse is not None
    check("Maths adds up (tuition = rate x credit hours; total = tuition + misc)", is_fee,
          QUAR if maths_fail else PASS, f"{maths_fail} row(s) failed" if maths_fail else "all fee rows add up")
    check("Sensible range (per-credit-hour fee 1,000–50,000)", is_fee,
          QUAR if range_fail else PASS, f"{range_fail} row(s) out of range" if range_fail else "")
    check("Big jump (> 30% since last version)", is_fee and bool(prev_facts),
          QUAR if jump_fail else PASS, f"{jump_fail} change(s)" if jump_fail else
          ("" if prev_facts else "no previous version to compare"))

    # page -----------------------------------------------------------------
    pflags = (parse or {}).get("page_flags", [])
    empty = [p for p in pflags if p.startswith("empty_page")]
    check("Empty page (0 rows on a watched page)", parse is not None,
          QUAR if empty and critical else (FLAG if empty else PASS),
          (empty[0] + (" — keep the old version, alert" if critical else "")) if empty else "")
    layout = [p for p in pflags if p.startswith("layout_changed")]
    prev_headers = (previous or {}).get("table_headers") or {}
    changed_headers = []
    for bid, h in table_headers.items():
        if prev_headers and bid in prev_headers and prev_headers[bid] != h:
            changed_headers.append(bid)
    check("Layout changed (expected columns missing / columns differ from last version)",
          parse is not None, QUAR if (layout or changed_headers) else PASS,
          "; ".join(layout + [f"{b}: columns differ from previous version" for b in changed_headers]))
    caption_issues = [p for p in pflags if "title row not in" in p]
    if caption_issues:
        check("Hidden context from the title row", True, FLAG, "; ".join(caption_issues))
    dup = []
    if critical and terms:
        for okey, v in others.items():
            if okey != key and v.get("page_type") == page_type and set(v.get("terms") or []) & set(terms):
                dup.append(f"{okey} also claims {sorted(set(v['terms']) & set(terms))}")
    check("Duplicate term (two pages claim the same term)", critical and bool(terms),
          QUAR if dup else PASS, "; ".join(dup) + ("; admin chooses" if dup else ""))
    if page_type in ("academic_calendar", "admission_plan") and parse is not None:
        wd = [r for r, f in zip(rows, facts) if f.get("weekday_check") in ("pass", "fail")]
        bad = [r for r in wd if "weekday_mismatch" in r["reasons"]]
        check("Day of week matches the date", bool(wd), FLAG if bad else PASS,
              f"{len(wd) - len(bad)}/{len(wd)} rows matched")
        past = sum(1 for f in facts if f.get("timing") == "past")
        check("Past events marked past, never upcoming", True, PASS, f"{past} past event row(s)")
    check("Personal data scan", True, PASS,
          ("pii_blocked: " + "; ".join(pii_reasons) + " — never searchable; title and link only")
          if pii_blocked else "no personal-data pattern found")
    miss = sum(1 for r in rows if any(x in " ".join(r["reasons"]) for x in ("misc_empty", "campus_missing", "_missing")))
    check("Missing values", parse is not None, FLAG if miss else PASS,
          f"{miss} row(s) with missing values — answer adds 'please confirm with Admissions'" if miss else "")
    fb = extraction_method.startswith("fallback")
    check("Main content from the template rule (not the fallback)", True,
          (QUAR if critical else FLAG) if fb else PASS,
          ("fallback used on an important page — alert, never rely on the guess alone" if critical
           else "fallback used — admin should add a template rule") if fb else "")
    js = [w for w in warnings if w.startswith("needs_js")]
    check("Page does not need JavaScript", True, FLAG if js else PASS, js[0] if js else "")
    check("OCR text: numbers need human approval", ocr, QUAR if facts else FLAG,
          "text came from OCR" + (f"; {len(facts)} fact row(s) held" if facts else ""))

    first_version = previous is None
    gate = {"first_version_of_new_critical_page": bool(critical and first_version),
            "needs_one_time_human_approval": bool(critical and first_version)}
    check("First version of a new critical page", critical, FLAG if gate["needs_one_time_human_approval"] else PASS,
          "no earlier version in the store: one-time human approval before publishing"
          if gate["needs_one_time_human_approval"] else "earlier version exists")
    if fingerprint_changed is False:
        gate["production_note"] = "fingerprint unchanged since the last run: production would stop at A2"

    page_outcome = worst([r["outcome"] for r in rows] + [r["outcome"] for r in reasons])
    return Validation(page_outcome, reasons, rows, gate, searchable=not pii_blocked, checks=checks)
