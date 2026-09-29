"""In-memory stand-ins for PostgreSQL, MinIO and Redis, so the crawl can be tested offline.

They implement only what the crawl uses, with the same meaning as storage/postgres_database.py
(e.g. `fetched_urls` = URLs in the request log, `followed_links` = links decided `follow`).
"""
from __future__ import annotations

import itertools
import time
from typing import Any, Optional


class MemoryDatabase:
    def __init__(self):
        self.runs: dict[int, dict] = {}
        self.pages: dict[str, dict] = {}
        self.urls: dict[str, str] = {}
        self.url_rows: dict[str, tuple] = {}
        self.versions: dict[str, list[dict]] = {}
        self.facts: dict[str, list[dict]] = {}
        self.links: dict[tuple, dict] = {}
        self.requests: list[dict] = []
        self.alerts: list[dict] = []
        self.blocks: set[tuple] = set()
        self.programmes: dict[str, int] = {}
        self._ids = itertools.count(1)

    # runs
    def create_run(self, lane, options, max_pages):
        rid = next(self._ids)
        self.runs[rid] = {"id": rid, "lane": lane, "status": "running", "options": options, "max_pages": max_pages,
                          "stop_reason": None, "complete_sweep": False, "ended_at": None,
                          **{k: 0 for k in ("pages_fetched", "pages_new", "pages_changed", "pages_unchanged",
                                            "pages_failed", "pages_skipped", "requests_made", "bytes_downloaded")}}
        return rid

    def resumable_run(self):
        runs = [r for r in self.runs.values() if r["lane"] == "full-sweep" and r["status"] in ("running", "paused", "stopped")]
        return dict(runs[-1]) if runs else None

    def get_run(self, rid):
        return self.runs.get(rid)

    def update_run(self, rid, **fields):
        self.runs[rid].update(fields)

    # requests
    def log_requests(self, rid, rows):
        self.requests += [{**r, "run": rid} for r in rows]

    def fetched_urls(self, rid):
        return sorted({r["url"] for r in self.requests if r["run"] == rid and r.get("method") == "http"})

    def followed_links(self, rid):
        out = []
        for l in self.links.values():
            if l["last_seen_in_sweep"] == rid and l["decision"] == "follow":
                out.append({"to_url": l["to_url"], "from_page_key": l["from_page_key"], "anchor_text": l["anchor"],
                            "location": l["location"], "source_tag": l["source_tag"],
                            "from_depth": self.pages[l["from_page_key"]]["depth"], "from_url": None})
        return out

    def done_keys(self, rid):
        return {k for k, p in self.pages.items() if p["last_seen_in_sweep"] == rid}

    # store support
    def latest_version_record(self, key):
        v = (self.versions.get(key) or [None])[-1]
        return {**(v["version_record"] or {}), "version": v["version"], "content_hash": v["content_hash"]} if v else None

    def latest_records_of_types(self, types):
        return {k: self.latest_version_record(k) for k, vs in self.versions.items() if vs and vs[-1].get("page_type") in types}

    def record_blocks(self, key, hashes):
        self.blocks |= {(h, key) for h in hashes}

    def block_page_counts(self, hashes):
        return {h: sum(1 for b, _ in self.blocks if b == h) for h in hashes}

    def block_pages(self):
        return {k for _, k in self.blocks}

    # registry
    def page_identity(self, key):
        return self.pages.get(key)

    def page_key_for_url(self, url):
        return self.urls.get(url)

    def same_content_page(self, fp, not_key):
        return next((k for k, p in self.pages.items() if p.get("content_hash") == fp and k != not_key
                     and not p.get("duplicate_of") and not p.get("pii_blocked")), None)

    def mark_gone(self, rid, key):
        self.pages[key]["last_gone_in_sweep"] = rid

    def save_page(self, rid, rec):
        p = dict(rec["page"])
        old = self.pages.get(p["key"])
        if old:
            for k in ("website", "section", "title_slug", "depth", "found_from_key", "found_via_url", "found_via_source"):
                p[k] = old[k]
            for k in ("title", "page_type", "content_hash", "latest_version"):
                if p.get(k) is None:
                    p[k] = old.get(k)
        p["last_seen_in_sweep"] = rid
        p.setdefault("status", "active")
        self.pages[p["key"]] = p
        self.add_page_urls(rid, rec.get("url_key") or p["key"], rec.get("urls", []))
        if rec.get("version"):
            for v in self.versions.get(p["key"], []):
                v["is_latest"] = False
            self.versions.setdefault(p["key"], []).append(dict(rec["version"]))
            for table, rows in (rec.get("facts") or {}).items():
                self.facts.setdefault(table, []).extend(rows)
        for l in rec.get("links") or []:
            self.links[(p["key"], l["to_url"], l["location"], l["source_tag"])] = {
                **l, "from_page_key": p["key"], "last_seen_in_sweep": rid}

    def add_page_urls(self, rid, key, urls):
        assert key in self.pages, f"page_url for {key} before the page exists (PostgreSQL's foreign key)"
        for u, how in urls:
            self.urls[u] = key
            self.url_rows[u] = (key, how, rid)

    def reached_urls(self, rid):
        return {u: k for u, (k, how, r) in self.url_rows.items() if r == rid and how in ("final", "redirect")}

    def resolve_link_targets(self):
        pass

    def upsert_aliases(self, rows):
        pass

    def programme_id(self, title, level=None, duration_years=None, create=True):
        norm = " ".join(title.lower().split())
        if norm not in self.programmes and create:
            self.programmes[norm] = len(self.programmes) + 1
        return self.programmes.get(norm)

    def add_alert(self, rid, kind, message, severity="warning", page_key=None, url=None, details=None):
        self.alerts.append({"run": rid, "kind": kind, "message": message, "severity": severity})

    def pages_not_seen(self, rid):
        return []

    def apply_sweep_status(self, rid):
        return {"removed": [], "orphan": [], "active_again": []}


class MemoryFiles:
    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def put(self, path, data, content_type="application/octet-stream"):
        self.objects[path] = data
        return f"s3://test/{path}"

    def get(self, location):
        return self.objects[location[len("s3://test/"):]]


class MemoryState:
    def __init__(self):
        self.values: dict[str, Any] = {}

    def reserve_request_slot(self, interval: float) -> float:
        return time.time()

    def get(self, name, default=None):
        return self.values.get(name, default)

    def set(self, name, value):
        self.values[name] = value


def site_page(title: str, links: list[str], text: Optional[str] = None) -> bytes:
    """A standard BU-layout page (header, main box, footer) with the given links in the main box."""
    main = f"<h1>{title}</h1><p>{text or ('This is the page about ' + title + '. ') * 6}</p>" + \
        "".join(f"<p><a href='{u}'>link {i}</a></p>" for i, u in enumerate(links))
    return (f"<html><body><div class='contentpage'><a href='/home/index'>Home</a></div>"
            f"<div class='container-fluid'>{main}</div>"
            f"<div class='content_container'><p>Shangrila Road, Islamabad</p></div></body></html>").encode()
