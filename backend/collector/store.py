"""Storage behind one small interface.

At full scale raw files go to MinIO/S3 and rows to PostgreSQL; for now
`LocalStore` keeps everything under a local folder. Pipeline code only talks to
`Store`, so swapping in a PostgreSQL/S3 store later does not change it.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Optional, Protocol

from .canonical import safe_name


class Store(Protocol):
    # raw snapshots ------------------------------------------------------
    def put_raw(self, key: str, data: bytes, ext: str) -> str: ...
    def get_raw(self, location: str) -> bytes: ...
    # fetch index: requested url -> last fetch record (final url, hops, raw location)
    def lookup_fetch(self, url: str) -> Optional[dict]: ...
    def save_fetch(self, url: str, record: dict) -> None: ...
    # page versions (the `page` / `page_version` tables later)
    def previous_version(self, key: str) -> Optional[dict]: ...
    def save_version(self, key: str, record: dict) -> None: ...
    def all_latest_versions(self) -> dict[str, dict]: ...
    # repetition check: which pages a small text block was seen on
    def record_blocks(self, key: str, block_hashes: list[str]) -> None: ...
    def block_page_counts(self, block_hashes: list[str]) -> tuple[dict[str, int], int]: ...
    # small persistent state (e.g. time of the last request, for politeness)
    def get_state(self, name: str, default: Any = None) -> Any: ...
    def set_state(self, name: str, value: Any) -> None: ...


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


class LocalStore:
    """Everything under `<root>/_store/`."""

    def __init__(self, root: str | Path = "out"):
        self.root = Path(root) / "_store"
        self.root.mkdir(parents=True, exist_ok=True)

    # raw ----------------------------------------------------------------
    def put_raw(self, key: str, data: bytes, ext: str) -> str:
        digest = hashlib.sha256(data).hexdigest()[:16]
        rel = Path("raw") / safe_name(key) / f"{digest}{ext}"
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            p.write_bytes(data)
        return "local://" + rel.as_posix()

    def get_raw(self, location: str) -> bytes:
        assert location.startswith("local://"), location
        return (self.root / location[len("local://"):]).read_bytes()

    def raw_path(self, location: str) -> Path:
        return self.root / location[len("local://"):]

    # fetch index ------------------------------------------------------
    def _fetch_index(self) -> dict:
        return _read_json(self.root / "fetch_index.json", {})

    def lookup_fetch(self, url: str) -> Optional[dict]:
        return self._fetch_index().get(url)

    def save_fetch(self, url: str, record: dict) -> None:
        idx = self._fetch_index()
        idx[url] = record
        _write_json(self.root / "fetch_index.json", idx)

    # versions -----------------------------------------------------------
    def _versions_path(self, key: str) -> Path:
        return self.root / "pages" / f"{safe_name(key)}.json"

    def previous_version(self, key: str) -> Optional[dict]:
        hist = _read_json(self._versions_path(key), [])
        return hist[-1] if hist else None

    def save_version(self, key: str, record: dict) -> None:
        p = self._versions_path(key)
        hist = _read_json(p, [])
        if hist and hist[-1].get("content_hash") == record.get("content_hash"):
            hist[-1] = {**hist[-1], **record, "version": hist[-1]["version"]}
        else:
            record = {**record, "version": (hist[-1]["version"] + 1) if hist else 1}
            hist.append(record)
        _write_json(p, hist)

    def all_latest_versions(self) -> dict[str, dict]:
        out = {}
        for p in (self.root / "pages").glob("*.json"):
            hist = _read_json(p, [])
            if hist:
                out[hist[-1]["canonical_key"]] = hist[-1]
        return out

    # repetition index ---------------------------------------------------
    def record_blocks(self, key: str, block_hashes: list[str]) -> None:
        idx = _read_json(self.root / "block_index.json", {"pages": [], "blocks": {}})
        if key not in idx["pages"]:
            idx["pages"].append(key)
        for h in set(block_hashes):
            pages = idx["blocks"].setdefault(h, [])
            if key not in pages:
                pages.append(key)
        _write_json(self.root / "block_index.json", idx)

    def block_page_counts(self, block_hashes: list[str]) -> tuple[dict[str, int], int]:
        idx = _read_json(self.root / "block_index.json", {"pages": [], "blocks": {}})
        return {h: len(idx["blocks"].get(h, [])) for h in block_hashes}, len(idx["pages"])

    # state --------------------------------------------------------------
    def get_state(self, name: str, default: Any = None) -> Any:
        return _read_json(self.root / "state.json", {}).get(name, default)

    def set_state(self, name: str, value: Any) -> None:
        st = _read_json(self.root / "state.json", {})
        st[name] = value
        _write_json(self.root / "state.json", st)
