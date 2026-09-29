"""A1 fetcher rules, offline (httpx MockTransport; no request leaves the machine)."""
from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from data_collection import settings
from data_collection.crawling.polite_fetcher import Fetcher, RateLimiter

BASE = "https://www.bahria.edu.pk"


def make_fetcher(handler, monkeypatch, rps=1.0) -> Fetcher:
    monkeypatch.setenv("BU_BOT_CONTACT", "test@example.com")
    monkeypatch.setattr(settings, "BACKOFF_BASE_S", 0.01)
    f = Fetcher(None, RateLimiter(None, rps=rps))
    f.client = httpx.AsyncClient(transport=httpx.MockTransport(handler), headers=f.client.headers,
                                 follow_redirects=False)
    return f


def test_user_agent_and_redirect_hops(monkeypatch):
    seen = []

    def handler(req: httpx.Request):
        seen.append(req.headers["user-agent"])
        if "RedirectToPageTemplate" in str(req.url):
            return httpx.Response(302, headers={"location": "/page/PageTemplate4?pageContentId=5546&websiteId=1"})
        return httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html></html>")

    f = make_fetcher(handler, monkeypatch, rps=100)
    r = asyncio.run(f.fetch(f"{BASE}/page/RedirectToPageTemplate?pageContentId=8895&websiteId=1"))
    assert r.ok and r.final_url.endswith("pageContentId=5546&websiteId=1")
    assert [h["status"] for h in r.hops] == [302, 200]
    assert seen[0] == "BU-InfoBot/1.0 (+contact: test@example.com)"


def test_redirect_to_blocked_host_is_refused(monkeypatch):
    def handler(req):
        return httpx.Response(302, headers={"location": "https://cms.bahria.edu.pk/Logins/Student"})
    f = make_fetcher(handler, monkeypatch, rps=100)
    r = asyncio.run(f.fetch(f"{BASE}/x"))
    assert not r.ok and r.error.startswith("redirect_refused:blocked_host")


def test_503_is_retried(monkeypatch):
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] < 3 else httpx.Response(200, content=b"ok")
    f = make_fetcher(handler, monkeypatch, rps=100)
    r = asyncio.run(f.fetch(f"{BASE}/x"))
    assert r.ok and calls["n"] == 3


def test_over_50mb_skipped(monkeypatch):
    def handler(req):
        return httpx.Response(200, headers={"content-length": str(60 * 1024 * 1024)}, content=b"x")
    f = make_fetcher(handler, monkeypatch, rps=100)
    r = asyncio.run(f.fetch(f"{BASE}/big.pdf"))
    assert r.skipped and "over_50mb" in r.skipped


def test_one_request_per_second_and_two_at_once(monkeypatch):
    starts, active, peak = [], [0], [0]

    async def handler(req):
        starts.append(time.monotonic())
        active[0] += 1
        peak[0] = max(peak[0], active[0])
        await asyncio.sleep(1.5)
        active[0] -= 1
        return httpx.Response(200, content=b"ok")

    async def go():
        f = make_fetcher(handler, monkeypatch, rps=1.0)
        await asyncio.gather(*(f.fetch(f"{BASE}/p{i}") for i in range(4)))

    asyncio.run(go())
    gaps = [b - a for a, b in zip(starts, starts[1:])]
    assert all(g >= 0.95 for g in gaps), gaps
    assert peak[0] <= 2
