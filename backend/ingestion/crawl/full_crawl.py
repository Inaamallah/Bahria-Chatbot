"""The crawl: find every page and file on the BU website starting from ONE URL (guide §6.3, §6.4).

Every URL goes through the same `process_url` pipeline as the quality test (A1-A6; chunking set
aside), then its page, version, facts and links are written to PostgreSQL in one transaction and
its raw file to MinIO under a readable path. The queue lives in Redis.

Rules (fixed by the project owner):
- start at https://www.bahria.edu.pk/home/index only; follow real links, never guess page IDs
- robots.txt and sitemap.xml checked at the start of every run (neither exists today)
- links from the whole page (header, main, footer), from PDFs, and from rendered JavaScript pages
- only www.bahria.edu.pk and int.bahria.edu.pk; other *.bahria.edu.pk subdomains and external
  sites are recorded, not fetched
- depth <= 12, <= 20,000 pages per run, <= 2,000 URLs per URL pattern (traps)
- 1 request per second in total, at most 2 at once; halve the speed when BU slows down; stop the
  run when more than 20% of requests fail
- safe to stop at any time; `--resume` continues without downloading finished pages again
"""
from __future__ import annotations

import asyncio
import re
import statistics
import traceback
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Callable, Optional
from urllib.parse import urlsplit

from database.storage.production_store import ProductionStore
from database.storage.readable_paths import raw_file_path, section_of, title_slug, website_of

from ingestion import settings
from ingestion.facts.contacts import footer_lines, parse_footer_locations
from ingestion.facts.parsing_steps import aliases
from ingestion.page_pipeline import Context, Options, PageResult, acquire, ext_for, process_url
from ingestion.readable_markdown import removed_md
from ingestion.crawl.link_finder import FoundLink, decide, links_in_html, links_in_pdf
from ingestion.crawl.page_keys import canonical_key, normalise_url
from ingestion.crawl.page_records import classification_summary, fact_rows, parse_summary, reduced_document, version_number
from ingestion.crawl.polite_fetcher import FetchResult, Fetcher, now_pkt, render_with_playwright, sniff_content_type
from ingestion.crawl.robots_and_sitemap import SiteRules, check_all_sites, check_site_rules
from ingestion.crawl.trap_detection import TrapDetector

COUNTERS = ["items_done", "pages_fetched", "pages_new", "pages_changed", "pages_unchanged", "pages_failed",
            "pages_skipped", "alias_urls", "duplicates", "requests_made", "bytes_downloaded", "http_failures",
            "rendered_pages", "data_urls", "embedded_images"]
IMPORTANT_TYPES = set(settings.CRITICAL_PAGE_TYPES) | {"scholarship"}   # guide §6.7: new page -> alert


@dataclass
class CrawlOptions:
    max_pages: int = settings.MAX_PAGES_PER_RUN
    single_url: Optional[str] = None
    stored_pages: Optional[list[dict]] = None   # re-read lane: [{"url", "depth"}] answered from storage, links not followed
    resume: bool = False
    stop_at: Optional[str] = None          # "HH:MM" Asia/Karachi: pause there (end of the night window)
    render_js: bool = True


class SpeedMonitor:
    """Halve the speed when BU answers more than twice as slowly as normal (guide §6.4)."""

    def __init__(self, fetcher: Fetcher, on_change: Callable[[str], None]):
        self.fetcher, self.on_change = fetcher, on_change
        self.baseline: list[int] = []
        self.window: deque[int] = deque(maxlen=settings.SLOWDOWN_WINDOW)
        self.slowed = False

    def observe(self, elapsed_ms: int) -> None:
        if len(self.baseline) < settings.SLOWDOWN_BASELINE:
            self.baseline.append(elapsed_ms)
            return
        self.window.append(elapsed_ms)
        if len(self.window) < settings.SLOWDOWN_WINDOW:
            return
        normal, now = statistics.median(self.baseline), statistics.median(self.window)
        if not self.slowed and now > settings.SLOWDOWN_FACTOR * normal:
            self.slowed = True
            self.fetcher.limiter.slow_down(2.0)
            self.on_change(f"BU is answering slowly (median {now:.0f} ms vs normal {normal:.0f} ms): speed halved")
        elif self.slowed and now < settings.SLOWDOWN_RECOVER_FACTOR * normal:
            self.slowed = False
            self.fetcher.limiter.slow_down(1.0)
            self.on_change(f"BU is back to normal (median {now:.0f} ms vs normal {normal:.0f} ms): full speed again")


def layout_signature(soup) -> str:
    """The page's top-level boxes, e.g. 'div.homepage | div.content_container' (groups fallback pages)."""
    body = soup.body if soup is not None else None
    if body is None:
        return "(no body)"
    parts = []
    for ch in body.find_all(recursive=False):
        if ch.name in ("script", "style", "noscript", "link"):
            continue
        cls = (ch.get("class") or [""])[0]
        parts.append(ch.name + (f".{cls}" if cls else "") + (f"#{ch.get('id')}" if ch.get("id") and not cls else ""))
    return " | ".join(parts[:6]) or "(empty body)"


def _link_key(l: FoundLink) -> str:
    return l.normalised or l.url


class FullCrawl:
    def __init__(self, db, files, state, make_queue, options: CrawlOptions, *,
                 fetcher_factory: Optional[Callable] = None, log: Callable[[str], None] = print,
                 on_run_id: Optional[Callable[[int], None]] = None, today=None, use_process_pool: bool = True):
        self.db, self.files, self.state, self.make_queue = db, files, state, make_queue
        self.options = options
        self.fetcher_factory = fetcher_factory or (lambda store, on_request: Fetcher(store, on_request=on_request))
        self.log, self.on_run_id = log, on_run_id
        self.today = today or datetime.now(settings.TZ).date()
        self.counters = {c: 0 for c in COUNTERS}
        self.request_rows: list[dict] = []
        self.done_keys: set[str] = set()
        self.rules: dict[str, SiteRules] = {}
        self.trap = TrapDetector()
        self.alerted: set[str] = set()
        self.footer_contacts_done = False
        self.saved_keys: set[str] = set()                   # pages written in this run
        self.waiting_aliases: dict[str, list] = {}           # alias URLs for pages not written yet
        self.reached: dict[str, str] = {}                    # URL passed through by a redirect -> its page key
        self.use_process_pool = use_process_pool
        self.lane = "single-url" if options.single_url else "re-read" if options.stored_pages is not None else "full-sweep"
        self.deadline: Optional[datetime] = None

    # --- lifecycle ------------------------------------------------------------------------------

    async def run(self) -> int:
        self._open_run()
        self.store = ProductionStore(self.db, self.files, self.state)
        self.fetcher = self.fetcher_factory(self.store, self._on_request)
        self.speed = SpeedMonitor(self.fetcher, lambda msg: self._alert("speed_change", msg, "info"))
        from concurrent.futures import ProcessPoolExecutor
        self.cpu_pool = (ProcessPoolExecutor(max_workers=settings.PDF_WORKER_PROCESSES)
                         if self.use_process_pool else None)
        self.ctx = Context(self.store, self.fetcher, self.today, str(self.run_id),
                           Options(js=self.options.render_js, embed=False, refetch=False, stability=False,
                                   chunk=False, stop_when_unchanged=True), cpu_pool=self.cpu_pool)
        status, reason = "failed", "crashed"
        try:
            await self._begin()
            status, reason = await self._loop()
        except (KeyboardInterrupt, asyncio.CancelledError):
            status, reason = "paused", "interrupted (Ctrl-C or the process was stopped); continue with --resume"
        except Exception as e:  # noqa: BLE001
            status, reason = "failed", f"{type(e).__name__}: {e}"
            self._alert("run_failed", f"The run failed: {reason}", "critical",
                        details={"traceback": traceback.format_exc()[-3000:]})
            raise
        finally:
            self._finish(status, reason)
            await self.fetcher.aclose()
            if self.cpu_pool is not None:
                self.cpu_pool.shutdown(cancel_futures=True)
        return self.run_id

    def _open_run(self) -> None:
        o = self.options
        if o.resume:
            run = self.db.resumable_run()
            if run is None:
                raise SystemExit("Nothing to resume: no full-sweep run is running, paused or stopped.")
            self.run_id = run["id"]
            self.counters.update({c: run.get(c) or 0 for c in COUNTERS if c in run})
            self.counters.update({k: v for k, v in self._progress_from_redis().items() if k in COUNTERS})
            self.queue = self.make_queue(self.run_id)
            self.done_keys = self.db.done_keys(self.run_id)
            self.saved_keys = set(self.done_keys)
            self.reached = self.db.reached_urls(self.run_id)
            if self.queue.exists():
                back = self.queue.requeue_in_progress()
                self.log(f"resuming run {self.run_id}: {self.queue.size()} URLs queued ({back} put back from "
                         f"'in progress'), {len(self.done_keys)} pages already done")
            else:
                from ingestion.crawl.crawl_resuming import rebuild_queue
                info = rebuild_queue(self.db, self.queue, self.run_id)
                self.log(f"resuming run {self.run_id}: the Redis queue was missing, rebuilt from PostgreSQL: {info}")
                self._alert("queue_rebuilt", f"Redis had no queue for run {self.run_id}; rebuilt from fetch_log "
                                             f"and link: {info}", "warning", details=info)
            self.trap.restore(self.queue.seen_urls())
            self.queue.clear_stop()
            self.db.update_run(self.run_id, status="running", stop_reason=None, ended_at=None,
                               options={**(run.get("options") or {}), "resumed_at": now_pkt(),
                                        "max_pages": o.max_pages})
        else:
            self.run_id = self.db.create_run(self.lane, {k: v for k, v in asdict(o).items()}, o.max_pages)
            self.queue = self.make_queue(self.run_id)
        if self.on_run_id:
            self.on_run_id(self.run_id)
        if o.stop_at:
            hh, mm = (int(x) for x in o.stop_at.split(":"))
            now = datetime.now(settings.TZ)
            self.deadline = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if self.deadline <= now:
                self.deadline += timedelta(days=1)
        self.log(f"run {self.run_id} ({self.lane}) max pages {o.max_pages}"
                 + (f", pauses at {self.deadline:%Y-%m-%d %H:%M} PKT" if self.deadline else ""))

    async def _begin(self) -> None:
        o = self.options
        self._load_aliases()
        if o.stored_pages is not None:
            for p in o.stored_pages:                 # stored files, read again: nothing is asked of the site
                self._push_start(p["url"], "stored", depth=p.get("depth") or 0)
            return
        if o.single_url:
            host = (urlsplit(o.single_url).hostname or "").lower()
            if host in settings.ALLOWED_HOSTS:
                self.rules = {host: await check_site_rules(self.fetcher, host)}
            if not self.options.resume:
                self._push_start(o.single_url, "manual")
            return
        self.rules = await check_all_sites(self.fetcher)
        for host, r in self.rules.items():
            self.log(f"{host}: robots.txt {'FOUND' if r.robots_found else 'none'}; sitemap "
                     f"{'FOUND (' + str(len(r.sitemap_urls)) + ' URLs)' if r.sitemap_found else 'none'}")
            if r.robots_found:
                self._alert("robots_txt_appeared", f"{host} now has a robots.txt; the crawl obeys it.", "critical",
                            url=f"https://{host}/robots.txt", details={"robots_txt": r.robots_text})
            if r.sitemap_found:
                self._alert("sitemap_appeared", f"{host} now has a sitemap ({len(r.sitemap_urls)} URLs); "
                                                "its URLs were added to the queue.", "warning",
                            details={"files": r.sitemap_files, "examples": r.sitemap_urls[:20]})
        if self.options.resume and self.queue.size() == 0 and not self.done_keys:
            self._push_start(settings.START_URL, "start")      # the run stopped before anything was recorded
        if not self.options.resume:
            self._push_start(settings.START_URL, "start")
            for u in (x for r in self.rules.values() for x in r.sitemap_urls):
                link = FoundLink(u, normalise_url(u), "", "main", "sitemap")
                self._decide_and_queue([link], {"depth": 0, "key": None, "url": None})

    def _push_start(self, url: str, source: str, depth: int = 0) -> None:
        norm = normalise_url(url)
        self.queue.push({"url": url, "norm": norm, "depth": depth, "from_key": None, "from_url": None,
                         "source": source, "anchor": "", "location": "main", "kind": "page"})

    def _load_aliases(self) -> None:
        a = aliases()
        rows = [{"kind": "programme", "alias_text": k, "target": v, "source": "programme-and-campus-aliases.json"}
                for k, v in a.get("programmes", {}).items()]
        rows += [{"kind": "campus", "alias_text": p["pattern"], "target": p["code"], "note": p.get("note"),
                  "source": "programme-and-campus-aliases.json (pattern)"} for p in a.get("campus_patterns", [])]
        rows += [{"kind": "campus", "alias_text": k, "target": v, "source": "programme-and-campus-aliases.json (faculty codes)"}
                 for k, v in a.get("faculty_campus_codes", {}).items() if not k.startswith("_")]
        self.db.upsert_aliases(rows)

    async def _loop(self) -> tuple[str, Optional[str]]:
        in_flight: set[asyncio.Task] = set()
        recheck_queued = False
        max_pages = self.options.max_pages
        while True:
            stop = self._stop_reason()
            while stop is None and len(in_flight) < settings.PAGES_IN_PROGRESS \
                    and self.counters["items_done"] + len(in_flight) < max_pages:
                item = self.queue.pop()
                if item is None:
                    break
                in_flight.add(asyncio.create_task(self._handle(item)))
            if not in_flight:
                if stop:
                    return stop
                if self.counters["items_done"] >= max_pages:
                    self._alert("page_limit_hit", f"The run stopped at the page limit ({max_pages}); "
                                                  f"{self.queue.size()} URLs were still queued.", "warning",
                                details={"queued": self.queue.size()})
                    return "stopped", f"page limit reached ({max_pages}); {self.queue.size()} URLs still queued"
                if self.queue.size() == 0:
                    if self.lane == "full-sweep" and not recheck_queued:
                        recheck_queued = True
                        if self._queue_recheck():
                            continue
                    return "completed", None
                continue
            _, in_flight = await asyncio.wait(in_flight, timeout=10, return_when=asyncio.FIRST_COMPLETED)
            if len(self.request_rows) >= 25:
                self._flush_requests()

    def _stop_reason(self) -> Optional[tuple[str, str]]:
        if self.queue.stop_requested():
            return "paused", "stop requested (crawl-stop); continue with --resume"
        if self.deadline and datetime.now(settings.TZ) >= self.deadline:
            return "paused", f"night window ended ({self.options.stop_at} PKT); continue with --resume"
        req, fails = self.counters["requests_made"], self.counters["http_failures"]
        if req >= settings.MIN_REQUESTS_BEFORE_FAILURE_STOP and fails / req > settings.RUN_FAILURE_STOP_RATIO:
            msg = f"{fails} of {req} requests failed (more than {settings.RUN_FAILURE_STOP_RATIO:.0%}); run stopped"
            self._alert("failure_ratio_stop", msg, "critical")
            return "stopped", msg
        return None

    def _finish(self, status: str, reason: Optional[str]) -> None:
        self._flush_requests()
        complete = status == "completed" and self.lane == "full-sweep"
        self.db.update_run(self.run_id, status=status, stop_reason=reason, complete_sweep=complete,
                           ended_at=datetime.now(settings.TZ), **self._run_counters())
        if status == "completed":
            self.db.resolve_link_targets()
            if complete:
                changes = self.db.apply_sweep_status(self.run_id)
                self.log(f"page status after a complete sweep: {', '.join(f'{k} {len(v)}' for k, v in changes.items())}")
                for k in changes["removed"]:
                    self._alert("page_removed", f"{k}: 404/410 or redirected to the homepage 3 sweeps in a row",
                                "warning", page_key=k)
            self.queue.delete()
        self.log(f"run {self.run_id} {status}" + (f": {reason}" if reason else "") + " · " + self._progress_line())

    # --- one queue item ----------------------------------------------------------------------------

    async def _handle(self, item: dict) -> None:
        try:
            await self._process(item)
        except Exception as e:  # noqa: BLE001  (one bad page must not stop the crawl)
            self.counters["pages_failed"] += 1
            self.log(f"!! error on {item['url']}: {type(e).__name__}: {e}")
            self._alert("page_processing_error", f"{type(e).__name__}: {e}"[:500], "warning", url=item["url"],
                        details={"traceback": traceback.format_exc()[-3000:], "item": item})
        finally:
            self.queue.finish(item)
            self.counters["items_done"] += 1
            if self.counters["items_done"] % 25 == 0:
                self._flush_requests()
                self.db.update_run(self.run_id, **self._run_counters())
                self.queue.set_progress(self.counters)
                self.log(self._progress_line())

    async def _process(self, item: dict) -> None:
        url = item["url"]
        if item.get("kind") == "media":
            await self._record_media(item)
            return
        reached = self.reached.get(item.get("norm") or "")
        if reached and item.get("kind") == "page":
            # already downloaded in this run as a redirect target: record the alias, no new request
            self.counters["alias_urls"] += 1
            if reached in self.saved_keys:
                self.db.add_page_urls(self.run_id, reached, [(item["norm"], "requested")])
            else:
                self.waiting_aliases.setdefault(reached, []).append((item["norm"], "requested"))
            return
        fr = await acquire(url, self.ctx)
        if not fr.ok:
            self._fetch_failed(item, fr)
            return
        self.counters["pages_fetched"] += 1
        key = canonical_key(fr.final_url)
        passed = [n for n in (normalise_url(h["url"]) for h in fr.hops) if n and n != item.get("norm")]
        for n in passed:                                     # redirect hops and the final URL: never download again
            self.reached.setdefault(n, key)
        self.queue.mark_seen(passed)
        requested_key = canonical_key(url)
        if requested_key != key and requested_key.startswith(("page:", "int:page:")) and key.startswith(("page:", "int:page:")):
            self._alert("redirect_to_different_page", f"{requested_key} redirects to {key}", "info",
                        url=url, page_key=key, details={"hops": fr.hops})
        known = self.db.page_key_for_url(item["norm"]) if item.get("norm") else None
        if key == "home:index" and known and known != "home:index":
            self.db.mark_gone(self.run_id, known)              # a known page now redirects to the homepage
        if key in self.done_keys:
            self._save_alias(item, fr, key)
            return
        self.done_keys.add(key)
        pr = await process_url(url, self.ctx)
        if pr.error:                                          # a file type with no reader (e.g. .doc, .zip)
            self._save_unsupported(item, fr, pr, key)
            return
        links, compare, rendered_html, render_note = await self._links_and_rendering(item, fr, pr, key)
        link_rows = self._decide_and_queue(links, {"depth": item["depth"], "key": key, "url": fr.final_url})
        link_rows += self._data_url_items(pr, item, key, fr.final_url)
        extra_facts = self._footer_contacts(pr, key)
        self._save_page(item, fr, pr, key, link_rows, compare, rendered_html, render_note, extra_facts)
        self._save_embedded_images(pr, item, key)

    # --- links, JavaScript, data URLs --------------------------------------------------------------

    async def _links_and_rendering(self, item, fr: FetchResult, pr: PageResult, key: str):
        found: list[FoundLink] = []
        if pr.kind == "html":
            found = links_in_html(fr.body, fr.final_url)
        elif pr.kind == "pdf":
            found = await asyncio.to_thread(links_in_pdf, fr.body, fr.final_url)
        rendered = pr.rendered_html
        note = None
        wants_render = pr.kind == "html" and self.options.render_js and rendered is None and (
            key == "home:index" or item.get("source") in ("start", "manual")
            or "script_loads_data" in (pr.html.js_signals if pr.html else []))
        if wants_render:
            captured: list[dict] = []
            html2, problem = await render_with_playwright(fr.final_url, self.fetcher.limiter, self.fetcher.ua,
                                                          captured=captured, on_request=self._on_request)
            if html2:
                rendered = html2
                pr.data_responses.extend(captured)
            else:
                note = problem
        compare = None
        if rendered:
            self.counters["rendered_pages"] += 1
            static_keys = {_link_key(l) for l in found}
            r_links = links_in_html(rendered, fr.final_url)
            r_keys = {_link_key(l) for l in r_links}
            only_rendered = [l for l in r_links if _link_key(l) not in static_keys]
            for l in only_rendered:
                l.source_tag = "rendered_page"
                found.append(l)
            compare = {"static_links": len(static_keys), "rendered_links": len(r_keys),
                       "only_after_rendering": sorted(r_keys - static_keys)[:200],
                       "only_in_plain_download": sorted(static_keys - r_keys)[:200],
                       "data_responses": [{"url": d["url"], "method": d.get("method"), "status": d.get("status"),
                                           "content_type": d.get("content_type"),
                                           "bytes": len(d["body"]) if d.get("body") is not None else None}
                                          for d in pr.data_responses]}
        return found, compare, rendered, note

    def _decide_and_queue(self, links: list[FoundLink], parent: dict) -> list[dict]:
        rows = []
        next_depth = (parent["depth"] or 0) + 1
        for l in links:
            d = decide(l)
            if d == "follow":
                if self.options.single_url:
                    d = "not_followed_single_page"
                elif self.lane == "re-read":
                    pass                             # the link keeps its decision; a re-read queues nothing
                elif not self._robots_allow(l.normalised):
                    d = "robots"
                elif next_depth > settings.MAX_LINK_DEPTH:
                    d = "depth_limit"
                    self._alert_once("depth_limit", f"Links deeper than {settings.MAX_LINK_DEPTH} were not followed "
                                                    f"(first: {l.normalised})", url=l.normalised)
                elif not self.queue.is_seen(l.normalised):
                    trap = self.trap.check(l.normalised)
                    if trap:
                        d = "trap:" + trap.split(":", 1)[0]
                        self._alert_once("trap:" + trap, f"Trap: {trap} — URLs of this kind are no longer followed "
                                                          f"(first refused: {l.normalised})", url=l.normalised)
                    else:
                        self.queue.push({"url": l.url, "norm": l.normalised, "depth": next_depth,
                                         "from_key": parent["key"], "from_url": parent["url"], "source": l.source_tag,
                                         "anchor": l.anchor[:300], "location": l.location, "kind": "page"})
            elif d == "video_or_audio" and self.lane == "full-sweep" and l.normalised \
                    and (urlsplit(l.normalised).hostname or "") in settings.ALLOWED_HOSTS \
                    and not self.queue.is_seen(l.normalised):
                self.queue.push({"url": l.url, "norm": l.normalised, "depth": next_depth, "from_key": parent["key"],
                                 "from_url": parent["url"], "source": l.source_tag, "anchor": l.anchor[:300],
                                 "location": l.location, "kind": "media"})
            rows.append({"to_url": _link_key(l), "anchor": l.anchor, "location": l.location,
                         "source_tag": l.source_tag, "decision": d})
        return rows

    def _data_url_items(self, pr: PageResult, item: dict, key: str, page_url: str) -> list[dict]:
        """Data responses captured while rendering become their own pages (section data-urls)."""
        rows = []
        for d in pr.data_responses:
            norm = normalise_url(d["url"])
            if not norm or d.get("status") != 200 or d.get("body") is None:
                continue
            rows.append({"to_url": norm, "anchor": "", "location": "script", "source_tag": "data_url",
                         "decision": "follow"})
            if self.queue.is_seen(norm) or self.lane != "full-sweep":
                continue
            body = d["body"]
            ct = sniff_content_type(d.get("content_type"), body, d["url"])
            rec = FetchResult(requested_url=d["url"], final_url=d["url"], status=200,
                              hops=[{"url": d["url"], "status": 200, "via": "playwright"}], content_type=ct,
                              fetched_at=now_pkt(), attempts=1).record()
            rec["raw_location"] = self.store.put_raw(canonical_key(d["url"]), body, ext_for(ct))
            self.store.save_fetch(d["url"], rec)
            self.queue.push({"url": d["url"], "norm": norm, "depth": item["depth"] + 1, "from_key": key,
                             "from_url": page_url, "source": "data_url", "anchor": "", "location": "script",
                             "kind": "data", "method": d.get("method")})
            self.counters["data_urls"] += 1
        return rows

    def _robots_allow(self, url: Optional[str]) -> bool:
        if not url:
            return True
        r = self.rules.get((urlsplit(url).hostname or "").lower())
        return r is None or r.allows(url, self.fetcher.ua)

    def _queue_recheck(self) -> int:
        """End of a sweep: known pages not fetched yet (no longer linked?) are fetched once more."""
        n = 0
        for r in self.db.pages_not_seen(self.run_id):
            url = r.get("final_url") or r.get("requested_url")
            norm = normalise_url(url) if url else None
            if norm and not self.queue.is_seen(norm):
                self.queue.push({"url": url, "norm": norm, "depth": settings.MAX_LINK_DEPTH, "from_key": None,
                                 "from_url": None, "source": "known_page_recheck", "anchor": "", "location": "main",
                                 "kind": "page"})
                n += 1
        if n:
            self.log(f"re-checking {n} known page(s) not reached through links in this sweep")
        return n

    def _footer_contacts(self, pr: PageResult, key: str) -> list[dict]:
        """The site footer's campus addresses, saved once per run (guide §6.5)."""
        if self.footer_contacts_done or pr.html is None or pr.unchanged or pr.doc is None:
            return []
        if pr.classification is not None and pr.classification.pii_blocked:
            return []
        el = pr.html.soup.select_one("div.footer_page") if pr.html.soup is not None else None
        el = el if el is not None else pr.html.regions.get("footer")
        rows = parse_footer_locations(footer_lines(el) or [], key) if el is not None else []
        if rows:
            self.footer_contacts_done = True
        return rows

    # --- saving -----------------------------------------------------------------------------------

    def _identity(self, key: str, pr: Optional[PageResult], item: dict, final_url: str, kind: Optional[str]) -> dict:
        ident = self.db.page_identity(key)
        if ident:
            return {"website": ident["website"], "section": ident["section"], "title_slug": ident["title_slug"],
                    "is_new": False, "depth": ident.get("depth")}
        title = (pr.doc or {}).get("title") if pr is not None and pr.doc else None
        if kind in ("pdf", "office", "image", "other") and item.get("anchor"):
            title = item["anchor"]                            # files: the link text names them best
        return {"website": website_of(key), "section": section_of(key, kind, item.get("kind") == "data"),
                "title_slug": title_slug(title or item.get("anchor"), final_url), "is_new": True, "depth": None}

    def _page_row(self, key: str, ident: dict, item: dict, **fields) -> dict:
        row = {"key": key, "website": ident["website"], "section": ident["section"], "title_slug": ident["title_slug"],
               "title": None, "page_type": None, "fetch_outcome": "ok",
               "audience": "international" if key.startswith("int:") else None, "needs_js": False,
               "pii_blocked": False, "content_type": None, "size_bytes": None, "content_hash": None,
               "latest_version": None, "duplicate_of": None, "depth": item.get("depth"),
               "found_from_key": item.get("from_key"), "found_via_url": item.get("url"),
               "found_via_source": item.get("source"), "checked_at": datetime.now(settings.TZ), "changed_at": None}
        row.update(fields)
        return row

    def _urls(self, item: dict, fr: FetchResult, key: str, how_requested: str = "requested") -> list:
        out = []
        if item.get("norm"):
            out.append((item["norm"], how_requested))
        for h in fr.hops[:-1]:
            n = normalise_url(h["url"])
            if n:
                out.append((n, "redirect"))
        if fr.final_url:
            n = normalise_url(fr.final_url)
            if n:
                out.append((n, "final"))
        seen, uniq = set(), []
        for u, how in out:
            if u not in seen:
                seen.add(u)
                uniq.append((u, how))
        return uniq

    def _save_page(self, item, fr: FetchResult, pr: PageResult, key: str, link_rows: list[dict],
                   compare: Optional[dict], rendered_html: Optional[str], render_note: Optional[str],
                   extra_facts: list[dict]) -> None:
        ident = self._identity(key, pr, item, fr.final_url, pr.kind)
        cl = pr.classification
        pii = bool(cl and cl.pii_blocked)
        needs_js = bool(pr.js.get("needs_js") or rendered_html)
        body = fr.body
        size = len(body) if body is not None else None
        if pr.unchanged:
            self.store.drop(fr.raw_location)
            self.counters["pages_unchanged"] += 1
            self._save({"page": self._page_row(key, ident, item, needs_js=needs_js,
                                                                   content_type=fr.content_type, size_bytes=size),
                                            "urls": self._urls(item, fr, key), "links": link_rows})
            return
        version = version_number(pr)
        fp = pr.doc["extraction"]["content_hash"]
        has_content = any(b.get("type") != "nav" for b in pr.doc.get("blocks") or [])
        # "exactly the same main content" only counts when there is content (two empty scans are not duplicates)
        duplicate_of = None if pii or not has_content else self.db.same_content_page(fp, key)
        title, page_type = pr.doc.get("title"), cl.page_type if cl else None
        page = self._page_row(key, ident, item, title=title, page_type=page_type, needs_js=needs_js, pii_blocked=pii,
                              content_type=fr.content_type, size_bytes=size, content_hash=fp,
                              latest_version=None if duplicate_of else version, duplicate_of=duplicate_of,
                              changed_at=None if duplicate_of else datetime.now(settings.TZ))
        if duplicate_of:
            # exactly the same main content as another page: keep that one, store this one as its alias
            self.store.drop(fr.raw_location)
            self.store.take_version_record(key)
            self.counters["duplicates"] += 1
            self._save({"page": page, "urls": [(u, "same_content") for u, _ in self._urls(item, fr, key)],
                                            "url_key": duplicate_of, "links": link_rows})
            return
        fetched_at = fr.fetched_at or now_pkt()
        raw_loc = rendered_loc = ocr_loc = None
        if pii:
            self.store.drop(fr.raw_location)                  # personal data: the raw file is never kept
        else:
            path = lambda ext, variant=None: raw_file_path(ident["website"], ident["section"], ident["title_slug"],  # noqa: E731
                                                          key, fetched_at, version, ext, variant)
            raw_loc = self.store.upload(fr.raw_location, path(pr.raw_ext), fr.content_type)
            if rendered_html:
                rendered_loc = self.store.upload_bytes(rendered_html.encode("utf-8"), path(".html", "rendered"),
                                                       "text/html; charset=utf-8")
            if pr.pdf is not None and pr.pdf.ocr_pdf:
                ocr_loc = self.store.upload_bytes(pr.pdf.ocr_pdf, path(".pdf", "ocr"), "application/pdf")
        doc = pr.doc
        if pii:
            doc = reduced_document(doc, cl.pii_reasons)
        else:
            doc = {**doc, "source": {**doc["source"], "raw_snapshot": raw_loc}}
        record = self.store.take_version_record(key) or {}
        record = {**record, "raw_location": raw_loc,
                  "layout": layout_signature(pr.html.soup) if pr.html is not None else None}
        js = dict(pr.js)
        js.pop("static", None)
        if compare:
            js["link_comparison"] = compare
        if render_note:
            js["render_problem"] = render_note
        v = pr.validation
        version_row = {
            "page_key": key, "version": version, "is_latest": True, "crawl_run_id": self.run_id,
            "fetched_at": fetched_at, "requested_url": item["url"], "final_url": fr.final_url,
            "redirect_hops": fr.hops, "content_type": fr.content_type, "content_hash": fp, "raw_location": raw_loc,
            "raw_sha256": __import__("hashlib").sha256(body).hexdigest() if body is not None else None,
            "raw_bytes": size, "rendered_location": rendered_loc, "ocr_pdf_location": ocr_loc,
            "extraction_method": pr.doc["extraction"]["method"], "text_source": pr.doc["extraction"]["text_source"],
            "ocr": pr.doc["extraction"]["ocr"], "language": pr.doc.get("language"), "title": title,
            "page_type": page_type, "classification": classification_summary(pr), "extracted_document": doc,
            "warnings": list(pr.doc.get("warnings") or []), "parse_summary": None if pii else parse_summary(pr),
            "parser_note": pr.parser_note, "validation": v.dump() if v else None,
            "validation_outcome": v.page_outcome if v else None, "javascript": js or None,
            "embedded_images": [{k: im.get(k) for k in ("src", "alt", "status", "words", "mean_conf", "note")}
                                for im in pr.embedded_images] or None,
            "not_tested": list(pr.not_tested),
            "removed_report_md": None if pii or pr.html is None else removed_md(pr),
            "version_record": record}
        facts = {} if pii else fact_rows(pr, key, version, self.db.programme_id, extra_facts)
        self._save({"page": page, "urls": self._urls(item, fr, key), "version": version_row,
                                        "facts": facts, "links": link_rows})
        self.store.note_saved_version(key, page_type, {**record, "version": version, "content_hash": fp,
                                                       "page_type": page_type,
                                                       "terms": [t["term"] for t in (cl.terms if cl else [])]})
        self.counters["pages_new" if version == 1 and ident["is_new"] else "pages_changed"] += 1
        if ident["is_new"] and page_type in IMPORTANT_TYPES:
            self._alert("new_important_page", f"New {page_type} page: {title}", "info", page_key=key, url=fr.final_url)
        if pr.doc["extraction"]["method"].startswith("fallback"):
            sig = record["layout"] or "(unknown)"
            self._alert_once("layout:" + sig, f"Unknown layout (no template rule): {sig} — first seen on {key}",
                             url=fr.final_url, page_key=key, kind="unknown_layout")
        if pii:
            self._alert("pii_blocked_page", f"Personal data: {title} ({'; '.join(cl.pii_reasons)[:200]})", "info",
                        page_key=key, url=fr.final_url)

    def _save(self, rec: dict) -> None:
        """Write one page; then any alias URLs that arrived while it was still being processed."""
        self.db.save_page(self.run_id, rec)
        key = rec["page"]["key"]
        self.saved_keys.add(key)
        waiting = self.waiting_aliases.pop(key, [])
        if waiting:
            self.db.add_page_urls(self.run_id, key, waiting)

    def _save_alias(self, item: dict, fr: FetchResult, key: str) -> None:
        self.counters["alias_urls"] += 1
        self.store.drop(fr.raw_location)                     # the page itself is saved from another URL
        urls = self._urls(item, fr, key)
        if key in self.saved_keys:
            self.db.add_page_urls(self.run_id, key, urls)
        else:                                                # the other URL is still being processed
            self.waiting_aliases.setdefault(key, []).extend(urls)

    def _save_unsupported(self, item: dict, fr: FetchResult, pr: PageResult, key: str) -> None:
        """A file with no reader: stored as is, marked type_not_supported_yet (guide §5.2 + owner's rule)."""
        self.counters["pages_skipped"] += 1
        kind = "office" if pr.kind == "office" else "other"
        ident = self._identity(key, None, item, fr.final_url, kind)
        prev = self.db.latest_version_record(key)
        body = fr.body or b""
        fp = "sha256:" + __import__("hashlib").sha256(body).hexdigest()
        outcome = "type_not_supported_yet" if (pr.error or "").startswith(("type_not_supported_yet", "unsupported")) \
            else f"error:{pr.error}"[:200]
        if prev and prev.get("content_hash") == fp:
            self.store.drop(fr.raw_location)
            self.counters["pages_unchanged"] += 1
            self._save({"page": self._page_row(key, ident, item, fetch_outcome=outcome,
                                                                   content_type=fr.content_type, size_bytes=len(body)),
                                            "urls": self._urls(item, fr, key)})
            return
        version = (prev["version"] + 1) if prev else 1
        fetched_at = fr.fetched_at or now_pkt()
        raw_loc = self.store.upload(fr.raw_location, raw_file_path(ident["website"], ident["section"], ident["title_slug"],
                                                                   key, fetched_at, version, pr.raw_ext), fr.content_type)
        page = self._page_row(key, ident, item, fetch_outcome=outcome, content_type=fr.content_type,
                              size_bytes=len(body), content_hash=fp, latest_version=version,
                              title=item.get("anchor") or None, changed_at=datetime.now(settings.TZ))
        version_row = {"page_key": key, "version": version, "is_latest": True, "crawl_run_id": self.run_id,
                       "fetched_at": fetched_at, "requested_url": item["url"], "final_url": fr.final_url,
                       "redirect_hops": fr.hops, "content_type": fr.content_type, "content_hash": fp,
                       "raw_location": raw_loc, "raw_sha256": fp[7:], "raw_bytes": len(body),
                       "extraction_method": None, "warnings": [outcome], "parser_note": pr.error,
                       "version_record": {"raw_location": raw_loc}}
        self._save({"page": page, "urls": self._urls(item, fr, key), "version": version_row})

    def _save_embedded_images(self, pr: PageResult, item: dict, page_key: str) -> None:
        """Images read inside a page's main box are files too: page row + raw file + OCR result."""
        for im in pr.embedded_images:
            rec = self.store.fetches.get(im.get("src") or "")
            if not rec or not rec.get("raw_location") or not rec.get("final_url"):
                continue
            key = canonical_key(rec["final_url"])
            if key in self.done_keys:
                continue
            self.done_keys.add(key)
            try:
                data = self.store.get_raw(rec["raw_location"])
            except Exception:  # noqa: BLE001
                continue
            fp = "sha256:" + __import__("hashlib").sha256(data).hexdigest()
            img_item = {"url": im["src"], "norm": normalise_url(im["src"]), "depth": item["depth"] + 1,
                        "from_key": page_key, "source": "img", "anchor": im.get("alt") or "", "kind": "page"}
            ident = self._identity(key, None, img_item, rec["final_url"], "image")
            prev = self.db.latest_version_record(key)
            base = dict(content_type=rec.get("content_type"), size_bytes=len(data), title=im.get("alt") or None,
                        page_type="image")
            if prev and prev.get("content_hash") == fp:
                self.store.drop(rec["raw_location"])
                self._save({"page": self._page_row(key, ident, img_item, **base),
                                                "urls": [(img_item["norm"], "requested")] if img_item["norm"] else []})
                continue
            version = (prev["version"] + 1) if prev else 1
            fetched_at = rec.get("fetched_at") or now_pkt()
            raw_loc = self.store.upload(rec["raw_location"], raw_file_path(
                ident["website"], ident["section"], ident["title_slug"], key, fetched_at, version,
                ext_for(rec.get("content_type") or "")), rec.get("content_type") or "application/octet-stream")
            doc = {"doc_id": f"{key}@v{version}",
                   "source": {"url": im["src"], "final_url": rec["final_url"], "canonical_key": key,
                              "content_type": rec.get("content_type"), "fetched_at": fetched_at, "raw_snapshot": raw_loc},
                   "extraction": {"method": "image:tesseract (inside a page)", "text_source": "ocr", "ocr": True,
                                  "content_hash": fp, "warnings": im.get("warnings") or []},
                   "title": im.get("alt") or None, "language": None, "blocks": im.get("blocks") or [],
                   "warnings": im.get("warnings") or [], "found_on_page": page_key, "ocr_status": im.get("status")}
            version_row = {"page_key": key, "version": version, "is_latest": True, "crawl_run_id": self.run_id,
                           "fetched_at": fetched_at, "requested_url": im["src"], "final_url": rec["final_url"],
                           "content_type": rec.get("content_type"), "content_hash": fp, "raw_location": raw_loc,
                           "raw_sha256": fp[7:], "raw_bytes": len(data), "extraction_method": doc["extraction"]["method"],
                           "text_source": "ocr", "ocr": True, "title": im.get("alt") or None, "page_type": "image",
                           "extracted_document": doc, "warnings": doc["warnings"],
                           "parser_note": f"image inside {page_key}: {im.get('status')}",
                           "version_record": {"raw_location": raw_loc}}
            self._save({"page": self._page_row(key, ident, img_item, **base, content_hash=fp,
                                                                   latest_version=version,
                                                                   changed_at=datetime.now(settings.TZ)),
                                            "urls": [(img_item["norm"], "requested")] if img_item["norm"] else [],
                                            "version": version_row})
            self.counters["embedded_images"] += 1

    def _fetch_failed(self, item: dict, fr: FetchResult) -> None:
        if fr.skipped and not fr.skipped.startswith("refused:"):
            # too big (over 50 MB) or video/audio found by its content type: record that it exists
            self.counters["pages_skipped"] += 1
            final = fr.final_url or item["url"]
            key = canonical_key(final)
            if key in self.done_keys:
                return
            self.done_keys.add(key)
            m = re.search(r"\((\d+) bytes\)", fr.skipped)
            ident = self._identity(key, None, item, final, "other")
            page = self._page_row(key, ident, item, fetch_outcome=f"skipped:{fr.skipped.split(' ')[0]}",
                                  size_bytes=int(m.group(1)) if m else None, title=item.get("anchor") or None)
            self._save({"page": page, "urls": self._urls(item, fr, key)})
            return
        self.counters["pages_failed" if not fr.skipped else "pages_skipped"] += 1
        status = fr.status or next((h.get("status") for h in reversed(fr.hops) if h.get("status")), None)
        self._alert("fetch_failed", f"{item['url']}: {fr.error or fr.skipped}", "info", url=item["url"],
                    details={"error": fr.error or fr.skipped, "status": status, "from_key": item.get("from_key"),
                             "final_url": fr.final_url, "norm": item.get("norm")})
        if status in (404, 410) and item.get("norm"):
            known = self.db.page_key_for_url(item["norm"])
            if known:
                self.db.mark_gone(self.run_id, known)

    async def _record_media(self, item: dict) -> None:
        """Video / audio on the BU hosts: not downloaded; a HEAD request records that it exists and its size."""
        self.counters["pages_skipped"] += 1
        status, size, ctype = await self.fetcher.head_size(item["url"])
        key = canonical_key(item["url"])
        if key in self.done_keys:
            return
        self.done_keys.add(key)
        ident = self._identity(key, None, item, item["url"], "other")
        page = self._page_row(key, ident, item, fetch_outcome="skipped:video_or_audio" if status and status < 400
                              else f"skipped:video_or_audio (HEAD {status})", size_bytes=size, content_type=ctype,
                              title=item.get("anchor") or None)
        self._save({"page": page, "urls": [(item["norm"], "requested")]})

    # --- requests, counters, alerts ------------------------------------------------------------

    def _on_request(self, row: dict) -> None:
        row = {**row, "at": datetime.now(settings.TZ)}
        self.request_rows.append(row)
        self.counters["requests_made"] += 1
        self.counters["bytes_downloaded"] += row.get("bytes") or 0
        status, err = row.get("status_code"), row.get("error") or ""
        if row.get("method") == "http":
            failed = (err.startswith(("error:", "retry:"))) or (status is not None and (status >= 500 or status in (403, 429)))
            if failed:
                self.counters["http_failures"] += 1
            elif status and status < 400 and row.get("elapsed_ms") and "html" in (row.get("content_type") or ""):
                self.speed.observe(row["elapsed_ms"])

    def _flush_requests(self) -> None:
        rows, self.request_rows = self.request_rows, []
        self.db.log_requests(self.run_id, rows)

    def _run_counters(self) -> dict:
        return {k: self.counters[k] for k in ("pages_fetched", "pages_new", "pages_changed", "pages_unchanged",
                                               "pages_failed", "pages_skipped", "requests_made", "bytes_downloaded")}

    def _progress_from_redis(self) -> dict:
        try:
            return self.make_queue(self.db.resumable_run()["id"]).get_progress()
        except Exception:  # noqa: BLE001
            return {}

    def _progress_line(self) -> str:
        c = self.counters
        rate = c["http_failures"] / c["requests_made"] if c["requests_made"] else 0
        return (f"[{datetime.now(settings.TZ):%H:%M:%S}] done {c['items_done']}/{self.options.max_pages} · queue "
                f"{self.queue.size()} · new {c['pages_new']} changed {c['pages_changed']} unchanged "
                f"{c['pages_unchanged']} failed {c['pages_failed']} skipped {c['pages_skipped']} alias "
                f"{c['alias_urls']} dup {c['duplicates']} · images {c['embedded_images']} data-urls {c['data_urls']} "
                f"rendered {c['rendered_pages']} · requests {c['requests_made']} ({rate:.1%} failed) · "
                f"{c['bytes_downloaded'] / 1e6:.1f} MB")

    def _alert(self, kind: str, message: str, severity: str = "warning", page_key: Optional[str] = None,
               url: Optional[str] = None, details: Optional[dict] = None) -> None:
        try:
            self.db.add_alert(self.run_id, kind, message, severity, page_key=page_key, url=url, details=details)
        except Exception:  # noqa: BLE001
            pass
        if severity != "info":
            self.log(f"ALERT [{severity}] {kind}: {message}")

    def _alert_once(self, marker: str, message: str, url: Optional[str] = None, page_key: Optional[str] = None,
                    kind: Optional[str] = None) -> None:
        if marker in self.alerted:
            return
        self.alerted.add(marker)
        self._alert(kind or marker.split(":", 1)[0], message, "warning", page_key=page_key, url=url)
