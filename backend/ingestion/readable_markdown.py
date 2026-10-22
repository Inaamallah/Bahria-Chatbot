"""Readable Markdown files: extracted.md and removed.md (quality test and the readable export)."""
from __future__ import annotations

from ingestion.extract.text_cleaning import one_line
from ingestion.page_pipeline import PageResult
from ingestion.quality_test_report.page_analysis import coverage, region_texts


def md_table(b: dict) -> str:
    esc = lambda s: one_line(s.replace("\n", " <br> ")).replace("|", "\\|")  # noqa: E731
    lines = []
    if b.get("caption"):
        lines.append(f"*{esc(b['caption'])}*\n")
    hdr = [esc(h) or " " for h in b["header"]] or [" "]
    lines.append("| " + " | ".join(hdr) + " |")
    lines.append("|" + "---|" * len(hdr))
    for r in b["rows"]:
        lines.append("| " + " | ".join(esc(c) for c in r) + " |")
    return "\n".join(lines)


def extracted_md(d: dict) -> str:
    """The extracted document (Output 1) as Markdown."""
    out = [f"# {d.get('title') or '(no title)'}", "",
           f"- doc_id: `{d['doc_id']}`", f"- url: {d['source']['url']}", f"- final url: {d['source']['final_url']}",
           f"- method: {d['extraction']['method']} · ocr: {d['extraction']['ocr']} · language: {d['language']}",
           f"- warnings: {', '.join(d['warnings']) or 'none'}", "", "---", ""]
    for b in d["blocks"]:
        t = b["type"]
        if t == "heading":
            out.append("#" * min(6, (b.get("level") or 3) + 1) + " " + b["text"] + (" *(button)*" if b.get("from") == "toggle" else ""))
        elif t == "paragraph":
            out.append(b["text"].replace("\n", "  \n"))
        elif t == "list":
            out.extend(("1. " if b.get("ordered") else "- ") + i.replace("\n", " / ") for i in b["items"])
        elif t == "nav":
            out.append(f"> [nav · {b.get('nav_reason')}] {b['text']}")
        elif t == "table":
            out.append(md_table(b))
        elif t == "ocr_line":
            out.append(f"`[ocr {b.get('confidence')}]` {b['text']}")
        out.append("")
    return "\n".join(out)


def removed_md(pr: PageResult) -> str:
    """What extraction cut from an HTML page: junk, header, footer, nav blocks, text kept nowhere."""
    out = [f"# Removed from {pr.key}", ""]
    if pr.html is None:
        out.append("Not an HTML page: nothing is cut; the whole file is the content.")
        return "\n".join(out)
    out += ["## Junk removed first (script, style, iframe, noscript)", ""]
    for j in pr.html.junk_removed:
        out.append(f"- `{j['tag']}` {j.get('src') or ''} ({j['chars']} chars) {j.get('snippet') or ''}".rstrip())
    rt = region_texts(pr)
    out += ["", "## Header (div.contentpage)", "", rt.get("header") or "(no header box found)",
            "", "## Footer (div.content_container)", "", rt.get("footer") or "(no footer box found)", "",
            "## Nav blocks inside the main box", ""]
    for b in pr.doc["blocks"]:
        if b["type"] == "nav":
            out.append(f"- [{b['id']} · {b.get('nav_reason')}] {b['text']}")
    cov = coverage(pr)
    out += ["", "## Not kept anywhere (outside header, main and footer)", ""]
    for r in (cov or {}).get("not_kept", []):
        out.append(f"- [{r['type']}] " + r["text"].replace("\n", " / "))
    if cov and not cov["not_kept"]:
        out.append("(nothing)")
    return "\n".join(out) + "\n"
