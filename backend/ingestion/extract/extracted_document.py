"""Output 1 (extracted document, guide §6.6): every HTML page, PDF and image becomes this document."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


# --- Output 1 ---------------------------------------------------------------

class Source(BaseModel):
    url: str
    final_url: Optional[str]
    canonical_key: str
    content_type: str
    fetched_at: Optional[str]
    raw_snapshot: Optional[str]


class Extraction(BaseModel):
    method: str                 # template:bu_standard | fallback:trafilatura | pdf:pymupdf | image:tesseract ...
    text_source: str            # html | pdf_text_layer | ocr
    ocr: bool = False
    content_hash: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)


class ExtractedDoc(BaseModel):
    """Every file becomes this same document. Numbers are still text here.

    Block types: heading, paragraph, list, nav, table, ocr_line.
    Blocks are plain dicts: {"id", "type", "text" | "items" | header/rows, ...}.
    """
    doc_id: str
    source: Source
    extraction: Extraction
    title: Optional[str]
    language: Optional[str]
    blocks: list[dict[str, Any]]
    warnings: list[str] = Field(default_factory=list)
