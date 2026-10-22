"""The `Store` interface for a crawl run: PostgreSQL + MinIO + Redis.

`process_url` talks to this exactly as the quality test talks to `LocalStore`. Differences:
- a raw file is held in memory ("pending:<sha256>") until the crawl commits its page; only then
  are the title and version known, which the readable MinIO path needs. A pii_blocked file is
  dropped instead, so it never reaches MinIO.
- the fetch index only covers this run: a URL is downloaded at most once per run (e.g. an image
  shown on many pages), and every run downloads pages afresh to detect changes.
- versions are read from `page_version`; `save_version` hands its record to the crawl, which
  writes the page, its version and its facts in one transaction.
"""
from __future__ import annotations

import hashlib
from typing import Any, Optional

from ingestion import settings

from database.storage.minio_file_store import MinioFileStore
from database.storage.postgres_database import PostgresDatabase
from database.storage.redis_queue import RedisState


class ProductionStore:
    def __init__(self, db: PostgresDatabase, files: MinioFileStore, state: RedisState):
        self.db, self.files, self.state = db, files, state
        self.pending_raw: dict[str, bytes] = {}
        self.fetches: dict[str, dict] = {}
        self.pending_versions: dict[str, dict] = {}
        self._critical: Optional[dict[str, dict]] = None
        self._block_pages: Optional[set[str]] = None
        self._pending_number = 0

    # raw files -------------------------------------------------------------------------------
    def put_raw(self, key: str, data: bytes, ext: str) -> str:
        self._pending_number += 1                   # unique per call: two URLs may have the same bytes
        loc = f"pending:{self._pending_number}:{hashlib.sha256(data).hexdigest()[:16]}{ext}"
        self.pending_raw[loc] = data
        return loc

    def get_raw(self, location: str) -> bytes:
        if location.startswith("pending:"):
            return self.pending_raw[location]
        return self.files.get(location)

    def upload(self, location: Optional[str], path: str, content_type: str) -> Optional[str]:
        """Pending raw file -> MinIO at its readable path. Returns the s3:// location."""
        if not location or not location.startswith("pending:"):
            return location
        data = self.pending_raw.pop(location, None)
        if data is None:
            return None
        s3 = self.files.put(path, data, content_type or "application/octet-stream")
        for rec in self.fetches.values():
            if rec.get("raw_location") == location:
                rec["raw_location"] = s3
        return s3

    def upload_bytes(self, data: bytes, path: str, content_type: str) -> str:
        return self.files.put(path, data, content_type)

    def drop(self, location: Optional[str]) -> None:
        """Forget a pending raw file without storing it (pii_blocked: never kept in MinIO)."""
        if location and location.startswith("pending:"):
            self.pending_raw.pop(location, None)
            for rec in self.fetches.values():
                if rec.get("raw_location") == location:
                    rec["raw_location"] = None

    # fetch index (this run only) ------------------------------------------------------------------
    def lookup_fetch(self, url: str) -> Optional[dict]:
        return self.fetches.get(url)

    def save_fetch(self, url: str, record: dict) -> None:
        self.fetches[url] = record

    # versions -------------------------------------------------------------------------------------
    def previous_version(self, key: str) -> Optional[dict]:
        return self.db.latest_version_record(key)

    def save_version(self, key: str, record: dict) -> None:
        self.pending_versions[key] = record

    def take_version_record(self, key: str) -> Optional[dict]:
        return self.pending_versions.pop(key, None)

    def all_latest_versions(self) -> dict[str, dict]:
        """Validation only compares critical pages (duplicate-term check), so only those are read."""
        if self._critical is None:
            self._critical = self.db.latest_records_of_types(settings.CRITICAL_PAGE_TYPES)
        return self._critical

    def note_saved_version(self, key: str, page_type: Optional[str], record: dict) -> None:
        if page_type in settings.CRITICAL_PAGE_TYPES:
            self.all_latest_versions()[key] = record

    # repetition index -----------------------------------------------------------------------------
    def record_blocks(self, key: str, block_hashes: list[str]) -> None:
        self.db.record_blocks(key, block_hashes)
        if self._block_pages is None:
            self._block_pages = self.db.block_pages()
        self._block_pages.add(key)

    def block_page_counts(self, block_hashes: list[str]) -> tuple[dict[str, int], int]:
        if self._block_pages is None:
            self._block_pages = self.db.block_pages()
        counts = self.db.block_page_counts(block_hashes)
        return {h: counts.get(h, 0) for h in block_hashes}, len(self._block_pages)

    # small state and the shared speed limiter -------------------------------------------------------
    def get_state(self, name: str, default: Any = None) -> Any:
        return self.state.get(name, default)

    def set_state(self, name: str, value: Any) -> None:
        self.state.set(name, value)

    def reserve_request_slot(self, interval: float) -> float:
        return self.state.reserve_request_slot(interval)
