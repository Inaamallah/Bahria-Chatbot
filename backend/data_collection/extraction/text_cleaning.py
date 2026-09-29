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


def one_line(s: str) -> str:
    return " ".join(s.split())


def word_count(s: str) -> int:
    return len(s.split())
