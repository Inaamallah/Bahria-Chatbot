"""Final URL -> canonical key (guide §6.4 "One ID per page"), and URL normalisation for the queue.

Rules: key from the FINAL url after redirects; lowercase the path; parameter
names are case-insensitive; drop websiteId and tracking parameters.
"""
from __future__ import annotations

import hashlib
import re
from typing import Optional
from urllib.parse import parse_qsl, quote, unquote, urlencode, urljoin, urlsplit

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

    ':' is not allowed in Windows file names, so `page:5546` becomes `page-5546`.
    Long or odd keys get a short hash suffix so two keys never share a folder.
    """
    s = re.sub(r"[^a-z0-9.-]+", "-", key.lower()).strip("-")
    if len(s) > 80 or s != key.replace(":", "-"):
        s = s[:70].rstrip("-") + "-" + hashlib.sha1(key.encode()).hexdigest()[:8]
    return s


# --- URL normalisation: never queue the same page twice in one run (guide §6.4) ----------------

_PATH_SAFE = "/:@-._~!$&'()*+,;="


def normalise_url(url: str, base: Optional[str] = None) -> Optional[str]:
    """URL -> the one form used to recognise "the same URL" in the crawl queue.

    - resolved against `base`; whitespace and the #fragment removed
    - scheme and host lowercased; http becomes https on the two BU hosts
    - path lowercased (the BU server ignores case), repeated slashes and a trailing slash removed
    - parameter names lowercased; websiteId, utm_*, fbclid and the other tracking parameters
      dropped; parameters sorted, values kept as written
    Returns None when it is not an http(s) URL. The crawl still downloads the URL as it was
    linked; this form is only the "already queued?" check and the link table's `to_url`.
    """
    url = (url or "").strip()
    if base:
        url = urljoin(base, url)
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower().rstrip(".")
    if scheme not in ("http", "https") or not host:
        return None
    if host in _allowed_hosts():
        scheme = "https"
    default_port = {"http": 80, "https": 443}[scheme]
    netloc = host if port in (None, default_port) else f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", unquote(parts.path).lower())
    path = quote(path, safe=_PATH_SAFE).rstrip("/") or "/"
    params = sorted(_params_all(parts.query))
    query = urlencode(params, quote_via=quote, safe=_PATH_SAFE.replace("&", "").replace("=", ""))
    return f"{scheme}://{netloc}{path}" + (f"?{query}" if query else "")


def _params_all(query: str) -> list[tuple[str, str]]:
    """Like `_params`, but keeps repeated parameters."""
    out = []
    for k, v in parse_qsl(query, keep_blank_values=True):
        k = k.lower()
        if k in DROP_PARAMS or k.startswith("utm_"):
            continue
        out.append((k, v))
    return out


def fetchable_url(url: str, base: Optional[str] = None) -> str:
    """The URL as linked, made absolute, with the #fragment removed (what the crawl downloads)."""
    url = urljoin(base, url.strip()) if base else url.strip()
    return url.split("#", 1)[0]


def _allowed_hosts() -> set[str]:
    from ingestion import settings
    return settings.ALLOWED_HOSTS
