"""A7 chunk + embed (guide §6.10).

- chunks of 300-500 words, each starting with a breadcrumb (Title > Section > …)
- every fee row also written as one plain sentence
- nav blocks and pii_blocked pages skipped
- bge-m3 embeddings only when asked (--embed)
"""
from __future__ import annotations

import re
from typing import Optional

from . import config
from .extract.html import block_text
from .extract.text import one_line, word_count


def _fmt(n: Optional[int]) -> str:
    return f"{n:,}" if isinstance(n, int) else "not listed"


def fee_sentence(f: dict) -> str:
    name = f["programme_label_raw"]
    if f.get("programme") and f["programme"] != name:
        name += f" [{f['programme']}]"
    camp = f.get("campus_label_raw") or "campus not listed"
    yrs = f.get("duration_years")
    yrs_s = f"{yrs:g} years" if yrs else "duration not listed"
    s = (f"{name}, campuses {camp}, {yrs_s}: PKR {_fmt(f.get('per_credit_hour'))} per credit hour; "
         f"first semester {_fmt(f.get('first_sem_credit_hours'))} credit hours; "
         f"tuition PKR {_fmt(f.get('first_sem_tuition'))}; misc PKR {_fmt(f.get('misc_per_semester'))}; "
         f"total PKR {_fmt(f.get('total_per_semester'))} per semester.")
    if f.get("section"):
        s = f"{f['section']}: " + s
    return s


def charge_sentence(f: dict) -> str:
    return f"{f['fee_head']}: PKR {_fmt(f.get('amount'))}" + (f" ({f['amount_raw']})" if f.get("amount") is None else "") + "."


def _table_lines(b: dict) -> list[str]:
    hdr = [one_line(h) for h in b["header"]]
    lines = []
    if b.get("caption"):
        lines.append(one_line(b["caption"]))
    for r in b["rows"]:
        cells = [one_line(c) for c in r]
        if len(set(c for c in cells if c)) == 1:
            lines.append(next(c for c in cells if c))
            continue
        lines.append("; ".join(f"{h}: {c}" if h else c for h, c in zip(hdr, cells) if c))
    return lines


def _units(doc: dict, parsed_tables: set[str]) -> list[tuple[str, str, str]]:
    """(breadcrumb, text, block_id) units in reading order; headings set the breadcrumb."""
    title = one_line(doc.get("title") or "")
    stack: list[tuple[int, str]] = []
    units = []
    for b in doc["blocks"]:
        if b["type"] == "nav":
            continue
        if b["type"] == "heading":
            if b.get("level") == 1 and one_line(b["text"]) == title:
                continue
            lvl = b.get("level") or 3
            stack = [(l, t) for l, t in stack if l < lvl] + [(lvl, one_line(b["text"]))]
            continue
        crumb = " > ".join([title] + [t for _, t in stack]) if title else " > ".join(t for _, t in stack)
        if b["type"] == "table":
            if b["id"] in parsed_tables:
                continue                                # represented by fact sentences instead
            for line in _table_lines(b):
                units.append((crumb, line, b["id"]))
        else:
            units.append((crumb, block_text(b), b["id"]))
    return units


def _split_long(text: str, max_words: int) -> list[str]:
    words = text.split()
    if len(words) <= max_words:
        return [text]
    sents = re.split(r"(?<=[.!?])\s+", text)
    out, cur = [], []
    for s in sents:
        if cur and word_count(" ".join(cur + [s])) > max_words:
            out.append(" ".join(cur))
            cur = []
        while word_count(s) > max_words:
            w = s.split()
            out.append(" ".join(w[:max_words]))
            s = " ".join(w[max_words:])
        cur.append(s)
    if cur:
        out.append(" ".join(cur))
    return out


def _common_prefix(crumbs: list[str]) -> str:
    parts = [c.split(" > ") for c in crumbs]
    out = []
    for level in zip(*parts):
        if len(set(level)) == 1:
            out.append(level[0])
        else:
            break
    return " > ".join(out)


def make_chunks(doc: dict, meta: dict, parse: Optional[dict], pii_blocked: bool) -> tuple[list[dict], list[str]]:
    """Returns (chunks, notes)."""
    if pii_blocked:
        return [], ["pii_blocked page: no chunks (title and link only)"]
    notes = []
    facts = (parse or {}).get("facts", [])
    parsed_tables = set((parse or {}).get("tables_parsed", []))
    if parse and parse.get("parser") != "fees":
        parsed_tables = set()          # calendar / plan tables stay in the text too
        notes.append("calendar/admission tables kept as text lines (only fee rows become sentences)")
    chunks: list[dict] = []
    cur: list[tuple[str, str, str]] = []

    def flush():
        if not cur:
            return
        crumb = _common_prefix([c for c, _, _ in cur]) or cur[0][0]
        body = "\n".join(t for _, t, _ in cur)
        chunks.append({"kind": "text", "breadcrumb": crumb, "text": f"{crumb}\n\n{body}",
                       "body_words": word_count(body), "blocks": sorted({b for _, _, b in cur})})
        cur.clear()

    for crumb, text, bid in _units(doc, parsed_tables):
        for piece in _split_long(text, config.CHUNK_MAX_WORDS):
            n_cur = sum(word_count(t) for _, t, _ in cur)
            n = word_count(piece)
            top_changed = cur and crumb.split(" > ")[:2] != cur[-1][0].split(" > ")[:2]
            if cur and (n_cur + n > config.CHUNK_MAX_WORDS or (top_changed and n_cur >= config.CHUNK_MIN_WORDS // 2)):
                flush()
            cur.append((crumb, piece, bid))
    flush()

    title = one_line(doc.get("title") or "")
    for f in facts:
        if f.get("_kind") == "fee_row":
            s = fee_sentence(f)
        elif f.get("_kind") == "charge_row":
            s = charge_sentence(f)
        else:
            continue
        chunks.append({"kind": "fact_sentence", "breadcrumb": title, "text": f"{title}\n\n{s}",
                       "body_words": word_count(s), "blocks": [f["table_block"]],
                       "campus_codes": f.get("campus_codes", [])})
    for i, c in enumerate(chunks, 1):
        c["chunk_id"] = f"{meta['source_key']}#c{i}"
        c["meta"] = {**meta, **({"campus_codes": c.pop("campus_codes")} if "campus_codes" in c else {})}
    return chunks, notes


def embed(chunks: list[dict]) -> Optional[str]:
    """Adds `embedding` (1,024 floats) to each chunk. Returns a problem string or None."""
    try:
        from FlagEmbedding import BGEM3FlagModel
    except ImportError:
        return "not tested: FlagEmbedding missing (pip install -r requirements-embed.txt)"
    model = BGEM3FlagModel(config.EMBED_MODEL, use_fp16=False)
    vecs = model.encode([c["text"] for c in chunks], batch_size=8, max_length=1024)["dense_vecs"]
    for c, v in zip(chunks, vecs):
        c["embedding"] = [round(float(x), 6) for x in v]
    return None
