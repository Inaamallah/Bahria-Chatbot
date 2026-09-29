"""A1 polite fetcher (guide §6.4): httpx for normal pages, Playwright for JS pages.

- only www.bahria.edu.pk and int.bahria.edu.pk; blocked hosts/paths refused,
  including on every redirect hop
- at most 1 request per second in total and 2 at the same time; the time of
  the last request is persisted so back-to-back runs stay under the limit too
- 429 / 503 / timeouts retried with a growing delay
- files over 50 MB and video/audio skipped
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Optional
from urllib.parse import urljoin, urlsplit

import httpx

from .. import settings


def url_refusal(url: str) -> Optional[str]:
    """Why this URL must not be fetched, or None if it is allowed."""
    try:
        p = urlsplit(url)
    except ValueError:
        return "invalid_url"
    if p.scheme not in ("http", "https"):
        return f"scheme_not_allowed:{p.scheme}"
    host = (p.hostname or "").lower()
    if settings.BLOCKED_HOST_RE.search(host):
        return f"blocked_host:{host}"
    if host not in settings.ALLOWED_HOSTS:
        return f"host_not_allowed:{host}"
    if settings.BLOCKED_PATH_RE.search(p.path):
        return f"blocked_path:{p.path}"
    if settings.MEDIA_EXT_RE.search(p.path):
        return "video_or_audio_skipped"
    return None


class RateLimiter:
    """1 request/second in total, at most N in flight. Shared by every worker."""

    def __init__(self, store=None, rps: float = settings.REQUESTS_PER_SECOND,
                 concurrency: int = settings.MAX_CONCURRENCY):
        self.interval = 1.0 / rps
        self.sem = asyncio.Semaphore(concurrency)
        self.lock = asyncio.Lock()
        self.store = store
        last = (store.get_state("last_request_at", 0.0) if store else 0.0) or 0.0
        self.next_at = max(time.time(), float(last) + self.interval)
        self.count = 0

    async def _wait_turn(self) -> None:
        async with self.lock:
            now = time.time()
            if now < self.next_at:
                await asyncio.sleep(self.next_at - now)
            start = time.time()
            self.next_at = start + self.interval
            self.count += 1
            if self.store:
                self.store.set_state("last_request_at", start)

    class _Slot:
        def __init__(self, lim: "RateLimiter"):
            self.lim = lim

        async def __aenter__(self):
            await self.lim.sem.acquire()
            try:
                await self.lim._wait_turn()
            except BaseException:
                self.lim.sem.release()
                raise

        async def __aexit__(self, *exc):
            self.lim.sem.release()

    def slot(self) -> "RateLimiter._Slot":
        return RateLimiter._Slot(self)


@dataclass
class FetchResult:
    requested_url: str
    final_url: Optional[str] = None
    status: Optional[int] = None
    hops: list[dict] = field(default_factory=list)
    content_type: Optional[str] = None
    body: Optional[bytes] = None
    fetched_at: Optional[str] = None
    error: Optional[str] = None
    skipped: Optional[str] = None
    attempts: int = 0
    from_cache: bool = False
    raw_location: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.body is not None and self.error is None and self.skipped is None

    def record(self) -> dict:
        d = asdict(self)
        d.pop("body")
        return d


def sniff_content_type(header_ct: Optional[str], body: bytes, url: str) -> str:
    ct = (header_ct or "").split(";")[0].strip().lower()
    head = body[:16]
    if head.startswith(b"%PDF"):
        return "application/pdf"
    if head.startswith(b"\x89PNG"):
        return "image/png"
    if head[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if head[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    if ct:
        return ct
    path = urlsplit(url).path.lower()
    if path.endswith(".pdf"):
        return "application/pdf"
    return "text/html"


def now_pkt() -> str:
    return datetime.now(settings.TZ).isoformat(timespec="seconds")


class Fetcher:
    def __init__(self, store=None, limiter: Optional[RateLimiter] = None):
        self.limiter = limiter or RateLimiter(store)
        self.ua = settings.user_agent()
        self.client = httpx.AsyncClient(
            headers={"User-Agent": self.ua, "Accept-Language": "en,ur;q=0.8"},
            timeout=settings.REQUEST_TIMEOUT_S,
            follow_redirects=False,
        )
        self.failures = 0
        self.fetches = 0

    async def aclose(self) -> None:
        await self.client.aclose()

    @property
    def failure_ratio(self) -> float:
        return self.failures / self.fetches if self.fetches else 0.0

    async def _one_request(self, url: str) -> tuple[Optional[httpx.Response], Optional[bytes], Optional[str], int]:
        """One GET with retries. Returns (response, body, error_or_skip, attempts)."""
        attempt = 0
        while True:
            attempt += 1
            try:
                async with self.limiter.slot():
                    async with self.client.stream("GET", url) as resp:
                        if resp.status_code in (429, 503) and attempt <= settings.MAX_RETRIES:
                            retry_after = resp.headers.get("retry-after", "")
                            delay = float(retry_after) if retry_after.isdigit() else settings.BACKOFF_BASE_S * 2 ** (attempt - 1)
                            await resp.aclose()
                            await asyncio.sleep(min(delay, 60))
                            continue
                        if resp.is_redirect:
                            return resp, None, None, attempt
                        ct = resp.headers.get("content-type", "").lower()
                        if ct.startswith(("video/", "audio/")):
                            return resp, None, "skipped:video_or_audio", attempt
                        clen = resp.headers.get("content-length")
                        if clen and clen.isdigit() and int(clen) > settings.MAX_BYTES:
                            return resp, None, f"skipped:over_50mb ({int(clen)} bytes)", attempt
                        buf = bytearray()
                        async for chunk in resp.aiter_bytes():
                            buf.extend(chunk)
                            if len(buf) > settings.MAX_BYTES:
                                return resp, None, "skipped:over_50mb", attempt
                        return resp, bytes(buf), None, attempt
            except (httpx.TimeoutException, httpx.TransportError) as e:
                if attempt <= settings.MAX_RETRIES:
                    await asyncio.sleep(settings.BACKOFF_BASE_S * 2 ** (attempt - 1))
                    continue
                return None, None, f"error:{type(e).__name__}", attempt

    async def fetch(self, url: str) -> FetchResult:
        res = FetchResult(requested_url=url)
        reason = url_refusal(url)
        if reason:
            res.skipped = f"refused:{reason}"
            return res
        self.fetches += 1
        current = url
        for _ in range(settings.MAX_REDIRECTS + 1):
            resp, body, problem, attempts = await self._one_request(current)
            res.attempts += attempts
            if resp is None:
                res.error = problem
                res.hops.append({"url": current, "status": None, "error": problem})
                self.failures += 1
                return res
            hop = {"url": current, "status": resp.status_code}
            if resp.is_redirect:
                nxt = urljoin(current, resp.headers.get("location", ""))
                hop["location"] = nxt
                res.hops.append(hop)
                why = url_refusal(nxt)
                if why:
                    res.error = f"redirect_refused:{why}"
                    res.final_url = nxt
                    self.failures += 1
                    return res
                current = nxt
                continue
            res.hops.append(hop)
            res.final_url = current
            res.status = resp.status_code
            res.fetched_at = now_pkt()
            if problem and problem.startswith("skipped:"):
                res.skipped = problem[len("skipped:"):]
                return res
            if resp.status_code >= 400:
                res.error = f"http_{resp.status_code}"
                self.failures += 1
                return res
            res.body = body
            res.content_type = sniff_content_type(resp.headers.get("content-type"), body or b"", current)
            return res
        res.error = "too_many_redirects"
        self.failures += 1
        return res


# --- Playwright (pages that load content with JavaScript) -------------------

async def render_with_playwright(url: str, limiter: RateLimiter, ua: str) -> tuple[Optional[str], Optional[str]]:
    """Render `url` in headless Chromium. Returns (html, problem).

    Every request the browser makes goes through the same rate limiter; images,
    fonts and media are not loaded, and other hosts are refused.
    """
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        return None, "not tested: playwright missing (pip install playwright)"
    try:
        async with async_playwright() as p:
            try:
                browser = await p.chromium.launch()
            except Exception as e:  # noqa: BLE001
                if "Executable doesn't exist" in str(e) or "playwright install" in str(e):
                    return None, "not tested: Playwright Chromium missing (python -m playwright install chromium)"
                return None, f"playwright_launch_failed: {e}"
            ctx = await browser.new_context(user_agent=ua)
            page = await ctx.new_page()

            async def route(r):
                req = r.request
                if req.resource_type in ("image", "media", "font") or url_refusal(req.url):
                    await r.abort()
                    return
                async with limiter.slot():
                    await r.continue_()

            await page.route("**/*", route)
            await page.goto(url, wait_until="networkidle", timeout=60_000)
            html = await page.content()
            await browser.close()
            return html, None
    except Exception as e:  # noqa: BLE001
        return None, f"playwright_failed: {type(e).__name__}: {e}"
