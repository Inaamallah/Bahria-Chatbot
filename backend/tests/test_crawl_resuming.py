"""The crawl, end to end on a fake BU site (httpx MockTransport; nothing leaves the machine).

Checks: one start URL finds every linked page; each URL is downloaded at most once per run;
a stopped run continues with --resume (queue kept, or rebuilt from the database when Redis was
lost, or with pages that were "in progress" when the process died).
"""
from __future__ import annotations

import asyncio
from collections import Counter

import httpx
import pytest

from data_collection import settings
from data_collection.crawling.full_crawl import CrawlOptions, FullCrawl
from data_collection.crawling.polite_fetcher import Fetcher, RateLimiter
from storage.redis_queue import MemoryCrawlQueue

from .in_memory_stores import MemoryDatabase, MemoryFiles, MemoryState, site_page

BASE = "https://www.bahria.edu.pk"
SITE = {
    "/home/index": site_page("Bahria University", ["/page/PageTemplate4?pageContentId=1&websiteId=1",
                                                   "/page/PageTemplate4?pageContentId=2&WebsiteID=1",
                                                   "/page/RedirectToPageTemplate?pageContentId=8895&websiteId=1",
                                                   "mailto:info@bahria.edu.pk", "https://example.com/x",
                                                   "https://cms.bahria.edu.pk/Logins/Student"]),
    "/page/pagetemplate4?pagecontentid=1": site_page("Page one", ["/page/PageTemplate4?pageContentId=3#top",
                                                                  "/page/PageTemplate4?pageContentId=5546"]),
    "/page/pagetemplate4?pagecontentid=2": site_page("Page two", ["/page/pagetemplate4?PAGECONTENTID=1",
                                                                  "/page/PageTemplate4?pageContentId=4"]),
    "/page/pagetemplate4?pagecontentid=3": site_page("Page three", []),
    "/page/pagetemplate4?pagecontentid=4": site_page("Page four", ["https://portal.bahria.edu.pk/x"]),
    "/page/pagetemplate4?pagecontentid=5546": site_page("Admission Plan Spring 2027", []),
}
EXPECTED_KEYS = {"home:index", "page:1", "page:2", "page:3", "page:4", "page:5546"}


class FakeSite:
    def __init__(self):
        self.hits: Counter[str] = Counter()

    def handler(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path.lower() + (("?" + req.url.query.decode().lower()) if req.url.query else "")
        path = path.replace("&websiteid=1", "")
        self.hits[path] += 1
        if "redirecttopagetemplate" in path:
            return httpx.Response(302, headers={"location": "/page/PageTemplate4?pageContentId=5546&websiteId=1"})
        if path in SITE:
            return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=SITE[path])
        return httpx.Response(404, content=b"not found")


def make_crawl(db, queues, site, monkeypatch, pool=False, **opts):
    monkeypatch.setenv("BU_BOT_CONTACT", "test@example.com")
    monkeypatch.setattr(settings, "BACKOFF_BASE_S", 0.01)

    def fetcher_factory(store, on_request):
        f = Fetcher(store, RateLimiter(None, rps=1000), on_request=on_request)
        f.client = httpx.AsyncClient(transport=httpx.MockTransport(site.handler), headers=f.client.headers,
                                     follow_redirects=False)
        return f

    def make_queue(run_id):
        return queues.setdefault(run_id, MemoryCrawlQueue(run_id))

    return FullCrawl(db, MemoryFiles(), MemoryState(), make_queue, CrawlOptions(render_js=False, **opts),
                     fetcher_factory=fetcher_factory, log=lambda s: None, use_process_pool=pool)


def page_hits(site: FakeSite) -> Counter:
    return Counter({k: v for k, v in site.hits.items() if not k.endswith(("robots.txt", "sitemap.xml"))})


def downloaded_once(site: FakeSite) -> bool:
    """Every URL once; the one exception is a redirect target (5546) whose direct link was processed at
    the same moment as the redirect (the crawl cannot know where a redirect leads before fetching it)."""
    hits = page_hits(site)
    return all(v == 1 for k, v in hits.items() if not k.endswith("pagecontentid=5546"))         and hits["/page/pagetemplate4?pagecontentid=5546"] <= 2


def test_one_start_url_finds_every_page_once(monkeypatch):
    db, site = MemoryDatabase(), FakeSite()
    run_id = asyncio.run(make_crawl(db, {}, site, monkeypatch).run())
    assert db.runs[run_id]["status"] == "completed"
    assert EXPECTED_KEYS <= set(db.pages)
    assert downloaded_once(site)
    assert db.urls["https://www.bahria.edu.pk/page/redirecttopagetemplate?pagecontentid=8895"] == "page:5546"
    decisions = {l["to_url"]: l["decision"] for l in db.links.values()}
    assert decisions["https://example.com/x"] == "external"
    assert decisions["https://cms.bahria.edu.pk/logins/student"] == "blocked"
    assert decisions["https://portal.bahria.edu.pk/x"] == "other_subdomain"
    assert decisions["mailto:info@bahria.edu.pk"] == "blocked_scheme"
    assert all(v["is_latest"] for vs in db.versions.values() for v in vs[-1:])


def test_resume_after_page_limit_keeps_queue(monkeypatch):
    db, site, queues = MemoryDatabase(), FakeSite(), {}
    run_id = asyncio.run(make_crawl(db, queues, site, monkeypatch, max_pages=3).run())
    assert db.runs[run_id]["status"] == "stopped"
    assert len(db.pages) < len(EXPECTED_KEYS)
    again = asyncio.run(make_crawl(db, queues, site, monkeypatch, resume=True).run())
    assert again == run_id and db.runs[run_id]["status"] == "completed"
    assert EXPECTED_KEYS <= set(db.pages)
    assert downloaded_once(site)


def test_resume_rebuilds_the_queue_when_redis_was_lost(monkeypatch):
    db, site = MemoryDatabase(), FakeSite()
    run_id = asyncio.run(make_crawl(db, {}, site, monkeypatch, max_pages=3).run())
    lost = {}                                                    # a new, empty "Redis"
    asyncio.run(make_crawl(db, lost, site, monkeypatch, resume=True).run())
    assert db.runs[run_id]["status"] == "completed"
    assert EXPECTED_KEYS <= set(db.pages)
    assert downloaded_once(site)
    assert any(a["kind"] == "queue_rebuilt" for a in db.alerts)


def test_pages_in_progress_when_the_process_died_are_done_on_resume(monkeypatch):
    db, site, queues = MemoryDatabase(), FakeSite(), {}
    run_id = asyncio.run(make_crawl(db, queues, site, monkeypatch, max_pages=2).run())
    q = queues[run_id]
    taken = q.pop()                                              # a worker took it, then the process died
    assert taken is not None and q.in_progress() == 1
    asyncio.run(make_crawl(db, queues, site, monkeypatch, resume=True).run())
    assert q.in_progress() == 0
    assert EXPECTED_KEYS <= set(db.pages)


@pytest.mark.parametrize("limit,depth_hit", [(1, True), (12, False)])
def test_depth_limit(monkeypatch, limit, depth_hit):
    monkeypatch.setattr(settings, "MAX_LINK_DEPTH", limit)
    db, site = MemoryDatabase(), FakeSite()
    asyncio.run(make_crawl(db, {}, site, monkeypatch).run())
    assert ("page:3" not in db.pages) == depth_hit
    assert any(l["decision"] == "depth_limit" for l in db.links.values()) == depth_hit


def _pdf_with_link() -> bytes:
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Admission Policy 2026. Applicants must meet the rules below.")
    page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(70, 60, 300, 80),
                      "uri": "https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=77"})
    return doc.tobytes()


def test_pdf_is_extracted_in_a_worker_process_and_its_links_followed(monkeypatch):
    class PdfSite(FakeSite):
        def handler(self, req):
            path = req.url.path.lower()
            if path.endswith("/policy.pdf"):
                self.hits[path] += 1
                return httpx.Response(200, headers={"content-type": "application/pdf"}, content=_pdf_with_link())
            if "pagecontentid=77" in str(req.url).lower():
                self.hits["77"] += 1
                return httpx.Response(200, headers={"content-type": "text/html"}, content=site_page("Linked from a PDF", []))
            if path == "/home/index":
                self.hits[path] += 1
                return httpx.Response(200, headers={"content-type": "text/html"},
                                      content=site_page("Home", ["/content/Downloads/Policy.pdf"]))
            return httpx.Response(404)

    db, site = MemoryDatabase(), PdfSite()
    asyncio.run(make_crawl(db, {}, site, monkeypatch, pool=True).run())
    assert db.pages["file:policy"]["section"] == "downloads"
    v = db.versions["file:policy"][-1]
    assert v["extraction_method"] == "pdf:pymupdf" and v["raw_location"].endswith("__version-1.pdf")
    assert "page:77" in db.pages
    assert any(l["location"] == "pdf" and l["source_tag"] == "pdf_link" for l in db.links.values())
