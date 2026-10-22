"""A3 HTML path (guide §6.5): template rule, safety checks, blocks, nav labels, fallback.

Main method: the template rule `body > div.container-fluid` (the box DIRECTLY
inside body; the footer also has a container-fluid). Safety checks: has an h1,
has enough text, no footer canary. Otherwise trafilatura guesses, with a warning.
"""
from __future__ import annotations

import copy
import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from ingestion import settings
from ingestion.extract.html_tables import table_block
from ingestion.extract.text_cleaning import BLOCK_TAGS, HEADING_TAGS, clean_text, element_text, one_line

# whole class tokens only: "nav-tabs" is a menu, "tab-content" / "tab-pane" are content
NAV_CLASS_RE = re.compile(r"^(nav|navbar.*|nav-(tabs|pills|list|menu)|menu|submenu|sub-menu|breadcrumbs?|sidebar|side-bar|"
                          r"sidenav|side-nav|list-group|quick-?links)$", re.I)
TOGGLE_CLASS_RE = re.compile(r"accordion-(button|toggle|header)|card-header|panel-heading|panel-title|collapsible", re.I)
DATA_CALL_RE = re.compile(r"\$\.(ajax|get|post|getJSON)|\bfetch\s*\(|XMLHttpRequest|\.load\s*\(|axios\.", re.I)
QUOTED_PATH_RE = re.compile(r"""["'](/[A-Za-z0-9_/\-]+(?:\?[^"']*)?|https?://[^"']+)["']""")
FOOTNOTE_RE = re.compile(r"^(\*{1,4}|†{1,3}|‡)\s*")


@dataclass
class HtmlResult:
    method: str
    title: Optional[str]
    blocks: list[dict]
    warnings: list[str]
    safety: dict[str, bool]
    soup: Any                       # cleaned soup (scripts removed), kept in memory for the report
    regions: dict[str, Any]         # header / main / footer elements (or None)
    main_html: Optional[str]        # main box HTML, scripts and event handlers removed
    main_text: str                  # plain text of the main box (for the word diff)
    images: list[dict]
    junk_removed: list[dict]
    needs_js: bool
    js_signals: list[str]
    data_urls: list[str]
    fallback_text: Optional[str] = None
    template_name: Optional[str] = None
    notes: list[str] = field(default_factory=list)


# --- block walker -----------------------------------------------------------

def _is_toggle(el: Tag) -> bool:
    if el.name == "button":
        return True
    if el.name == "a" and (el.get("data-toggle") == "collapse" or el.get("data-bs-toggle") == "collapse"):
        return True
    cls = " ".join(el.get("class", []))
    return bool(cls and TOGGLE_CLASS_RE.search(cls))


def _contains_block(el: Tag) -> bool:
    return any(isinstance(d, Tag) and d.name in BLOCK_TAGS for d in el.descendants)


def _link_ratio(el: Tag) -> float:
    total = len(one_line(el.get_text(" ")))
    if not total:
        return 0.0
    linked = sum(len(one_line(a.get_text(" "))) for a in el.find_all("a"))
    return linked / total


def _nav_context(el: Tag, stop: Tag) -> Optional[str]:
    node = el
    while node is not None and node is not stop:
        if node.name == "nav":
            return "nav_element"
        for c in (node.get("class", []) if isinstance(node, Tag) else []):
            if NAV_CLASS_RE.match(c):
                return f"class:{c}"
        if isinstance(node, Tag) and node.get("role") in ("navigation", "menu", "tablist"):
            return f"role:{node.get('role')}"
        node = node.parent
    return None


def _links_in(el: Tag, base: str) -> list[dict]:
    out = []
    for a in el.find_all("a", href=True) if isinstance(el, Tag) else []:
        href = a["href"].strip()
        if not href or href.startswith(("javascript:", "#", "mailto:", "tel:")):
            continue
        out.append({"text": one_line(a.get_text(" ")), "href": urljoin(base, href)})
    return out


class _Walker:
    def __init__(self, base_url: str, root: Tag):
        self.base = base_url
        self.root = root
        self.blocks: list[dict] = []
        self.buf: list[str] = []
        self.buf_links: list[dict] = []
        self.buf_owner: Optional[Tag] = None
        self.images: list[dict] = []
        self.n = 0

    def _add(self, block: dict, el: Tag) -> None:
        self.n += 1
        block = {"id": f"b{self.n}", **block}
        block["_el"] = el
        self.blocks.append(block)

    def flush(self, owner: Optional[Tag]) -> None:
        text = clean_text("".join(self.buf))
        links = self.buf_links
        el = self.buf_owner or owner
        self.buf, self.buf_links, self.buf_owner = [], [], None
        if not text:
            return
        m = FOOTNOTE_RE.match(text)
        block: dict[str, Any] = {"type": "paragraph", "text": text}
        if m:
            block["footnote_marker"] = m.group(1)
        nav_why = _nav_context(el, self.root) if el is not None else None
        if not nav_why and len(links) >= 3:
            linked = sum(len(l["text"]) for l in links)
            if linked / max(1, len(one_line(text))) >= 0.85 and len(text.split()) / len(links) <= 6:
                nav_why = "link_dense"
        if nav_why:
            block = {"type": "nav", "text": text, "nav_reason": nav_why}
        if links:
            block["links"] = links
        self._add(block, el)

    def visit(self, node: Tag) -> None:
        for child in list(node.children):
            if isinstance(child, Comment):
                continue
            if isinstance(child, NavigableString):
                s = re.sub(r"\s+", " ", str(child))
                if s.strip() and self.buf_owner is None:
                    self.buf_owner = node
                self.buf.append(s)
                continue
            if not isinstance(child, Tag):
                continue
            name = child.name
            if name == "br":
                self.buf.append("\n")
            elif name == "img":
                self._image(child)
            elif name in HEADING_TAGS:
                self.flush(node)
                text = element_text(child)
                if text:
                    b = {"type": "heading", "level": int(name[1]), "text": text}
                    links = _links_in(child, self.base)
                    if links:
                        b["links"] = links
                    self._add(b, child)
                for img in child.find_all("img"):
                    self._image(img)
            elif name == "table":
                self.flush(node)
                self._add(table_block(child, "tmp"), child)
                self.blocks[-1]["id"] = f"b{self.n}"
                links = _links_in(child, self.base)
                if links:
                    self.blocks[-1]["links"] = links
                for img in child.find_all("img"):
                    self._image(img)
            elif name in ("ul", "ol"):
                self.flush(node)
                self._list(child)
            elif _is_toggle(child) and not child.find(["table", "ul", "ol", "p"]):
                self.flush(node)
                text = element_text(child)
                if text:
                    self._add({"type": "heading", "level": 3, "text": one_line(text), "from": "toggle"}, child)
            elif name in BLOCK_TAGS or _contains_block(child):
                self.flush(node)
                self.visit(child)
                self.flush(child)
            else:
                if name == "a" and child.get("href"):
                    self.buf_links.extend(_links_in_single(child, self.base))
                if self.buf_owner is None and child.get_text(strip=True):
                    self.buf_owner = node
                self.visit(child)

    def _list(self, el: Tag) -> None:
        items = [element_text(li) for li in el.find_all("li", recursive=False)]
        items = [i for i in items if i]
        for img in el.find_all("img"):
            self._image(img)
        if not items:
            return
        links = _links_in(el, self.base)
        block: dict[str, Any] = {"type": "list", "ordered": el.name == "ol", "items": items}
        nav_why = _nav_context(el, self.root)
        if not nav_why and len(items) >= 3 and _link_ratio(el) >= 0.8 \
                and sum(len(i.split()) for i in items) / len(items) <= 6:
            nav_why = "link_dense_list"
        if nav_why:
            block = {"type": "nav", "items": items, "text": " · ".join(one_line(i) for i in items),
                     "nav_reason": nav_why}
        if links:
            block["links"] = links
        self._add(block, el)

    def _image(self, img: Tag) -> None:
        src = img.get("src") or img.get("data-src")
        if not src or src.startswith("data:"):
            return

        def num(v):
            try:
                return int(re.sub(r"[^\d]", "", str(v)) or 0) or None
            except ValueError:
                return None
        self.images.append({
            "src": urljoin(self.base, src.strip()), "alt": (img.get("alt") or "").strip(),
            "width": num(img.get("width")), "height": num(img.get("height")),
            "after_block": f"b{self.n}" if self.n else None,
        })


def _links_in_single(a: Tag, base: str) -> list[dict]:
    href = (a.get("href") or "").strip()
    if not href or href.startswith(("javascript:", "#", "mailto:", "tel:")):
        return []
    return [{"text": one_line(a.get_text(" ")), "href": urljoin(base, href)}]


def walk_blocks(root: Tag, base_url: str) -> tuple[list[dict], list[dict]]:
    """Blocks in reading order (with a private `_el` reference) and images."""
    w = _Walker(base_url, root)
    w.visit(root)
    w.flush(root)
    return w.blocks, w.images


def strip_private(blocks: list[dict]) -> list[dict]:
    return [{k: v for k, v in b.items() if not k.startswith("_")} for b in blocks]


# --- template rule + safety checks -----------------------------------------

def _clean_soup(html: str | bytes) -> tuple[BeautifulSoup, list[dict], list[str], list[str]]:
    soup = BeautifulSoup(html, "lxml")
    junk, js_signals, data_urls = [], [], []
    for s in soup.find_all("script"):
        code = s.string or ""
        if DATA_CALL_RE.search(code):
            js_signals.append("script_loads_data")
            for m in QUOTED_PATH_RE.finditer(code):
                p = m.group(1)
                if not re.search(r"\.(js|css|png|jpe?g|gif|svg|woff2?)(\?|$)", p, re.I):
                    data_urls.append(p)
    for tag in soup(settings.JUNK_TAGS):
        if tag.decomposed:          # nested inside junk that was already removed
            continue
        snippet = one_line(tag.get_text(" "))[:120] if tag.name != "iframe" else ""
        junk.append({"tag": tag.name, "src": tag.get("src"), "chars": len(tag.get_text()),
                     "snippet": snippet})
        tag.decompose()
    for c in soup.find_all(string=lambda t: isinstance(t, Comment)):
        c.extract()
    return soup, junk, sorted(set(js_signals)), sorted(set(data_urls))


def _sanitized_html(el: Tag, base: str) -> str:
    el = copy.copy(el)
    for t in el.find_all(True):
        for attr in list(t.attrs):
            if attr.lower().startswith("on"):
                del t.attrs[attr]
        for attr in ("href", "src"):
            if t.get(attr):
                t[attr] = urljoin(base, t[attr])
    return str(el)


def _empty_dynamic_sections(root) -> list[str]:
    """Headings followed by an empty placeholder box, e.g. homepage 'Dates to Remember'."""
    found = []
    body = root
    for h in body.find_all(list(HEADING_TAGS)):
        title = one_line(h.get_text(" "))
        if not title or len(title) > 80:
            continue
        sib = h.find_next_sibling()
        if sib is not None and sib.name in ("div", "ul", "ol", "table", "section") \
                and not sib.get_text(strip=True) and not sib.find("img") \
                and (sib.get("id") or sib.get("class")):
            found.append(title)
    return found


META_CHARSET_RE = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?([A-Za-z0-9_\-]+)""", re.I)


def decode_html(data: str | bytes) -> tuple[str, str]:
    """Bytes -> text once, so BeautifulSoup and trafilatura read the same characters.

    Order: <meta charset>, then strict UTF-8, then Windows-1252. Returns (text, encoding).
    """
    if isinstance(data, str):
        return data, "str"
    m = META_CHARSET_RE.search(data[:4096])
    if m:
        enc = m.group(1).decode("ascii", "ignore").lower()
        try:
            return data.decode(enc), enc
        except (LookupError, UnicodeDecodeError):
            pass
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace"), "cp1252 (guessed)"


def _title_heading(main: Tag) -> Optional[Tag]:
    """The heading that names the page: the first <h1> with text, else the first <h2>/<h3> with text
    (BU pages often end with an empty <h1>, and some have no <h1> at all)."""
    for names in (["h1"], settings.TITLE_HEADINGS_WITHOUT_H1):
        for h in main.find_all(names):
            if one_line(h.get_text(" ")):
                return h
    return None


def extract_html(html: str | bytes, base_url: str) -> HtmlResult:
    html, encoding = decode_html(html)
    soup, junk, js_signals, data_urls = _clean_soup(html)
    warnings: list[str] = []
    safety: dict[str, bool] = {}
    regions: dict[str, Any] = {"header": None, "main": None, "footer": None}

    chosen = None
    for t in settings.TEMPLATES:
        mains = soup.select(t["main"])
        header = soup.select_one(t["header"])
        footer = soup.select_one(t["footer"])
        matched = len(mains) == 1 and header is not None and footer is not None
        if not matched:
            safety[f"template_matched:{t['name']}"] = False
            continue
        main = mains[0]
        text = one_line(main.get_text(" "))
        title_el = _title_heading(main)
        safety = {
            f"template_matched:{t['name']}": True,
            "has_title": title_el is not None,
            "enough_text": len(text) > settings.MIN_MAIN_TEXT_CHARS,
            "no_footer_canary": settings.FOOTER_CANARY not in text,
        }
        regions = {"header": header, "main": main, "footer": footer}
        failed = {k for k, v in safety.items() if not v}
        if not failed:
            chosen = t
        elif failed == {"enough_text"} and len(text) - len(one_line(title_el.get_text(" "))) >= settings.MIN_SHORT_PAGE_BODY_CHARS:
            # a real but very short page ("Will be updated soon"): the main box is still the right
            # box, and the backup reader would pull in the header menu to find more text.
            # A page with nothing but its title still fails (it is probably loaded by JavaScript).
            chosen = t
            warnings.append("very_little_text")
        break

    main_el = regions["main"]
    empty_sections = _empty_dynamic_sections(main_el if main_el is not None else (soup.body or soup))
    main_text = element_text(main_el) if main_el is not None else ""
    title_el = _title_heading(main_el) if main_el is not None else None
    h1_text = element_text(title_el) if title_el is not None else ""
    body_chars = len(one_line(main_text)) - len(one_line(h1_text))
    needs_js = False
    if main_el is not None and body_chars < settings.NEAR_EMPTY_CHARS:
        needs_js = True
        js_signals.append(f"main_box_nearly_empty ({max(body_chars, 0)} chars besides the title)")
    if empty_sections:
        needs_js = True
        js_signals.extend(f"empty_section_after_heading: {s}" for s in empty_sections)

    if chosen is not None:
        blocks, images = walk_blocks(main_el, base_url)
        title = h1_text or None
        method = f"template:{chosen['name']}"
        result = HtmlResult(method, title, blocks, warnings, safety, soup, regions,
                            _sanitized_html(main_el, base_url), main_text, images, junk,
                            needs_js, js_signals, data_urls, template_name=chosen["name"])
    else:
        if not any(k.startswith("template_matched") and v for k, v in safety.items()):
            warnings.append("no_template_match")
        else:
            failed = [k for k, v in safety.items() if not v]
            warnings.append("failed_safety_checks: " + ", ".join(failed))
            if not safety.get("enough_text", True):
                warnings.append("very_little_text")
        warnings.append("fallback_trafilatura_used")
        blocks, title, fb_text, notes = _fallback(html, soup, base_url)
        if h1_text:
            title = h1_text             # the main box's h1 is better than <title> or trafilatura's guess
        if not blocks:
            warnings.append("fallback_found_no_content")
        result = HtmlResult("fallback:trafilatura", title, blocks, warnings, safety, soup, regions,
                            _sanitized_html(main_el, base_url) if main_el is not None else None,
                            main_text, [], junk, needs_js, js_signals, data_urls,
                            fallback_text=fb_text, notes=notes)
        if main_el is not None:
            _, result.images = walk_blocks(main_el, base_url)
    result.notes.append(f"decoded as {encoding}")
    if encoding.startswith("cp1252"):
        warnings.append("encoding_guessed_cp1252")
    if needs_js:
        warnings.append("needs_js: " + "; ".join(s for s in js_signals if s != "script_loads_data"))
    return result


# --- fallback: trafilatura -------------------------------------------------

def _fallback(html, soup: BeautifulSoup, base_url: str) -> tuple[list[dict], Optional[str], str, list[str]]:
    import trafilatura
    from lxml import etree

    notes = []
    src = html
    xml = trafilatura.extract(src, url=base_url, output_format="xml", include_tables=True,
                              include_links=False, include_comments=False, favor_recall=True)
    txt = trafilatura.extract(src, url=base_url, include_tables=True, favor_recall=True) or ""
    blocks: list[dict] = []
    title = None
    if xml:
        root = etree.fromstring(xml.encode("utf-8"))
        title = root.get("title")
        main = root.find("main")
        n = 0

        def add(b):
            nonlocal n
            n += 1
            blocks.append({"id": f"b{n}", **b})
        for el in (main if main is not None else []):
            tag = el.tag
            text = clean_text("".join(el.itertext()))
            if tag == "head":
                lvl = int((el.get("rend") or "h2").lstrip("h") or 2)
                if text:
                    add({"type": "heading", "level": lvl, "text": text})
            elif tag == "list":
                items = [clean_text("".join(i.itertext())) for i in el.findall("item")]
                if any(items):
                    add({"type": "list", "ordered": False, "items": [i for i in items if i]})
            elif tag == "table":
                rows = []
                for r in el.findall("row"):
                    rows.append([clean_text("\n".join(c.itertext())) for c in r.findall("cell")])
                if rows:
                    add({"type": "table", "caption": None, "title_rows": [], "header": rows[0],
                         "rows": rows[1:], "grid_meta": {"fallback": True, "copied": [], "missing": [],
                                                         "multiline": [], "full_width_rows": [],
                                                         "header_rows": 1, "title_rows": 0,
                                                         "cells_written": [len(r) for r in rows[1:]]}})
                    notes.append("fallback tables come from trafilatura: merged cells are NOT expanded")
            elif text:
                add({"type": "paragraph", "text": text})
    if not title:
        t = soup.find("title")
        title = one_line(t.get_text()) if t else None
    return blocks, title, txt, notes


# --- body segmentation for the coverage check ------------------------------

def segment_body(soup: BeautifulSoup, base_url: str) -> list[dict]:
    """Every text block of the whole <body>, with the element it came from."""
    body = soup.body or soup
    blocks, _ = walk_blocks(body, base_url)
    return blocks


def region_of(el: Tag, regions: dict[str, Any]) -> str:
    node = el
    while node is not None:
        for name, reg in regions.items():
            if reg is not None and node is reg:
                return name
        node = node.parent
    return "none"


def block_text(b: dict) -> str:
    if b["type"] == "table":
        parts = [b.get("caption") or ""] + (b.get("title_rows") or [])[1:] + [" | ".join(b["header"])]
        parts += [" | ".join(r) for r in b["rows"]]
        return "\n".join(p for p in parts if p)
    if b["type"] in ("list",):
        return "\n".join(b["items"])
    return b.get("text", "")


def block_hash(b: dict) -> str:
    return hashlib.sha1(one_line(block_text(b)).lower().encode("utf-8")).hexdigest()[:16]
