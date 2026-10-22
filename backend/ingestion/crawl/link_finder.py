"""Find every link on a page or in a PDF, and decide which ones the crawl follows (guide §6.3, §6.4).

Links are collected from the WHOLE page, not just the main content: most BU pages are found
through the header menu and the footer. (Extraction still keeps only the main content.)

Sources: <a href>, <area href>, <iframe src>, <embed src>, <object data>, <option> values that
are URLs, onclick handlers and inline scripts that set `location` or call `window.open`,
<meta http-equiv="refresh">, `javascript:` hrefs that open a URL, and links inside PDFs.

Each link gets a location: header | main | footer | script | pdf.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from ingestion import settings
from ingestion.extract.html_pages import decode_html
from ingestion.extract.text_cleaning import one_line
from ingestion.crawl.page_keys import fetchable_url, normalise_url
from ingestion.crawl.polite_fetcher import url_refusal

# location = '/x', location.href = "/x", window.location.assign('/x'), window.open('/x', ...)
NAVIGATION_RE = re.compile(
    r"""(?:(?:window|top|parent|self|document)\.)?location(?:\.href)?\s*=\s*(['"])(?P<a>[^'"]+)\1"""
    r"""|location\.(?:assign|replace)\(\s*(['"])(?P<b>[^'"]+)\3"""
    r"""|window\.open\(\s*(['"])(?P<c>[^'"]+)\5""", re.I)
URL_LIKE_OPTION_RE = re.compile(r"^(https?://|//|/|www\.)|\.(aspx?|html?|php|pdf|docx?|xlsx?|pptx?)(\?|$)", re.I)
META_REFRESH_URL_RE = re.compile(r"url\s*=\s*['\"]?([^'\";]+)", re.I)
NOT_WEB_SCHEMES = ("mailto:", "tel:", "sms:", "javascript:", "data:", "ftp:", "file:", "whatsapp:", "skype:")
FOOTER_HINT_RE = re.compile(r"footer", re.I)
HEADER_HINT_RE = re.compile(r"header|menu|navbar|topbar|^homepage$", re.I)


@dataclass
class FoundLink:
    url: str                    # absolute URL as linked, #fragment removed (or the raw target if not a web URL)
    normalised: Optional[str]   # normalise_url(url); None for mailto:, tel:, javascript: ...
    anchor: str
    location: str               # header | main | footer | script | pdf
    source_tag: str             # a | area | iframe | embed | object | option | onclick | meta_refresh | script | pdf_link

    @property
    def key(self) -> tuple:
        return (self.normalised or self.url, self.location, self.source_tag)


# --- decide ------------------------------------------------------------------------------

def decide(link: FoundLink) -> str:
    """follow | blocked_scheme | blocked | login_link | other_subdomain | external | video_or_audio | invalid."""
    low = link.url.strip().lower()
    if low.startswith(NOT_WEB_SCHEMES) or link.normalised is None:
        return "blocked_scheme" if low.startswith(NOT_WEB_SCHEMES) else "invalid"
    if settings.LOGIN_LINK_TEXT_RE.match(link.anchor or ""):
        return "login_link"
    why = url_refusal(link.normalised) or url_refusal(link.url)
    if why is None:
        return "follow"
    if why.startswith(("blocked_host", "blocked_path")):
        return "blocked"
    if why.startswith("host_not_allowed"):
        host = (urlsplit(link.normalised).hostname or "").lower()
        return "other_subdomain" if settings.BAHRIA_DOMAIN_RE.search(host) else "external"
    if why.startswith("video_or_audio"):
        return "video_or_audio"
    return "invalid"


# --- HTML ----------------------------------------------------------------------------------

class _Regions:
    """Which box of the page an element is in: header, main or footer."""

    def __init__(self, soup: BeautifulSoup):
        self.boxes: list[tuple[Tag, str]] = []
        for t in settings.TEMPLATES:
            main = soup.select(t["main"])
            if len(main) == 1:          # the standard BU layout: use its three boxes
                for name in ("header", "main", "footer"):
                    el = soup.select_one(t[name])
                    if el is not None:
                        self.boxes.append((el, name))
                break

    def of(self, el: Tag) -> str:
        node = el
        while node is not None and isinstance(node, Tag):
            for box, name in self.boxes:
                if node is box:
                    return name
            node = node.parent
        # other layouts (e.g. the homepage): nearest header/footer-looking ancestor
        node = el
        while node is not None and isinstance(node, Tag) and node.name not in ("body", "html"):
            classes = " ".join(node.get("class", []))
            if node.name == "footer" or FOOTER_HINT_RE.search(classes) or FOOTER_HINT_RE.search(node.get("id") or ""):
                return "footer"
            if node.name in ("header", "nav") or any(HEADER_HINT_RE.search(c) for c in node.get("class", [])):
                return "header"
            node = node.parent
        return "main"


def links_in_html(html: str | bytes, page_url: str) -> list[FoundLink]:
    text, _ = decode_html(html)
    soup = BeautifulSoup(text, "lxml")
    base_el = soup.find("base", href=True)
    base = urljoin(page_url, base_el["href"].strip()) if base_el else page_url
    regions = _Regions(soup)
    found: dict[tuple, FoundLink] = {}

    def add(target: str, el: Tag, source: str, anchor: str = "", location: Optional[str] = None) -> None:
        target = (target or "").strip()
        if not target or target.startswith("#"):
            return
        low = target.lower()
        if low.startswith("javascript:"):
            m = NAVIGATION_RE.search(target)
            if m:                                   # javascript:window.open('/x') opens a real page
                target = (m.group("a") or m.group("b") or m.group("c")).strip()
                low = target.lower()
                source = "onclick"
            else:
                link = FoundLink(target[:300], None, anchor, location or regions.of(el), source)
                found.setdefault(link.key, link)
                return
        if low.startswith(NOT_WEB_SCHEMES):
            link = FoundLink(target[:300], None, anchor, location or regions.of(el), source)
        else:
            absolute = fetchable_url(target, base)
            link = FoundLink(absolute, normalise_url(absolute), anchor, location or regions.of(el), source)
        found.setdefault(link.key, link)

    for a in soup.find_all(["a", "area"], href=True):
        add(a["href"], a, a.name, one_line(a.get_text(" ")) or a.get("alt") or a.get("title") or "")
    for tag, attr in (("iframe", "src"), ("embed", "src"), ("object", "data")):
        for el in soup.find_all(tag):
            if el.get(attr):
                add(el[attr], el, tag, el.get("title") or "")
    for opt in soup.find_all("option"):
        value = (opt.get("value") or "").strip()
        if value and URL_LIKE_OPTION_RE.search(value):
            add(value, opt, "option", one_line(opt.get_text(" ")))
    for el in soup.find_all(attrs={"onclick": True}):
        for m in NAVIGATION_RE.finditer(el["onclick"]):
            add(m.group("a") or m.group("b") or m.group("c"), el, "onclick", one_line(el.get_text(" "))[:200])
    for meta in soup.find_all("meta"):
        if (meta.get("http-equiv") or "").lower() == "refresh":
            m = META_REFRESH_URL_RE.search(meta.get("content") or "")
            if m:
                add(m.group(1), meta, "meta_refresh", "", location="header")
    for script in soup.find_all("script"):
        code = script.string or ""
        for m in NAVIGATION_RE.finditer(code):
            add(m.group("a") or m.group("b") or m.group("c"), script, "script", "", location="script")
    return list(found.values())


# --- PDF -------------------------------------------------------------------------------------

def links_in_pdf(data: bytes, pdf_url: str) -> list[FoundLink]:
    """URI links inside a PDF (PyMuPDF page.get_links()), with the text under each link."""
    import pymupdf

    found: dict[tuple, FoundLink] = {}
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:  # noqa: BLE001
        return []
    for page in doc:
        for link in page.get_links():
            uri = link.get("uri")
            if link.get("kind") != pymupdf.LINK_URI or not uri:
                continue
            try:
                anchor = one_line(page.get_textbox(link["from"]))[:200]
            except Exception:  # noqa: BLE001
                anchor = ""
            if uri.lower().startswith(NOT_WEB_SCHEMES):
                fl = FoundLink(uri[:300], None, anchor, "pdf", "pdf_link")
            else:
                absolute = fetchable_url(uri, pdf_url)
                fl = FoundLink(absolute, normalise_url(absolute), anchor, "pdf", "pdf_link")
            found.setdefault(fl.key, fl)
    return list(found.values())
