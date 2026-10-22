"""Grid builder (guide §6.8 steps 1-2, Appendix B).

Expands rowspan/colspan so every row has one value per column, and keeps
`<br>` as a line break inside the cell text ("15,000\\n10,000"), so later
steps can split two-value cells instead of gluing them into one number.
Never uses pandas.read_html.
"""
from __future__ import annotations

from dataclasses import dataclass

from bs4 import Tag

from ingestion.extract.text_cleaning import element_text

MAX_SPAN = 200


@dataclass
class GridCell:
    text: str
    origin: tuple[int, int]      # (row, col) of the <td>/<th> this value came from
    copied: bool                 # filled from a rowspan/colspan, not written in this row
    is_header: bool
    missing: bool = False        # no cell at all in the HTML at this position


def own_rows(table: Tag) -> list[Tag]:
    return [tr for tr in table.find_all("tr") if tr.find_parent("table") is table]


def _span(cell: Tag, attr: str) -> int:
    try:
        v = int(str(cell.get(attr, "1")).strip() or 1)
    except ValueError:
        return 1
    return max(1, min(v, MAX_SPAN))


def build_grid(table: Tag) -> tuple[list[list[GridCell]], list[int], list[bool]]:
    """Returns (grid, cells_written_per_row, row_in_thead)."""
    rows = own_rows(table)
    occupied: dict[tuple[int, int], GridCell] = {}
    written: list[int] = []
    in_thead: list[bool] = []
    ncols = 0
    for r, tr in enumerate(rows):
        cells = tr.find_all(["td", "th"], recursive=False)
        written.append(len(cells))
        in_thead.append(tr.find_parent("thead") is not None and tr.find_parent("table") is table)
        c = 0
        for cell in cells:
            while (r, c) in occupied:
                c += 1
            rs, cs = _span(cell, "rowspan"), _span(cell, "colspan")
            text = element_text(cell)
            is_th = cell.name == "th"
            for dr in range(rs):
                if r + dr >= len(rows):
                    break
                for dc in range(cs):
                    occupied[(r + dr, c + dc)] = GridCell(
                        text, (r, c), (dr, dc) != (0, 0), is_th)
            c += cs
        ncols = max(ncols, c, max((cc + 1 for (rr, cc) in occupied if rr == r), default=0))
    grid = []
    for r in range(len(rows)):
        row = []
        for c in range(ncols):
            cell = occupied.get((r, c))
            row.append(cell if cell else GridCell("", (r, c), False, False, missing=True))
        grid.append(row)
    return grid, written, in_thead


def _is_full_width(row: list[GridCell]) -> bool:
    present = [c for c in row if not c.missing]
    return len(row) > 1 and len({c.origin for c in present}) == 1 and bool(present[0].text)


def _looks_like_header(row: list[GridCell]) -> bool:
    if all(c.is_header for c in row if not c.missing):
        return True
    texts = [c.text for c in row if c.text]
    if not texts:
        return False
    numeric = sum(1 for t in texts if any(ch.isdigit() for ch in t) and sum(ch.isalpha() for ch in t) < 3)
    return numeric == 0


def table_block(table: Tag, block_id: str) -> dict:
    grid, written, in_thead = build_grid(table)
    cap_el = table.find("caption")
    caption = element_text(cap_el) if cap_el else None

    r = 0
    title_rows: list[str] = []
    while r < len(grid) and _is_full_width(grid[r]) and len(grid) - r > 1:
        title_rows.append(grid[r][0].text)
        r += 1
    header_start = r
    while r < len(grid) and (in_thead[r] or all(c.is_header for c in grid[r] if not c.missing)) \
            and not _is_full_width(grid[r]):
        r += 1
    if r == header_start and r < len(grid) and _looks_like_header(grid[r]):
        r += 1                      # no <th>: first row is the header
    header_rows = grid[header_start:r]
    body = grid[r:]

    header: list[str] = []
    ncols = len(grid[0]) if grid else 0
    for c in range(ncols):
        seen: list[str] = []
        for hr in header_rows:
            t = hr[c].text
            if t and t not in seen:
                seen.append(t)
        header.append(" / ".join(seen))

    meta = {
        "header_rows": len(header_rows),
        "title_rows": len(title_rows),
        "copied": [], "missing": [], "multiline": [], "full_width_rows": [],
        "cells_written": written[r:],
        "origin_rows": [],
    }
    rows_out = []
    for i, row in enumerate(body):
        rows_out.append([c.text for c in row])
        meta["origin_rows"].append(r + i)
        if _is_full_width(row):
            meta["full_width_rows"].append(i)
        for j, c in enumerate(row):
            if c.copied:
                meta["copied"].append([i, j])
            if c.missing:
                meta["missing"].append([i, j])
            if "\n" in c.text and not c.copied:
                meta["multiline"].append([i, j])
    if caption is None and title_rows:
        caption = title_rows[0]
    return {
        "id": block_id, "type": "table", "caption": caption, "title_rows": title_rows,
        "header": header, "rows": rows_out, "grid_meta": meta,
    }
