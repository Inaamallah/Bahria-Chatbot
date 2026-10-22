"""fee_structure parser (guide §6.8, §6.12, Appendix B FeeRow)."""
from __future__ import annotations

import re

from pydantic import ValidationError

from ingestion.extract.text_cleaning import one_line
from ingestion.facts.fact_rows import ChargeRow, FeeRow
from ingestion.facts.parsing_steps import (ParseResult, column_footnotes, is_section_row, jsonable, match_columns,
                     parse_float, parse_int, programme_name, campus_codes_written, split_multiline)

# priority order matters: "Tuition fee (Per Cr. Hr.)" must become per_credit_hour
# before the plain "credit hours" pattern sees it
FEE_SPEC = [
    ("sno", r"^(s\.?\s*no|sr\.?\s*(no|#)?|#|no\.?)$"),
    ("programme", r"program"),
    ("campus", r"campus"),
    ("per_credit_hour", r"per\s*cr|per\s*credit"),
    ("first_sem_credit_hours", r"credit\s*h(ou)?rs?|cr\.?\s*h(ou)?rs?"),
    ("first_sem_tuition", r"tuition"),
    ("misc_per_semester", r"misc"),
    ("total_per_semester", r"total"),
    ("duration_years", r"years?|duration"),
]
FEE_REQUIRED = ["programme", "per_credit_hour", "total_per_semester"]
CHARGE_SPEC = [
    ("sno", r"^(s\.?\s*no|sr\.?\s*(no|#)?|#)$"),
    ("fee_head", r"fee\s*head|particular|description|charges?|item|head|detail|fee\s*type|nature"),
    ("amount", r"amount|rs\.?|pkr|rupees|fee$|us\s*\$|usd"),
]


def parse(doc: dict, source_key: str, terms: list[str]) -> ParseResult:
    res = ParseResult("fees")
    blocks = doc["blocks"]
    fee_rows, charge_rows = 0, 0
    for b in blocks:
        if b["type"] != "table":
            continue
        cols = match_columns(b["header"], FEE_SPEC)
        fee_hits = [f for f in cols if f not in ("sno",)]
        if all(f in cols for f in FEE_REQUIRED):
            fee_rows += _fee_table(b, cols, blocks, source_key, terms, res)
            continue
        if len(fee_hits) >= 3 and ("per_credit_hour" in cols or "first_sem_tuition" in cols):
            missing = [f for f in FEE_REQUIRED if f not in cols]
            res.page_flags.append(f"layout_changed:{b['id']}: expected column(s) missing: {', '.join(missing)}")
            res.tables_skipped.append({"block": b["id"], "reason": f"layout changed, missing {missing}"})
            continue
        ccols = match_columns(b["header"], CHARGE_SPEC)
        if "fee_head" in ccols and "amount" in ccols:
            charge_rows += _charge_table(b, ccols, source_key, terms, res)
            continue
        res.tables_skipped.append({"block": b["id"], "reason": "not a fee or charges table (columns: "
                                   + " | ".join(one_line(h) for h in b["header"])[:160] + ")"})
    res.fact_kinds = {"fee_row": fee_rows, "charge_row": charge_rows}
    if fee_rows == 0:
        res.page_flags.append("empty_page: fee parser found 0 fee rows")
    return res


def _fee_table(b: dict, cols: dict, blocks: list, key: str, terms: list[str], res: ParseResult) -> int:
    res.tables_parsed.append(b["id"])
    res.column_map[b["id"]] = {f: b["header"][i] for f, i in cols.items()}
    fn = column_footnotes(b["header"], blocks)
    field_of = {i: f for f, i in cols.items()}
    if fn:
        res.footnotes[b["id"]] = {field_of.get(i, f"col{i}"): v["text"] for i, v in fn.items()}
    num_cols = [cols[f] for f in ("per_credit_hour", "first_sem_credit_hours", "first_sem_tuition",
                                  "misc_per_semester", "total_per_semester") if f in cols]
    section = None
    n = 0
    for ri, row in enumerate(b["rows"]):
        if is_section_row(b, ri):
            section = one_line(row[0])
            continue
        if not any(one_line(c) for c in row):
            continue
        pieces, problem = split_multiline(row, num_cols + [cols["programme"]] + ([cols["campus"]] if "campus" in cols else []))
        for pi, r in enumerate(pieces):
            def cell(f):
                return r[cols[f]] if f in cols and cols[f] < len(r) else ""
            flags, raw = [], {f: cell(f) for f in cols}
            vals = {}
            for f in ("per_credit_hour", "first_sem_credit_hours", "first_sem_tuition",
                      "misc_per_semester", "total_per_semester"):
                v, prob = parse_int(cell(f))
                vals[f] = v
                if prob:
                    flags.append(f"{f}:{prob}")
            if problem:
                flags.append(problem)
            if len(pieces) > 1:
                flags.append(f"split_from_multiline_cell:{pi + 1}/{len(pieces)}")
            label = one_line(cell("programme"))
            try:
                fr = FeeRow(
                    programme=programme_name(label), programme_label_raw=label, section=section,
                    campus_codes=campus_codes_written(cell("campus")), campus_label_raw=one_line(cell("campus")),
                    duration_years=parse_float(cell("duration_years")), **vals, terms=terms,
                    source_key=key, table_block=b["id"], row_index=ri, raw=raw, flags=flags)
            except ValidationError as e:
                res.notes.append(f"row {ri}: model error {e.errors()[0]['msg']}")
                continue
            if fr.programme is None:
                fr.flags.append("info:programme_not_in_alias_table")
            d = jsonable(fr)
            d["_kind"] = "fee_row"
            if b["id"] in res.footnotes:
                d["footnotes"] = res.footnotes[b["id"]]
            res.facts.append(d)
            n += 1
    return n


def _charge_table(b: dict, cols: dict, key: str, terms: list[str], res: ParseResult) -> int:
    res.tables_parsed.append(b["id"])
    res.column_map[b["id"]] = {f: b["header"][i] for f, i in cols.items()}
    n = 0
    for ri, row in enumerate(b["rows"]):
        if is_section_row(b, ri) or not any(one_line(c) for c in row):
            continue
        pieces, problem = split_multiline(row, [cols["fee_head"], cols["amount"]])
        for pi, r in enumerate(pieces):
            amt_raw = r[cols["amount"]] if cols["amount"] < len(r) else ""
            v, prob = parse_int(amt_raw)
            flags = [p for p in (prob, problem) if p]
            extra = {b["header"][i] or f"col{i}": one_line(c) for i, c in enumerate(r)
                     if i not in cols.values() and one_line(c)}
            cr = ChargeRow(fee_head=one_line(r[cols["fee_head"]]), amount=v, amount_raw=one_line(amt_raw),
                           extra=extra, split_from_multiline=len(pieces) > 1, terms=terms, source_key=key,
                           table_block=b["id"], row_index=ri, flags=flags)
            if v is None and not prob:
                cr.flags.append("amount_missing")
            d = jsonable(cr)
            d["_kind"] = "charge_row"
            res.facts.append(d)
            n += 1
    return n
