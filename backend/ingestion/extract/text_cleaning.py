"""Shared text helpers: element text with <br> kept as a line break, whitespace, NFC."""
from __future__ import annotations

import re
import unicodedata

from bs4 import Comment, NavigableString, Tag

BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "body", "button", "caption", "center", "dd",
    "details", "dialog", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form",
    "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre",
    "section", "summary", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "ul",
}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_WS = re.compile(r"[^\S\n]+")


def clean_text(s: str) -> str:
    """NFC, no NBSP, single spaces inside lines, no empty lines."""
    s = unicodedata.normalize("NFC", s.replace("\xa0", " ").replace("​", ""))
    lines = (_WS.sub(" ", ln).strip() for ln in s.split("\n"))
    return "\n".join(ln for ln in lines if ln)


def element_text(el) -> str:
    """Text of an element; <br> and block boundaries become '\\n', other whitespace collapses."""
    parts: list[str] = []

    def walk(node):
        for child in node.children:
            if isinstance(child, Comment):
                continue
            if isinstance(child, NavigableString):
                parts.append(re.sub(r"\s+", " ", str(child)))
            elif isinstance(child, Tag):
                name = child.name
                if name == "br":
                    parts.append("\n")
                elif name in BLOCK_TAGS:
                    parts.append("\n")
                    walk(child)
                    parts.append("\n")
                else:
                    walk(child)

    if isinstance(el, NavigableString):
        return clean_text(str(el))
    walk(el)
    return clean_text("".join(parts))


CNIC_RE = re.compile(r"\b\d{5}[-\s]\d{7}[-\s]\d\b")
_CNIC_PLAIN_RE = re.compile(r"\b\d{13}\b")
_CNIC_HEADER_RE = re.compile(r"cnic|b[-\s]?form|\bnic\b", re.I)


def hide_cnic_numbers(blocks: list[dict], hidden: str) -> int:
    """Replace national ID (CNIC) numbers in the blocks with `hidden`; returns how many.

    35202-1234567-1 anywhere, and plain 13-digit numbers in a table column headed CNIC / B-Form.
    The blocks are changed in place."""
    count = 0

    def sub(text, pattern=CNIC_RE):
        nonlocal count
        if not isinstance(text, str) or not text:
            return text
        new, n = pattern.subn(hidden, text)
        count += n
        return new

    for b in blocks:
        for field in ("text", "caption"):
            if b.get(field):
                b[field] = sub(b[field])
        if b.get("items"):
            b["items"] = [sub(i) for i in b["items"]]
        if b.get("type") == "table":
            header = b.get("header") or []
            id_columns = {i for i, h in enumerate(header) if isinstance(h, str) and _CNIC_HEADER_RE.search(h)}
            b["rows"] = [[sub(sub(c), _CNIC_PLAIN_RE) if i in id_columns else sub(c) for i, c in enumerate(r)]
                         for r in b.get("rows") or []]
            b["header"] = [sub(h) for h in header]
    return count


def one_line(s: str) -> str:
    return " ".join(s.split())


def word_count(s: str) -> int:
    return len(s.split())
