"""A3 PDF path (guide §5.2): text layer? OCR producer? PyMuPDF + pdfplumber backup."""
from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Optional

from ingestion import settings
from ingestion.extract.text_cleaning import clean_text, one_line


@dataclass
class PdfResult:
    method: str
    title: Optional[str]
    blocks: list[dict]
    warnings: list[str]
    ocr: bool
    text_source: str
    metadata: dict
    page_count: int
    pages_with_text: int
    table_comparison: list[dict] = field(default_factory=list)
    not_tested: list[str] = field(default_factory=list)
    main_text: str = ""
    ocr_pdf: Optional[bytes] = None     # the PDF with the text layer ocrmypdf added (kept as a raw file)


def _ocrmypdf(data: bytes) -> tuple[Optional[bytes], Optional[str]]:
    if not shutil.which("ocrmypdf"):
        return None, "not tested: ocrmypdf missing (pip install ocrmypdf; also needs Tesseract + Ghostscript)"
    if not shutil.which("tesseract"):
        return None, "not tested: tesseract missing (winget install UB-Mannheim.TesseractOCR)"
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d, "in.pdf"), Path(d, "out.pdf")
        src.write_bytes(data)
        r = subprocess.run(["ocrmypdf", "--skip-text", "--rotate-pages", "--deskew", "-l", "eng",
                            str(src), str(dst)], capture_output=True, text=True, timeout=1800)
        if r.returncode != 0 or not dst.exists():
            return None, f"ocrmypdf_failed: {r.stderr.strip()[-300:]}"
        return dst.read_bytes(), None


def _pdfplumber_tables(data: bytes) -> dict[int, list[list[list[str]]]]:
    import pdfplumber
    out: dict[int, list] = {}
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for i, page in enumerate(pdf.pages, 1):
            tables = page.extract_tables() or []
            out[i] = [[[clean_text(c or "") for c in row] for row in t] for t in tables]
    return out


def extract_pdf(data: bytes) -> PdfResult:
    import pymupdf

    warnings: list[str] = []
    not_tested: list[str] = []
    doc = pymupdf.open(stream=data, filetype="pdf")
    meta = {k: v for k, v in (doc.metadata or {}).items() if v}
    producer = f"{meta.get('producer', '')} {meta.get('creator', '')}".strip()
    page_count = doc.page_count
    pages_with_text = sum(1 for p in doc if len(p.get_text("text").strip()) > 20)
    ocr = False
    text_source = "pdf_text_layer"
    method = "pdf:pymupdf"

    if pages_with_text < max(1, page_count // 2):
        warnings.append("no_text_layer")
        new, problem = _ocrmypdf(data)
        if new is None:
            not_tested.append(problem)
            warnings.append("scanned_pdf_not_ocrd")
        else:
            data = new
            doc = pymupdf.open(stream=data, filetype="pdf")
            ocr, text_source, method = True, "ocr", "pdf:ocrmypdf+pymupdf"
            warnings.append("text_layer_is_ocr_trust_numbers_less")
    elif settings.OCR_PRODUCER_RE.search(producer):
        ocr, text_source = True, "ocr"
        warnings.append("text_layer_is_ocr_trust_numbers_less")

    # font sizes -> headings
    sizes = []
    for page in doc:
        for b in page.get_text("dict")["blocks"]:
            for line in b.get("lines", []):
                for sp in line["spans"]:
                    if sp["text"].strip():
                        sizes.append(round(sp["size"], 1))
    body_size = median(sizes) if sizes else 10

    blocks: list[dict] = []
    n = 0
    plumber = {}
    try:
        plumber = _pdfplumber_tables(data)
    except Exception as e:  # noqa: BLE001
        warnings.append(f"pdfplumber_failed: {type(e).__name__}")
    comparison = []
    all_text = []
    for pno, page in enumerate(doc, 1):
        try:
            tabs = page.find_tables().tables
        except Exception:  # noqa: BLE001
            tabs = []
        tab_rects = [pymupdf.Rect(t.bbox) for t in tabs]
        items = []   # (y, block)
        for b in page.get_text("dict")["blocks"]:
            if b.get("type") != 0:
                continue
            rect = pymupdf.Rect(b["bbox"])
            if any(rect.intersects(tr) and (rect & tr).get_area() > 0.5 * rect.get_area() for tr in tab_rects):
                continue
            lines, max_size, bold = [], 0, False
            for line in b["lines"]:
                t = "".join(sp["text"] for sp in line["spans"])
                if t.strip():
                    lines.append(t)
                    for sp in line["spans"]:
                        max_size = max(max_size, sp["size"])
                        bold = bold or bool(sp["flags"] & 16)
            text = clean_text("\n".join(lines))
            if not text:
                continue
            words = len(text.split())
            if max_size >= body_size * 1.25 and words <= 20:
                blk = {"type": "heading", "level": 1 if max_size >= body_size * 1.6 else 2,
                       "text": one_line(text)}
            else:
                blk = {"type": "paragraph", "text": text}
            items.append((rect.y0, blk))
        mu_tables = []
        for t in tabs:
            rows = [[clean_text(c or "") for c in r] for r in t.extract()]
            mu_tables.append(rows)
            if rows:
                items.append((t.bbox[1], {"type": "table", "caption": None, "title_rows": [],
                                          "header": rows[0], "rows": rows[1:],
                                          "grid_meta": {"pdf": True, "copied": [], "missing": [],
                                                        "multiline": [], "full_width_rows": [],
                                                        "header_rows": 1, "title_rows": 0,
                                                        "cells_written": [len(r) for r in rows[1:]]}}))
        for _, blk in sorted(items, key=lambda x: x[0]):
            n += 1
            blk = {"id": f"b{n}", **blk, "page": pno}
            blocks.append(blk)
        all_text.append(page.get_text("text"))
        pl = plumber.get(pno, [])
        if mu_tables or pl:
            comparison.append(_compare_tables(pno, mu_tables, pl))
    title = meta.get("title") or next((b["text"] for b in blocks if b["type"] == "heading"), None)
    if ocr:
        for b in blocks:
            b["ocr"] = True
    return PdfResult(method, title, blocks, warnings, ocr, text_source, meta, page_count,
                     pages_with_text, comparison, not_tested, clean_text("\n".join(all_text)),
                     ocr_pdf=data if method == "pdf:ocrmypdf+pymupdf" else None)


def _compare_tables(pno: int, mu: list, pl: list) -> dict:
    """Where PyMuPDF and pdfplumber disagree on the tables of one page."""
    out = {"page": pno, "pymupdf_tables": len(mu), "pdfplumber_tables": len(pl), "differences": []}
    if len(mu) != len(pl):
        out["differences"].append(f"table count differs: PyMuPDF {len(mu)}, pdfplumber {len(pl)}")
    for i, (a, b) in enumerate(zip(mu, pl), 1):
        if len(a) != len(b):
            out["differences"].append(f"table {i}: rows PyMuPDF {len(a)} vs pdfplumber {len(b)}")
        ca = max((len(r) for r in a), default=0)
        cb = max((len(r) for r in b), default=0)
        if ca != cb:
            out["differences"].append(f"table {i}: columns PyMuPDF {ca} vs pdfplumber {cb}")
        diffs = 0
        for ra, rb in zip(a, b):
            for x, y in zip(ra, rb):
                if one_line(x) != one_line(y):
                    diffs += 1
                    if diffs <= 5:
                        out["differences"].append(f"table {i}: cell '{one_line(x)[:40]}' vs '{one_line(y)[:40]}'")
        if diffs > 5:
            out["differences"].append(f"table {i}: … {diffs - 5} more differing cells")
    return out
