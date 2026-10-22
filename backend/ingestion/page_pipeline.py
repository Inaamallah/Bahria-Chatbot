"""Part A pipeline, steps A1-A7, for one URL.

`process_url` is what the scheduler lanes call at full scale and what
`ingestion.commands.test_extract` calls in the test. Nothing here knows which one is
calling; storage goes through the `Store` interface.
"""
from __future__ import annotations

import asyncio
import difflib
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Optional
from urllib.parse import urlsplit

from ingestion import settings
from ingestion.crawl.page_keys import canonical_key
from ingestion.chunk.chunker import make_chunks
from ingestion.embed.embedder import embed
from ingestion.classify.classify_page import Classification, classify
from ingestion.extract import content_hash, detect_language, kind_of, plain_text
from ingestion.extract.text_cleaning import hide_cnic_numbers
from ingestion.extract.html_pages import HtmlResult, block_hash, block_text, extract_html, strip_private
from ingestion.extract.image_ocr import ImageResult, ocr_image, tesseract_available, INSTALL_HINT
from ingestion.extract.pdf_files import PdfResult, extract_pdf
from ingestion.extract.data_url_responses import json_to_blocks
from ingestion.extract.office_documents import OfficeResult, extract_office, office_type
from ingestion.crawl.polite_fetcher import FetchResult, Fetcher, render_with_playwright, url_refusal
from ingestion.extract.extracted_document import ExtractedDoc, Extraction, Source
from ingestion.facts import run_parser
from database.storage.store_interface import Store
from ingestion.facts.validation_checks import Validation, validate

EXT = {"html": ".html", "pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif",
       "image/webp": ".webp", "data": ".json",
       **{ct: "." + ext for ct, ext in settings.OFFICE_TYPES.items()}}
DECORATIVE_IMG = ("logo", "icon", "spacer", "bullet", "arrow", "loader", "favicon")


@dataclass
class Options:
    js: bool = False
    embed: bool = False
    refetch: bool = False
    stability: bool = True
    chunk: bool = True                  # the crawl sets False: chunking is set aside (quality test only)
    stop_when_unchanged: bool = False   # the crawl sets True: stop at A2 when the fingerprint is unchanged


@dataclass
class Context:
    store: Store
    fetcher: Fetcher
    today: date
    run_id: str
    options: Options = field(default_factory=Options)
    cpu_pool: Any = None        # a process pool for heavy PDF extraction (the crawl); None = a thread


@dataclass
class PageResult:
    url: str
    fetch: FetchResult
    key: Optional[str] = None
    kind: Optional[str] = None
    doc: Optional[dict] = None
    html: Optional[HtmlResult] = None
    pdf: Optional[PdfResult] = None
    image: Optional[ImageResult] = None
    embedded_images: list[dict] = field(default_factory=list)
    stability: dict = field(default_factory=dict)
    js: dict = field(default_factory=dict)
    classification: Optional[Classification] = None
    parse: Optional[dict] = None
    parser_note: Optional[str] = None
    validation: Optional[Validation] = None
    chunks: list[dict] = field(default_factory=list)
    chunk_notes: list[str] = field(default_factory=list)
    previous: Optional[dict] = None
    fingerprint_changed: Optional[bool] = None
    not_tested: list[str] = field(default_factory=list)
    error: Optional[str] = None
    raw_ext: str = ".bin"
    rendered_html: Optional[str] = None
    follow_links: list[str] = field(default_factory=list)
    repetition: dict = field(default_factory=dict)
    office: Optional[OfficeResult] = None
    data_responses: list[dict] = field(default_factory=list)   # captured while rendering with Playwright
    unchanged: bool = False                                    # stopped at A2: same fingerprint as last time


def ext_for(content_type: str) -> str:
    k = kind_of(content_type)
    return EXT.get(k) or EXT.get(content_type, ".bin")


# --- A1 --------------------------------------------------------------------

async def acquire(url: str, ctx: Context) -> FetchResult:
    """Reuse the saved raw file (as production re-parses from storage) unless --refetch."""
    rec = ctx.store.lookup_fetch(url)
    if rec and rec.get("raw_location") and not ctx.options.refetch:
        fr = FetchResult(**{k: v for k, v in rec.items() if k in FetchResult.__dataclass_fields__ and k != "body"})
        fr.body = ctx.store.get_raw(rec["raw_location"])
        fr.from_cache = True
        return fr
    fr = await ctx.fetcher.fetch(url)
    fr._fetched_monotonic = time.monotonic()  # type: ignore[attr-defined]
    if fr.ok:
        key = canonical_key(fr.final_url)
        fr.raw_location = ctx.store.put_raw(key, fr.body, ext_for(fr.content_type))
        ctx.store.save_fetch(url, fr.record())
    return fr


# --- A3 helpers --------------------------------------------------------------

def html_fingerprint(res: HtmlResult) -> str:
    extra = [{"type": "paragraph", "text": "img:" + i["src"]} for i in res.images]
    return content_hash(strip_private(res.blocks) + extra)


def apply_repetition_check(blocks: list[dict], key: str, store: Store) -> dict:
    """Small blocks seen on most pages are menus: label them nav (guide §6.5 method 2)."""
    small = [b for b in blocks if b["type"] in ("paragraph", "list") and len(block_text(b)) < 400]
    hashes = [block_hash(b) for b in small]
    store.record_blocks(key, [block_hash(b) for b in blocks if b["type"] != "table"])
    counts, pages = store.block_page_counts(hashes)
    relabeled = []
    if pages >= 4:
        for b, h in zip(small, hashes):
            if counts.get(h, 0) >= max(3, pages // 2) and b.get("links"):
                b["nav_reason"] = f"repeated_on_{counts[h]}_of_{pages}_pages"
                if b["type"] == "list":
                    b["text"] = " · ".join(b["items"])
                b["type"] = "nav"
                relabeled.append(b["id"])
    return {"pages_known": pages, "relabeled_nav": relabeled,
            "note": None if pages >= 4 else f"repetition check needs >= 4 pages; {pages} seen so far"}


async def _embedded_images(res: HtmlResult, key: str, ctx: Context, pr: PageResult) -> list[dict]:
    out = []
    if not res.images:
        return out
    if not tesseract_available():
        pr.not_tested.append(f"not tested: tesseract missing ({INSTALL_HINT}) — "
                             f"{len(res.images)} image(s) in the main box not checked")
        return [{**i, "status": "not_tested"} for i in res.images]
    for img in res.images[:settings.MAX_IMAGES_PER_PAGE]:
        info = dict(img)
        if (img.get("width") and img["width"] < settings.MIN_IMAGE_SIDE_PX) or \
                (img.get("height") and img["height"] < settings.MIN_IMAGE_SIDE_PX):
            info["status"] = "too_small"
        elif any(w in img["src"].lower() for w in DECORATIVE_IMG):
            info["status"] = "decorative_skipped"
        elif url_refusal(img["src"]):
            info["status"] = f"refused:{url_refusal(img['src'])}"
        else:
            fr = await acquire(img["src"], ctx)
            if not fr.ok:
                info["status"] = f"fetch_failed:{fr.error or fr.skipped}"
            else:
                r = await asyncio.to_thread(ocr_image, fr.body, img["src"], f"{img.get('after_block') or 'b0'}.o")
                info.update(status=r.status, words=r.quick_words, mean_conf=r.mean_conf, size=r.size,
                            note=r.note, blocks=r.blocks, warnings=r.warnings, raw_location=fr.raw_location)
        out.append(info)
    if len(res.images) > settings.MAX_IMAGES_PER_PAGE:
        pr.not_tested.append(f"{len(res.images) - settings.MAX_IMAGES_PER_PAGE} image(s) over the per-page cap")
    return out


def _merge_ocr_blocks(blocks: list[dict], images: list[dict]) -> list[dict]:
    after: dict[Optional[str], list[dict]] = {}
    for im in images:
        for ob in im.get("blocks") or []:
            after.setdefault(im.get("after_block"), []).append(ob)
    if not after:
        return blocks
    out = list(after.get(None, []))
    for b in blocks:
        out.append(b)
        out.extend(after.get(b["id"], []))
    return out


async def _stability(url: str, first_fp: str, first: HtmlResult, ctx: Context, fr: FetchResult) -> dict:
    t0 = getattr(fr, "_fetched_monotonic", time.monotonic())
    wait = settings.STABILITY_RECHECK_DELAY_S - (time.monotonic() - t0)
    if wait > 0:
        await asyncio.sleep(wait)
    second = await ctx.fetcher.fetch(url)
    if not second.ok:
        return {"tested": True, "stable": None, "note": f"second fetch failed: {second.error or second.skipped}"}
    res2 = extract_html(second.body, second.final_url)
    fp2 = html_fingerprint(res2)
    out = {"tested": True, "stable": fp2 == first_fp, "fp1": first_fp, "fp2": fp2,
           "delay_s": round(time.monotonic() - t0, 1)}
    if fp2 != first_fp:
        a = plain_text(strip_private(first.blocks)).split("\n")
        b = plain_text(strip_private(res2.blocks)).split("\n")
        out["diff"] = [l for l in difflib.unified_diff(a, b, "first fetch", "second fetch", lineterm="", n=0)][:40]
        if a == b:
            out["diff"] = ["text identical; difference is in link targets or image sources"]
    return out


# --- A1-A7 -----------------------------------------------------------------

async def process_url(url: str, ctx: Context) -> PageResult:
    fr = await acquire(url, ctx)
    pr = PageResult(url=url, fetch=fr)
    if not fr.ok:
        pr.error = fr.error or fr.skipped
        return pr

    # A2 key
    key = canonical_key(fr.final_url)
    pr.key = key
    pr.kind = kind_of(fr.content_type)
    pr.raw_ext = ext_for(fr.content_type)
    pr.previous = ctx.store.previous_version(key)
    warnings: list[str] = []
    ocr = False

    # A3 extract
    if pr.kind == "html":
        res = extract_html(fr.body, fr.final_url)
        pr.html = res
        fp = html_fingerprint(res)
        if ctx.options.stability and not fr.from_cache:
            pr.stability = await _stability(url, fp, res, ctx, fr)
        elif fr.from_cache:
            last = (pr.previous or {}).get("stability") or {}
            pr.stability = {"tested": False, "stable": last.get("stable"),
                            "note": "raw file reused from the store; stability not re-tested this run "
                                    "(use --refetch). Showing the last result." if last else
                                    "raw file reused; stability never tested (use --refetch)"}
        if res.needs_js:
            pr.js = {"needs_js": True, "signals": res.js_signals, "data_urls": res.data_urls}
            if ctx.options.js:
                html2, problem = await render_with_playwright(fr.final_url, ctx.fetcher.limiter, ctx.fetcher.ua,
                                                              captured=pr.data_responses,
                                                              on_request=getattr(ctx.fetcher, "on_request", None))
                if problem:
                    pr.not_tested.append(problem)
                    pr.js["problem"] = problem
                else:
                    pr.rendered_html = html2
                    res2 = extract_html(html2, fr.final_url)
                    pr.js["static"] = {"method": res.method, "blocks": strip_private(res.blocks),
                                       "warnings": list(res.warnings), "chars": len(plain_text(res.blocks))}
                    pr.js["rendered"] = {"method": res2.method, "chars": len(plain_text(res2.blocks)),
                                         "warnings": list(res2.warnings)}
                    pr.html = res = res2
                    fp = html_fingerprint(res)
                    warnings.append("rendered_with_playwright")
            else:
                pr.js["note"] = "run with --js to render with Playwright and compare"
        if _stop_unchanged(pr, fp, ctx):
            return pr
        pr.repetition = apply_repetition_check(res.blocks, key, ctx.store)
        pr.embedded_images = await _embedded_images(res, key, ctx, pr)
        for im in pr.embedded_images:
            warnings.extend(im.get("warnings") or [])
        blocks = _merge_ocr_blocks(strip_private(res.blocks), pr.embedded_images)
        warnings = list(res.warnings) + warnings
        title, method, text_source = res.title, res.method, "html"
        if any(im.get("blocks") for im in pr.embedded_images):
            text_source = "html+ocr"
    elif pr.kind == "pdf":
        if ctx.cpu_pool is not None:        # same function, run in another process (uses another CPU core)
            res = await asyncio.get_running_loop().run_in_executor(ctx.cpu_pool, extract_pdf, fr.body)
        else:
            res = await asyncio.to_thread(extract_pdf, fr.body)
        pr.pdf = res
        pr.not_tested.extend(res.not_tested)
        blocks, title, method, text_source, ocr = res.blocks, res.title, res.method, res.text_source, res.ocr
        warnings = list(res.warnings)
        fp = content_hash(blocks)
        pr.stability = {"tested": False, "note": "stability test runs on HTML pages only"}
        if _stop_unchanged(pr, fp, ctx):
            return pr
    elif pr.kind == "office":
        name = urlsplit(fr.final_url).path.rsplit("/", 1)[-1]
        r = await asyncio.to_thread(extract_office, fr.body, office_type(fr.content_type, fr.final_url) or "")
        pr.office = r
        if not r.supported:
            pr.error = r.warnings[0] if r.warnings else "type_not_supported_yet"
            return pr
        blocks, title, method, text_source = r.blocks, r.title or name, r.method, "office"
        warnings = list(r.warnings)
        fp = content_hash(blocks)
        pr.stability = {"tested": False, "note": "stability test runs on HTML pages only"}
        if _stop_unchanged(pr, fp, ctx):
            return pr
    elif pr.kind == "data":
        blocks, warnings = json_to_blocks(fr.body)
        title, method, text_source = urlsplit(fr.final_url).path.rsplit("/", 1)[-1] or fr.final_url, "data:json", "data_url"
        fp = content_hash(blocks)
        pr.stability = {"tested": False, "note": "stability test runs on HTML pages only"}
        if _stop_unchanged(pr, fp, ctx):
            return pr
    elif pr.kind == "image":
        name = urlsplit(fr.final_url).path.rsplit("/", 1)[-1]
        r = await asyncio.to_thread(ocr_image, fr.body, fr.final_url)
        pr.image = r
        if r.status == "not_tested":
            pr.not_tested.append(r.note)
        blocks, title, method, text_source, ocr = r.blocks, name, "image:tesseract", "ocr", True
        warnings = list(r.warnings) + ([r.note] if r.note and r.status != "ocr" else [])
        fp = content_hash(blocks) if blocks else "sha256:" + __import__("hashlib").sha256(fr.body).hexdigest()
        pr.stability = {"tested": False, "note": "stability test runs on HTML pages only"}
        if _stop_unchanged(pr, fp, ctx):
            return pr
    else:
        pr.error = f"unsupported content type {fr.content_type}"
        return pr

    prev = pr.previous
    pr.fingerprint_changed = None if prev is None else (prev.get("content_hash") != fp or _needs_full_version(prev))
    version = 1 if prev is None else (prev["version"] if not pr.fingerprint_changed else prev["version"] + 1)
    if settings.HIDE_CNIC_NUMBERS:
        hidden = hide_cnic_numbers(blocks, settings.CNIC_HIDDEN_TEXT)
        if hidden:
            warnings.append(f"{hidden} CNIC number(s) hidden")
    lang = detect_language(plain_text(blocks))
    doc = ExtractedDoc(
        doc_id=f"{key}@v{version}",
        source=Source(url=url, final_url=fr.final_url, canonical_key=key, content_type=fr.content_type,
                      fetched_at=fr.fetched_at, raw_snapshot=fr.raw_location),
        extraction=Extraction(method=method, text_source=text_source, ocr=ocr, content_hash=fp,
                              warnings=list(warnings)),
        title=title, language=lang, blocks=blocks, warnings=list(warnings))
    pr.doc = doc.model_dump(mode="json")

    # A4 classify
    cl = classify(title, blocks, fr.final_url, ctx.today, fr.content_type)
    pr.classification = cl
    terms = [t["term"] for t in cl.terms]

    # A5 parse
    if cl.pii_blocked:
        pr.parser_note = "pii_blocked: not parsed, never searchable (title and link only)"
    else:
        result, note = run_parser(cl.page_type, pr.doc, key, terms, ctx.today)
        pr.parse = result.dump() if result else None
        pr.parser_note = note

    # A6 validate
    table_headers = {b["id"]: b["header"] for b in blocks if b["type"] == "table"
                     and pr.parse and b["id"] in pr.parse.get("tables_parsed", [])}
    others = ctx.store.all_latest_versions()
    pr.validation = validate(
        key=key, page_type=cl.page_type, extraction_method=method, warnings=warnings, ocr=ocr,
        pii_blocked=cl.pii_blocked, pii_reasons=cl.pii_reasons, terms=terms, parse=pr.parse,
        previous=prev, others=others, table_headers=table_headers,
        fingerprint_changed=pr.fingerprint_changed)

    # A7 chunk (+ embed)
    meta = {"page_type": cl.page_type, "terms": terms, "term_status": cl.term_status, "ocr": ocr,
            "source_key": key, "last_checked": fr.fetched_at, "language": lang}
    if ctx.options.chunk:
        pr.chunks, pr.chunk_notes = make_chunks(pr.doc, meta, pr.parse, cl.pii_blocked)
    else:
        pr.chunk_notes = ["chunking set aside: not part of the crawl"]
    if ctx.options.embed and pr.chunks:
        problem = await asyncio.to_thread(embed, pr.chunks)
        if problem:
            pr.not_tested.append(problem)
    elif pr.chunks:
        pr.chunk_notes.append("embeddings off (use --embed)")

    # links for --follow: main content first, menus inside the main box last
    seen = set()
    for b in sorted(blocks, key=lambda x: x["type"] == "nav"):
        for l in b.get("links", []):
            h = l["href"].split("#")[0]
            if h and h not in seen and not url_refusal(h):
                seen.add(h)
                pr.follow_links.append(h)

    # save the version (production: page_version row, not live until A8)
    fee_index = {f"{f['programme_label_raw']}|{f.get('campus_label_raw')}":
                 {"per_credit_hour": f.get("per_credit_hour"), "total_per_semester": f.get("total_per_semester")}
                 for f in (pr.parse or {}).get("facts", []) if f.get("_kind") == "fee_row"}
    ctx.store.save_version(key, {
        "canonical_key": key, "content_hash": fp, "run_id": ctx.run_id, "page_type": cl.page_type,
        "terms": terms, "fetched_at": fr.fetched_at, "raw_location": fr.raw_location,
        "table_headers": table_headers, "fee_index": fee_index,
        "stability": {k: v for k, v in pr.stability.items() if k in ("tested", "stable", "fp1", "fp2")}
        if pr.stability.get("tested") else (prev or {}).get("stability"),
        "aliases": sorted({url, fr.final_url} | set((prev or {}).get("aliases", []))),
    })
    return pr


def _needs_full_version(previous: Optional[dict]) -> bool:
    """The saved version kept only the title and link (personal-data blocking, now off): the page is
    read and saved again as a new version even when its content has not changed."""
    return bool(previous and previous.get("title_and_link_only")) and not settings.BLOCK_PERSONAL_DATA_PAGES


def _stop_unchanged(pr: PageResult, fp: str, ctx: Context) -> bool:
    """A2: same fingerprint as the latest version -> nothing to do (only when the caller asks)."""
    if (ctx.options.stop_when_unchanged and pr.previous and pr.previous.get("content_hash") == fp
            and not _needs_full_version(pr.previous)):
        pr.fingerprint_changed = False
        pr.unchanged = True
        return True
    return False


def extract_classify_parse(body: bytes, content_type: str, final_url: str, today: date,
                           requested_url: Optional[str] = None) -> dict[str, Any]:
    """A3-A5 from a saved raw file, no network (golden parser tests, re-parsing from storage).

    Uses the same extract / classify / parse functions as `process_url`; images
    inside pages are not fetched and no stability test runs.
    """
    key = canonical_key(final_url)
    kind = kind_of(content_type)
    ocr = False
    if kind == "html":
        res = extract_html(body, final_url)
        blocks, title, method, text_source, warnings = strip_private(res.blocks), res.title, res.method, "html", res.warnings
    elif kind == "pdf":
        res = extract_pdf(body)
        blocks, title, method, text_source, ocr, warnings = res.blocks, res.title, res.method, res.text_source, res.ocr, res.warnings
    elif kind == "office":
        r = extract_office(body, office_type(content_type, final_url) or "")
        blocks, title, method, text_source, warnings = r.blocks, r.title, r.method, "office", r.warnings
    elif kind == "data":
        blocks, warnings = json_to_blocks(body)
        title, method, text_source = final_url.rsplit("/", 1)[-1], "data:json", "data_url"
    else:
        r = ocr_image(body, final_url)
        blocks, title, method, text_source, ocr, warnings = r.blocks, final_url.rsplit("/", 1)[-1], "image:tesseract", "ocr", True, r.warnings
    if settings.HIDE_CNIC_NUMBERS and hide_cnic_numbers(blocks, settings.CNIC_HIDDEN_TEXT):
        warnings = list(warnings) + ["CNIC number(s) hidden"]
    doc = ExtractedDoc(
        doc_id=f"{key}@fixture",
        source=Source(url=requested_url or final_url, final_url=final_url, canonical_key=key,
                      content_type=content_type, fetched_at=None, raw_snapshot=None),
        extraction=Extraction(method=method, text_source=text_source, ocr=ocr,
                              content_hash=content_hash(blocks), warnings=list(warnings)),
        title=title, language=detect_language(plain_text(blocks)), blocks=blocks, warnings=list(warnings),
    ).model_dump(mode="json")
    cl = classify(title, blocks, final_url, today, content_type)
    terms = [t["term"] for t in cl.terms]
    parse, note = (None, "pii_blocked") if cl.pii_blocked else run_parser(cl.page_type, doc, key, terms, today)
    return {"doc": doc, "classification": cl, "parse": parse.dump() if parse else None, "parser_note": note}
