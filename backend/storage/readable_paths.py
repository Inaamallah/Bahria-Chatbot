"""Readable raw-file paths (MinIO bucket and the readable export use the same folders).

    <website>/<section>/<title-slug>__<page-key>/<date>_<time>__version-<n>.<ext>

    www.bahria.edu.pk/pages/fee-structure-fall-2026-spring-2027__page-4666/2026-09-29_23-10__version-1.html
    www.bahria.edu.pk/downloads/admission-policy__file-1234/2026-09-29_23-40__version-1.pdf

- website: from the key (`int:` keys are int.bahria.edu.pk)
- section: from the key type and file kind, decided the first time the page is seen, never changed
- title slug: from the title (or the link text, for files) the first time the page is seen, at
  most about 60 characters; folders are never renamed, the database holds the current title
- page key: colons become hyphens (page:4666 -> page-4666), so the paths work on Windows too
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Optional
from urllib.parse import unquote, urlsplit

from data_collection import settings
from data_collection.crawling.page_keys import safe_name

SECTIONS = ("pages", "programmes", "campuses", "faculty", "downloads", "images", "data-urls")
MAX_SLUG = 60


def website_of(key: str) -> str:
    return "int.bahria.edu.pk" if key.startswith("int:") else "www.bahria.edu.pk"


def section_of(key: str, kind: Optional[str], is_data_url: bool = False) -> str:
    """kind: html | pdf | image | office | data | other (from extraction.kind_of)."""
    if is_data_url:
        return "data-urls"
    key_type = key.removeprefix("int:").split(":", 1)[0]
    if kind == "image":
        return "images"
    if kind in ("pdf", "office", "other") or key_type == "file":
        return "downloads"
    if key_type in ("roadmap", "roadmap_list"):
        return "programmes"
    if key_type == "campus":
        return "campuses"
    if key_type == "faculty":
        return "faculty"
    return "pages"


def title_slug(title: Optional[str], fallback_url: Optional[str] = None) -> str:
    """'Fee Structure Fall - 2026 & Spring - 2027' -> 'fee-structure-fall-2026-spring-2027'."""
    text = title or ""
    if not re.search(r"[A-Za-z0-9]", unicodedata.normalize("NFKD", text)) and fallback_url:
        text = unquote(urlsplit(fallback_url).path.rsplit("/", 1)[-1].rsplit(".", 1)[0])
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    if len(slug) > MAX_SLUG:
        cut = slug[:MAX_SLUG + 1]
        slug = cut[:cut.rfind("-")] if "-" in cut[20:] else slug[:MAX_SLUG]
    return slug.strip("-") or "untitled"


def page_folder(website: str, section: str, slug: str, key: str) -> str:
    assert section in SECTIONS, section
    return f"{website}/{section}/{slug}__{safe_name(key)}"


def raw_file_name(fetched_at: datetime | str, version: int, ext: str, variant: Optional[str] = None) -> str:
    """'2026-09-29_23-10__version-1.html'; variant 'rendered' -> '...__version-1.rendered.html'."""
    if isinstance(fetched_at, str):
        fetched_at = datetime.fromisoformat(fetched_at)
    if fetched_at.tzinfo is not None:
        fetched_at = fetched_at.astimezone(settings.TZ)
    ext = ext if ext.startswith(".") else "." + ext
    return f"{fetched_at:%Y-%m-%d_%H-%M}__version-{version}" + (f".{variant}" if variant else "") + ext


def raw_file_path(website: str, section: str, slug: str, key: str, fetched_at: datetime | str,
                  version: int, ext: str, variant: Optional[str] = None) -> str:
    return page_folder(website, section, slug, key) + "/" + raw_file_name(fetched_at, version, ext, variant)
