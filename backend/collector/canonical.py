"""Final URL -> canonical key (guide §6.4 "One ID per page").

Rules: key from the FINAL url after redirects; lowercase the path; parameter
names are case-insensitive; drop websiteId and tracking parameters.
"""
from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, unquote, urlsplit

DROP_PARAMS = {"websiteid", "fbclid", "gclid", "msclkid", "ref"}


def _params(query: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in parse_qsl(query, keep_blank_values=True):
        k = k.lower()
        if k in DROP_PARAMS or k.startswith("utm_"):
            continue
        out.setdefault(k, v)
    return out


def canonical_key(final_url: str) -> str:
    parts = urlsplit(final_url)
    host = (parts.hostname or "").lower()
    path = unquote(parts.path).lower().rstrip("/") or "/"
    q = _params(parts.query)
    prefix = "int:" if host == "int.bahria.edu.pk" else ""

    key = None
    if path.startswith("/page/") and "pagecontentid" in q:
        # PageTemplate1/4/5 and RedirectToPageTemplate all share one id space
        key = f"page:{q['pagecontentid'].strip()}"
    elif path == "/home/admissionroadmapdetails" and "roadmapid" in q:
        key = f"roadmap:{q['roadmapid'].strip()}"
    elif path == "/home/admissionroadmap" and "programtype" in q:
        key = f"roadmap_list:{q['programtype'].strip().lower()}"
    elif path == "/home/campus" and "campus" in q:
        key = f"campus:{q['campus'].strip().lower()}"
    elif path == "/home/faculty" and not q:
        key = "faculty:index"
    elif path == "/page/downloadspage" and "downloadcontentid" in q:
        key = f"downloads:{q['downloadcontentid'].strip()}"
    elif path in ("/", "/home", "/home/index"):
        key = "home:index"
    else:
        m = re.match(r"^/content/downloads/(.+)\.pdf$", path)
        if m:
            key = f"file:{m.group(1)}"
        elif path.startswith("/content/"):
            key = f"file:{path[len('/content/'):]}"
    if key is None:
        tail = path + ("?" + "&".join(f"{k}={v}" for k, v in sorted(q.items())) if q else "")
        key = f"url:{tail}"
    return prefix + key


def safe_name(key: str) -> str:
    """Canonical key -> folder / file name that is valid on Windows too.

    ':' is not allowed in Windows file names, so `page:5546` becomes `page_5546`.
    Long or odd keys get a short hash suffix so two keys never share a folder.
    """
    s = re.sub(r"[^a-z0-9._-]+", "_", key.lower()).strip("_")
    if len(s) > 80 or s != key.replace(":", "_"):
        s = s[:70].rstrip("_") + "_" + hashlib.sha1(key.encode()).hexdigest()[:8]
    return s
