"""A3 office path: .docx, .xlsx, .pptx and .xls files (e.g. from the Downloads page).

Read with standard libraries (python-docx, openpyxl, python-pptx, xlrd) into the same block
document as every other file (§6.6). Old binary .doc and .ppt have no simple reader: they are
stored and marked `type_not_supported_yet`.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Optional

from ingestion import settings
from ingestion.extract.text_cleaning import clean_text, one_line

MAX_ROWS_PER_SHEET = 2000


@dataclass
class OfficeResult:
    supported: bool
    method: str
    title: Optional[str] = None
    blocks: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def office_type(content_type: str, url: str) -> Optional[str]:
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct in settings.OFFICE_TYPES:
        return settings.OFFICE_TYPES[ct]
    ext = url.split("?", 1)[0].rsplit(".", 1)[-1].lower()
    return ext if ext in settings.OFFICE_EXTENSIONS else None


def _table(rows: list[list[str]]) -> Optional[dict]:
    rows = [r for r in rows if any(c for c in r)]
    if not rows:
        return None
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    return {"type": "table", "caption": None, "title_rows": [], "header": rows[0], "rows": rows[1:],
            "grid_meta": {"office": True, "copied": [], "missing": [], "multiline": [], "full_width_rows": [],
                          "header_rows": 1, "title_rows": 0, "cells_written": [len(r) for r in rows[1:]]}}


def _number_blocks(blocks: list[dict]) -> list[dict]:
    return [{"id": f"b{i}", **b} for i, b in enumerate(blocks, 1)]


def _docx(data: bytes) -> OfficeResult:
    import docx
    d = docx.Document(io.BytesIO(data))
    blocks: list[dict] = []
    body = d.element.body
    tables = iter(d.tables)
    paras = iter(d.paragraphs)
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = next(paras)
            text = clean_text(p.text)
            if not text:
                continue
            style = (p.style.name or "").lower() if p.style is not None else ""
            if style.startswith("heading") or style == "title":
                level = int(style.split()[-1]) if style.split()[-1].isdigit() else 1
                blocks.append({"type": "heading", "level": min(level, 6), "text": one_line(text)})
            elif style.startswith("list"):
                blocks.append({"type": "list", "ordered": "number" in style, "items": [text]})
            else:
                blocks.append({"type": "paragraph", "text": text})
        elif tag == "tbl":
            t = next(tables)
            rows = [[clean_text(c.text) for c in r.cells] for r in t.rows]
            tb = _table(rows)
            if tb:
                blocks.append(tb)
    title = (d.core_properties.title or "").strip() or next((b["text"] for b in blocks if b["type"] == "heading"), None)
    return OfficeResult(True, "office:python-docx", title, _number_blocks(blocks))


def _xlsx(data: bytes) -> OfficeResult:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    blocks, warnings = [], []
    for ws in wb.worksheets:
        rows = []
        for i, r in enumerate(ws.iter_rows(values_only=True)):
            if i >= MAX_ROWS_PER_SHEET:
                warnings.append(f"sheet '{ws.title}': only the first {MAX_ROWS_PER_SHEET} rows read")
                break
            rows.append(["" if v is None else clean_text(str(v)) for v in r])
        tb = _table(rows)
        if tb:
            blocks.append({"type": "heading", "level": 2, "text": ws.title})
            blocks.append(tb)
    title = (wb.properties.title or "").strip() or None
    return OfficeResult(True, "office:openpyxl", title, _number_blocks(blocks), warnings)


def _xls(data: bytes) -> OfficeResult:
    import xlrd
    book = xlrd.open_workbook(file_contents=data)
    blocks, warnings = [], []
    for sh in book.sheets():
        n = min(sh.nrows, MAX_ROWS_PER_SHEET)
        if sh.nrows > n:
            warnings.append(f"sheet '{sh.name}': only the first {MAX_ROWS_PER_SHEET} rows read")
        rows = [[clean_text(str(v)) if v not in (None, "") else "" for v in sh.row_values(i)] for i in range(n)]
        tb = _table(rows)
        if tb:
            blocks.append({"type": "heading", "level": 2, "text": sh.name})
            blocks.append(tb)
    return OfficeResult(True, "office:xlrd", None, _number_blocks(blocks), warnings)


def _pptx(data: bytes) -> OfficeResult:
    from pptx import Presentation
    prs = Presentation(io.BytesIO(data))
    blocks = []
    for n, slide in enumerate(prs.slides, 1):
        title_shape = slide.shapes.title
        title = clean_text(title_shape.text) if title_shape is not None and title_shape.has_text_frame else ""
        blocks.append({"type": "heading", "level": 2, "text": one_line(title) or f"Slide {n}"})
        title_id = title_shape.shape_id if title_shape is not None else None
        for shape in slide.shapes:
            if shape.shape_id == title_id:          # python-pptx returns a new proxy object each time
                continue
            if shape.has_text_frame:
                text = clean_text(shape.text_frame.text)
                if text:
                    blocks.append({"type": "paragraph", "text": text})
            elif getattr(shape, "has_table", False) and shape.has_table:
                tb = _table([[clean_text(c.text) for c in r.cells] for r in shape.table.rows])
                if tb:
                    blocks.append(tb)
    title = (prs.core_properties.title or "").strip() or None
    return OfficeResult(True, "office:python-pptx", title, _number_blocks(blocks))


READERS = {"docx": _docx, "xlsx": _xlsx, "xls": _xls, "pptx": _pptx}


def extract_office(data: bytes, kind: str) -> OfficeResult:
    if kind in settings.OFFICE_NOT_SUPPORTED_YET or kind not in READERS:
        return OfficeResult(False, f"office:{kind}", warnings=[f"type_not_supported_yet:{kind}"])
    try:
        return READERS[kind](data)
    except Exception as e:  # noqa: BLE001  (a damaged or mislabelled file)
        return OfficeResult(False, f"office:{kind}", warnings=[f"office_read_failed:{type(e).__name__}: {e}"[:200]])
