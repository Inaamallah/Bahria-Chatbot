"""Test the quality of the extracted data for a few BU URLs.

    python -m data_collection test-extract <url> [<url> ...] [--follow N] [--js] [--embed] [--refetch] [--out quality-test-output/]

Runs the SAME pipeline the crawl runs (data_collection.page_pipeline.process_url),
with these differences only: you give the URLs; storage is the local
quality-test-output/ folder (LocalStore); the previous fingerprint comes from the previous test run;
A8/A9 are not built (the report says what would happen); embeddings only with --embed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

from .. import settings
from ..crawling.page_keys import safe_name
from ..extraction.html_pages import block_text
from ..extraction.image_ocr import tesseract_available, INSTALL_HINT
from ..extraction.text_cleaning import one_line
from ..crawling.polite_fetcher import Fetcher, url_refusal
from ..page_pipeline import Context, Options, PageResult, process_url
from ..quality_test_report.page_analysis import analyze, coverage, region_texts
from ..quality_test_report.html_rendering import document, render_index, render_page
from storage.local_disk_store import LocalStore

PARSED_TYPES = {"fee_structure", "academic_calendar", "admission_plan"}
FIXTURES = Path("tests/fixtures")


def tool_status(opts: Options) -> list[str]:
    out = []
    out.append(f"tesseract: {tesseract_available() or f'MISSING — install: {INSTALL_HINT}'}")
    out.append(f"ocrmypdf: {shutil.which('ocrmypdf') or 'MISSING — pip install ocrmypdf (needs Tesseract + Ghostscript: winget install ArtifexSoftware.GhostScript)'}")
    if opts.js:
        out.append("playwright: checked when a page needs it (install Chromium: python -m playwright install chromium)")
    if opts.embed:
        try:
            import FlagEmbedding  # noqa: F401
            out.append("FlagEmbedding: installed")
        except ImportError:
            out.append("FlagEmbedding: MISSING — pip install -r requirements-embeddings.txt")
    return out


# --- output files -------------------------------------------------------------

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


def extracted_md(pr: PageResult) -> str:
    d = pr.doc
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


def write_outputs(pr: PageResult, a: dict, run_dir: Path, run: dict, store: LocalStore) -> Path:
    name = safe_name(pr.key or ("refused_" + pr.url))
    d = run_dir / name
    d.mkdir(parents=True, exist_ok=True)
    if pr.fetch.body is not None and pr.key:
        (d / f"raw{pr.raw_ext}").write_bytes(pr.fetch.body)
    if pr.rendered_html:
        (d / "raw.rendered.html").write_text(pr.rendered_html, encoding="utf-8")
    if pr.doc:
        (d / "extracted.json").write_text(json.dumps(pr.doc, ensure_ascii=False, indent=2), encoding="utf-8")
        (d / "extracted.md").write_text(extracted_md(pr), encoding="utf-8")
        (d / "removed.md").write_text(removed_md(pr), encoding="utf-8")
        if pr.js.get("static"):
            (d / "extracted.static.json").write_text(json.dumps(pr.js["static"], ensure_ascii=False, indent=2), encoding="utf-8")
    if pr.parse is not None:
        (d / "facts.json").write_text(json.dumps(pr.parse, ensure_ascii=False, indent=2), encoding="utf-8")
    if pr.validation:
        (d / "validation.json").write_text(json.dumps(pr.validation.dump(), ensure_ascii=False, indent=2), encoding="utf-8")
    with (d / "chunks.jsonl").open("w", encoding="utf-8") as f:
        for c in pr.chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    body = render_page(pr, a, run)
    body = f"<p class='small'><a href='../report.html'>← run index</a></p>" + body
    (d / "report.html").write_text(document(f"{pr.key or pr.url} quality", body), encoding="utf-8")
    return d


def write_fixture(pr: PageResult, run: dict) -> Optional[str]:
    if not pr.doc or not pr.key:
        return None
    ptype = pr.classification.page_type
    folder = FIXTURES / ptype.replace("_", "-")
    stem = safe_name(pr.key)
    if (folder / f"{stem}.expected.json").exists():
        return f"{folder / stem}: .expected.json exists — fixture left unchanged"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{stem}{pr.raw_ext}").write_bytes(pr.fetch.body)
    meta = {"canonical_key": pr.key, "url": pr.url, "final_url": pr.fetch.final_url,
            "content_type": pr.fetch.content_type, "today": run["today"], "page_type": ptype,
            "terms": [t["term"] for t in pr.classification.terms], "raw_file": f"{stem}{pr.raw_ext}",
            "generated_by_run": run["run_id"],
            "review": "Check these rows by hand. When correct, rename this file to "
                      f"{stem}.expected.json so pytest guards it."}
    if pr.parse is not None:
        cand = {"_meta": meta, "facts": pr.parse["facts"], "page_flags": pr.parse["page_flags"],
                "tables_parsed": pr.parse["tables_parsed"], "footnotes": pr.parse["footnotes"]}
        (folder / f"{stem}.candidate.json").write_text(json.dumps(cand, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(folder / f"{stem}.candidate.json")
    (folder / f"{stem}.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(folder / f"{stem}{pr.raw_ext}") + " (no parser for this type)"


# --- run -------------------------------------------------------------------

async def run(urls: list[str], follow: int, opts: Options, out: Path) -> tuple[Path, list[dict]]:
    store = LocalStore(out)
    now = datetime.now(settings.TZ)
    run_id = now.strftime("%Y%m%d-%H%M%S")
    run_dir = out / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    runinfo = {"run_id": run_id, "today": now.date().isoformat(),
               "options": {"follow": follow, "js": opts.js, "embed": opts.embed, "refetch": opts.refetch},
               "tools": tool_status(opts)}
    fetcher = Fetcher(store)
    ctx = Context(store, fetcher, now.date(), run_id, opts)
    queue = [(u, True) for u in urls]
    done: set[str] = set()
    rows = []
    stopped = None
    try:
        while queue:
            url, top = queue.pop(0)
            if url in done:
                continue
            done.add(url)
            print(f"-> {url}", flush=True)
            pr = await process_url(url, ctx)
            raw_html = pr.fetch.body.decode("utf-8", "replace") if pr.kind == "html" and pr.fetch.body else None
            if pr.rendered_html:
                raw_html = pr.rendered_html
            a = analyze(pr, raw_html)
            d = write_outputs(pr, a, run_dir, runinfo, store)
            fx = write_fixture(pr, runinfo) if not pr.error else None
            probs = a.get("problems", [])
            rows.append({
                "key": pr.key or "(none)", "url": url, "href": f"{d.name}/report.html",
                "page_type": pr.classification.page_type if pr.classification else "—",
                "method": pr.doc["extraction"]["method"] if pr.doc else (pr.error or "—"),
                "blocks": len(pr.doc["blocks"]) if pr.doc else 0,
                "tables": sum(1 for b in pr.doc["blocks"] if b["type"] == "table") if pr.doc else 0,
                "rows": len(pr.parse["facts"]) if pr.parse else 0,
                "outcome": pr.validation.page_outcome if pr.validation else None,
                "problems": len(probs), "worst": probs[0]["problem"] if probs else "—", "fixture": fx,
                "problem_list": probs, "known": a.get("known", []),
            })
            print(f"   {rows[-1]['key']} · {rows[-1]['page_type']} · {rows[-1]['method']} · "
                  f"{rows[-1]['outcome']} · {len(probs)} problem(s)", flush=True)
            if top and follow and pr.follow_links:
                links = [l for l in pr.follow_links if l not in done and not url_refusal(l)][:follow]
                queue.extend((l, False) for l in links)
            if fetcher.fetches >= 5 and fetcher.failure_ratio > settings.RUN_FAILURE_STOP_RATIO:
                stopped = f"run stopped: {fetcher.failures}/{fetcher.fetches} fetches failed (> 20%)"
                print("!! " + stopped)
                break
    finally:
        await fetcher.aclose()
    runinfo["requests_made"] = fetcher.limiter.count
    if stopped:
        runinfo["tools"].append(stopped)
    (run_dir / "report.html").write_text(render_index(runinfo, rows), encoding="utf-8")
    (run_dir / "summary.md").write_text(summary_md(runinfo, rows), encoding="utf-8")
    (run_dir / "run.json").write_text(json.dumps({**runinfo, "rows": rows}, ensure_ascii=False, indent=2, default=str),
                                      encoding="utf-8")
    return run_dir, rows


def summary_md(run: dict, rows: list[dict]) -> str:
    out = [f"# Extraction quality — run {run['run_id']}", "",
           f"Today {run['today']} (Asia/Karachi) · options {run['options']} · requests made {run.get('requests_made')}", ""]
    for t in run.get("tools", []):
        out.append(f"- {t}")
    out += ["", "| key | page type | extraction method | blocks | tables | rows parsed | outcome | problems | worst problem |",
            "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        worst = str(r["worst"]).replace("|", "\\|")[:160]
        out.append(f"| [{r['key']}]({r['href']}) | {r['page_type']} | {r['method']} | {r['blocks']} | {r['tables']} | "
                   f"{r['rows']} | {r['outcome'] or '—'} | {r['problems']} | {worst} |")
    fx = [r["fixture"] for r in rows if r.get("fixture")]
    if fx:
        out += ["", "## Fixtures written", ""] + [f"- {f}" for f in fx]
    return "\n".join(out) + "\n"


def main(argv: Optional[list[str]] = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    p = argparse.ArgumentParser(prog="python -m data_collection test-extract", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("urls", nargs="+")
    p.add_argument("--follow", type=int, default=0, help="also process up to N same-site links from the main content (one level)")
    p.add_argument("--js", action="store_true", help="render pages that need JavaScript with Playwright")
    p.add_argument("--embed", action="store_true", help="compute bge-m3 embeddings for the chunks")
    p.add_argument("--refetch", action="store_true", help="download again instead of reusing the saved raw file")
    p.add_argument("--no-stability", action="store_true", help="skip the second fetch 5 s later")
    p.add_argument("--out", default="quality-test-output", help="output folder (default quality-test-output/)")
    args = p.parse_args(argv)
    if not os.environ.get("BU_BOT_CONTACT"):
        print("BU_BOT_CONTACT is not set. It goes into the User-Agent so BU IT can reach us:\n"
              "  PowerShell:  $env:BU_BOT_CONTACT = 'you@example.com'\n"
              "  bash:        export BU_BOT_CONTACT=you@example.com", file=sys.stderr)
        return 2
    opts = Options(js=args.js, embed=args.embed, refetch=args.refetch, stability=not args.no_stability)
    run_dir, rows = asyncio.run(run(args.urls, args.follow, opts, Path(args.out)))
    print(f"\nsummary: {run_dir / 'summary.md'}\nreport:  {(run_dir / 'report.html').resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
