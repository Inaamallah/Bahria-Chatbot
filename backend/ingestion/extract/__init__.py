"""A3 extract: pick the path by file type (§5.2); every path ends in the same document (§6.6)."""
from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from typing import Optional

from ingestion import settings
from ingestion.extract.html_pages import block_text

ARABIC_SCRIPT = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
LATIN = re.compile(r"[A-Za-z]")


def kind_of(content_type: str) -> str:
    """html | pdf | image | office | data | other."""
    ct = (content_type or "").lower()
    if "pdf" in ct:
        return "pdf"
    if ct.startswith("image/"):
        return "image"
    if ct.split(";")[0].strip() in settings.OFFICE_TYPES:     # before "xml": docx/xlsx/pptx types contain it
        return "office"
    if "json" in ct:
        return "data"
    if "html" in ct or "xml" in ct or ct.startswith("text/"):
        return "html"
    return "other"


def content_hash(blocks: list[dict]) -> str:
    """Fingerprint of the MAIN CONTENT only (block text + link targets, not labels)."""
    basis = []
    for b in blocks:
        links = sorted({l["href"] for l in b.get("links", [])})
        basis.append([block_text(b), links])
    return "sha256:" + hashlib.sha256(json.dumps(basis, ensure_ascii=False).encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def _detector():
    from lingua import Language, LanguageDetectorBuilder
    return LanguageDetectorBuilder.from_languages(
        Language.ENGLISH, Language.URDU, Language.ARABIC, Language.PERSIAN).build()


def detect_language(text: str) -> Optional[str]:
    """en | ur | en+ur. (lingua has no Roman Urdu model; Roman Urdu shows as 'en'.)"""
    text = text[:20000]
    ar, la = len(ARABIC_SCRIPT.findall(text)), len(LATIN.findall(text))
    if ar + la == 0:
        return None
    r = ar / (ar + la)
    if r > 0.6:
        return "ur"
    if r > 0.1:
        return "en+ur"
    try:
        lang = _detector().detect_language_of(text)
        return {"ENGLISH": "en", "URDU": "ur"}.get(lang.name if lang else "", "en")
    except Exception:  # noqa: BLE001
        return "en"


def plain_text(blocks: list[dict], skip_nav: bool = False) -> str:
    return "\n".join(block_text(b) for b in blocks if not (skip_nav and b["type"] == "nav"))
