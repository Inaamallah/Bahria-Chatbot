"""A3 path for data-URL responses: JSON that a page loads with JavaScript (e.g. the homepage's
"Dates to Remember" box), captured while the page was rendered with Playwright.

JSON becomes the same block document as every other file (§6.6): a list of records with the same
fields becomes a table, other values become "name: value" paragraphs, HTML inside strings is
reduced to its text. HTML-fragment responses go through the normal HTML path instead.
"""
from __future__ import annotations

import json
from typing import Any

from bs4 import BeautifulSoup

from ingestion.extract.text_cleaning import clean_text, one_line

MAX_BLOCKS = 2000


def _text(value: Any) -> str:
    if value is None:
        return ""
    s = str(value)
    if "<" in s and ">" in s:
        s = BeautifulSoup(s, "lxml").get_text("\n")
    return clean_text(s)


def json_to_blocks(data: bytes) -> tuple[list[dict], list[str]]:
    warnings: list[str] = []
    try:
        obj = json.loads(data.decode("utf-8-sig", "replace"))
    except json.JSONDecodeError as e:
        return [], [f"data_response_not_json: {e.msg}"]
    blocks: list[dict] = []

    def walk(o: Any, name: str, level: int) -> None:
        if len(blocks) >= MAX_BLOCKS:
            return
        if isinstance(o, dict):
            if name:
                blocks.append({"type": "heading", "level": min(level, 6), "text": name})
            for k, v in o.items():
                if isinstance(v, (dict, list)):
                    walk(v, str(k), level + 1)
                elif _text(v):
                    blocks.append({"type": "paragraph", "text": f"{k}: {_text(v)}"})
        elif isinstance(o, list):
            records = [x for x in o if isinstance(x, dict)]
            if records and len(records) == len(o):
                header = list(dict.fromkeys(k for r in records for k in r))
                rows = [[one_line(_text(r.get(h))) if not isinstance(r.get(h), (dict, list))
                         else one_line(json.dumps(r.get(h), ensure_ascii=False)) for h in header] for r in records]
                if name:
                    blocks.append({"type": "heading", "level": min(level, 6), "text": name})
                blocks.append({"type": "table", "caption": None, "title_rows": [], "header": header, "rows": rows,
                               "grid_meta": {"data_url": True, "copied": [], "missing": [], "multiline": [],
                                             "full_width_rows": [], "header_rows": 1, "title_rows": 0,
                                             "cells_written": [len(header)] * len(rows)}})
            else:
                items = [_text(x) for x in o if not isinstance(x, (dict, list)) and _text(x)]
                if items:
                    blocks.append({"type": "list", "ordered": False, "items": items})
                for x in o:
                    if isinstance(x, (dict, list)):
                        walk(x, name, level + 1)
        elif _text(o):
            blocks.append({"type": "paragraph", "text": (f"{name}: " if name else "") + _text(o)})

    walk(obj, "", 1)
    if len(blocks) >= MAX_BLOCKS:
        warnings.append(f"data_response_truncated_at_{MAX_BLOCKS}_blocks")
    return [{"id": f"b{i}", **b} for i, b in enumerate(blocks, 1)], warnings
