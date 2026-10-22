"""A fetcher that answers from the files already saved in MinIO: no request leaves the machine.

Used to read stored pages again after an extraction rule changed (command `reread`). `fetch(url)`
returns the page's latest saved file with the address, content type and fetch time it was first
downloaded with. A page that was rendered in the browser is answered with its rendered HTML, which
is what its extraction used. A URL that is not in storage (for example an image that was never
downloaded) is answered with the error `not_in_storage`.
"""
from __future__ import annotations

from ingestion import settings
from ingestion.crawl.page_keys import normalise_url
from ingestion.crawl.polite_fetcher import FetchResult


class _NoLimit:
    def slow_down(self, factor: float) -> None:
        pass


class StoredPageFetcher:
    ua = "BU-InfoBot (reading stored pages; no requests)"

    def __init__(self, db, files):
        self.db, self.files = db, files
        self.limiter = _NoLimit()

    async def fetch(self, url: str) -> FetchResult:
        key = self.db.page_key_for_url(normalise_url(url) or url)
        row = self.db.one(
            "SELECT final_url, content_type, fetched_at, redirect_hops, raw_location, rendered_location "
            "FROM page_version WHERE page_key = %s AND is_latest", (key,)) if key else None
        location = row and (row["rendered_location"] or row["raw_location"])
        if not location:
            return FetchResult(requested_url=url, error="not_in_storage")
        when = row["fetched_at"].astimezone(settings.TZ).isoformat(timespec="seconds") if row["fetched_at"] else None
        final = row["final_url"] or url
        return FetchResult(requested_url=url, final_url=final, status=200,
                           hops=row["redirect_hops"] or [{"url": final, "status": 200}],
                           content_type=row["content_type"], body=self.files.get(location), fetched_at=when)

    async def head_size(self, url: str):
        return None, None, None

    async def aclose(self) -> None:
        pass
