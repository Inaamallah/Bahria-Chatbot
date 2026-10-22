"""PostgreSQL: the page registry, versions, facts, links, runs, the request log and alerts.

Every write of one page (page row, its URLs, the new version, its facts and its links) happens in
one transaction, so a crash never leaves half a page. Table definitions are in
database/migrations/versions/.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from database.storage.connection_settings import store_settings

# columns each fact table accepts (the migration defines them); guards the generated INSERTs
FACT_TABLE_COLUMNS = {
    "fee_row": ["programme_label_raw", "programme", "programme_id", "section", "campus_codes", "campus_label_raw",
                "duration_years", "per_credit_hour", "first_sem_credit_hours", "first_sem_tuition",
                "misc_per_semester", "total_per_semester", "terms", "term_status", "raw", "footnotes"],
    "allied_charge": ["fee_head", "amount", "amount_raw", "extra", "split_from_multiline", "terms"],
    "calendar_event": ["kind", "campus", "campus_label_raw", "section", "programme", "term", "activity", "dates",
                       "first_date", "last_date", "date_kind", "date_status", "qualifier", "year_known",
                       "weekday_raw", "day_raw", "weekday_check", "raw_text", "timing", "caption_raw", "extra"],
    "offering": ["programme_id", "programme_label_raw", "campus", "campus_label_raw", "department", "roadmap_id",
                 "duration_years", "credit_hours", "detail_url"],
    "eligibility_rule": ["programme_id", "programme_label_raw", "qualification", "minimum_percent", "note"],
    "faculty_member": ["name", "normalised_name", "designation", "department", "campus", "campus_label_raw",
                       "profile_url"],
    "contact": ["office", "campus", "campus_label_raw", "phone", "email", "address"],
}
FACT_COMMON = ["page_key", "page_version", "fact_number", "table_block", "row_index", "flags",
               "validation_outcome", "validation_reasons", "validation_info"]
JSONB_COLUMNS = {"raw", "footnotes", "extra", "options", "details", "redirect_hops", "classification",
                 "extracted_document", "parse_summary", "validation", "javascript", "embedded_images",
                 "version_record"}
PAGE_VERSION_COLUMNS = [
    "page_key", "version", "is_latest", "crawl_run_id", "fetched_at", "requested_url", "final_url",
    "redirect_hops", "content_type", "content_hash", "raw_location", "raw_sha256", "raw_bytes",
    "rendered_location", "ocr_pdf_location", "extraction_method", "text_source", "ocr", "language", "title",
    "page_type", "classification", "extracted_document", "warnings", "parse_summary", "parser_note",
    "validation", "validation_outcome", "javascript", "embedded_images", "not_tested", "removed_report_md",
    "version_record"]
RUN_COLUMNS = {"status", "stop_reason", "complete_sweep", "ended_at", "options", "pages_fetched", "pages_new",
               "pages_changed", "pages_unchanged", "pages_failed", "pages_skipped", "requests_made",
               "bytes_downloaded", "max_pages"}


def _adapt(column: str, value: Any) -> Any:
    if column in JSONB_COLUMNS and value is not None:
        return Jsonb(value)
    return value


class PostgresDatabase:
    def __init__(self, dsn: Optional[str] = None):
        self.conn = psycopg.connect(dsn or store_settings().postgres_dsn, autocommit=True, row_factory=dict_row)

    def close(self) -> None:
        self.conn.close()

    def q(self, sql: str, params: Any = None) -> list[dict]:
        cur = self.conn.execute(sql, params)
        return cur.fetchall() if cur.description else []

    def one(self, sql: str, params: Any = None) -> Optional[dict]:
        rows = self.q(sql, params)
        return rows[0] if rows else None

    # --- runs ------------------------------------------------------------------------------

    def create_run(self, lane: str, options: dict, max_pages: Optional[int]) -> int:
        return self.one("INSERT INTO crawl_run (lane, options, max_pages) VALUES (%s, %s, %s) RETURNING id",
                        (lane, Jsonb(options), max_pages))["id"]

    def resumable_run(self) -> Optional[dict]:
        return self.one("SELECT * FROM crawl_run WHERE lane = 'full-sweep' AND status IN ('running', 'paused', 'stopped') "
                        "ORDER BY id DESC LIMIT 1")

    def get_run(self, run_id: int) -> Optional[dict]:
        return self.one("SELECT * FROM crawl_run WHERE id = %s", (run_id,))

    def update_run(self, run_id: int, **fields: Any) -> None:
        bad = set(fields) - RUN_COLUMNS
        assert not bad, bad
        if not fields:
            return
        sets = ", ".join(f"{k} = %s" for k in fields)
        self.q(f"UPDATE crawl_run SET {sets} WHERE id = %s", [_adapt(k, v) for k, v in fields.items()] + [run_id])

    # --- request log -----------------------------------------------------------------------

    def log_requests(self, run_id: Optional[int], rows: list[dict]) -> None:
        if not rows:
            return
        with self.conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO fetch_log (crawl_run_id, url, method, status_code, bytes, elapsed_ms, error, attempt, "
                "content_type, fetched_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, COALESCE(%s, now()))",
                [(run_id, r["url"][:2000], r.get("method", "http"), r.get("status_code"), r.get("bytes"),
                  r.get("elapsed_ms"), r.get("error"), r.get("attempt"), (r.get("content_type") or "")[:200] or None,
                  r.get("at")) for r in rows])

    def fetched_urls(self, run_id: int) -> list[str]:
        return [r["url"] for r in self.q("SELECT DISTINCT url FROM fetch_log WHERE crawl_run_id = %s AND method = 'http'",
                                         (run_id,))]

    # --- queue rebuild (Redis lost) -------------------------------------------------------------

    def followed_links(self, run_id: int) -> list[dict]:
        return self.q(
            "SELECT l.to_url, l.from_page_key, l.anchor_text, l.location, l.source_tag, p.depth AS from_depth, "
            "       fu.url AS from_url "
            "FROM link l JOIN page p ON p.key = l.from_page_key "
            "LEFT JOIN LATERAL (SELECT final_url AS url FROM page_version v WHERE v.page_key = p.key AND v.is_latest) fu ON true "
            "WHERE l.last_seen_in_sweep = %s AND l.decision = 'follow' ORDER BY l.id", (run_id,))

    def reached_urls(self, run_id: int) -> dict[str, str]:
        """URLs this run passed through as redirect hops or final URLs -> their page key."""
        return {r["url"]: r["page_key"] for r in self.q(
            "SELECT url, page_key FROM page_url WHERE last_seen_in_sweep = %s AND how IN ('final', 'redirect')", (run_id,))}

    def done_keys(self, run_id: int) -> set[str]:
        return {r["key"] for r in self.q("SELECT key FROM page WHERE last_seen_in_sweep = %s", (run_id,))}

    # --- what the pipeline reads back (Store interface) ---------------------------------------

    def latest_version_record(self, key: str) -> Optional[dict]:
        row = self.one("SELECT version, content_hash, version_record, "
                       "  coalesce((extracted_document->>'pii_blocked')::boolean, false) AS title_and_link_only "
                       "FROM page_version WHERE page_key = %s AND is_latest", (key,))
        if not row:
            return None
        return {**(row["version_record"] or {}), "version": row["version"], "content_hash": row["content_hash"],
                "title_and_link_only": row["title_and_link_only"]}

    def latest_records_of_types(self, page_types: Iterable[str]) -> dict[str, dict]:
        rows = self.q("SELECT page_key, version, content_hash, version_record FROM page_version "
                      "WHERE is_latest AND page_type = ANY(%s)", (list(page_types),))
        return {r["page_key"]: {**(r["version_record"] or {}), "version": r["version"],
                                "content_hash": r["content_hash"]} for r in rows}

    def record_blocks(self, key: str, hashes: list[str]) -> None:
        if not hashes:
            return
        with self.conn.cursor() as cur:
            cur.executemany("INSERT INTO block_repetition (block_hash, page_key) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                            [(h, key) for h in set(hashes)])

    def block_page_counts(self, hashes: list[str]) -> dict[str, int]:
        if not hashes:
            return {}
        rows = self.q("SELECT block_hash, count(*) AS n FROM block_repetition WHERE block_hash = ANY(%s) GROUP BY block_hash",
                      (list(set(hashes)),))
        return {r["block_hash"]: r["n"] for r in rows}

    def block_pages(self) -> set[str]:
        return {r["page_key"] for r in self.q("SELECT DISTINCT page_key FROM block_repetition")}

    # --- page registry ------------------------------------------------------------------------

    def page_identity(self, key: str) -> Optional[dict]:
        return self.one("SELECT key, website, section, title_slug, status, depth, latest_version, content_hash, "
                        "duplicate_of FROM page WHERE key = %s", (key,))

    def page_key_for_url(self, url: str) -> Optional[str]:
        row = self.one("SELECT page_key FROM page_url WHERE url = %s", (url,))
        return row["page_key"] if row else None

    def same_content_page(self, content_hash: str, not_key: str) -> Optional[str]:
        row = self.one("SELECT key FROM page WHERE content_hash = %s AND key <> %s AND duplicate_of IS NULL "
                       "AND pii_blocked = false ORDER BY first_seen_at, key LIMIT 1", (content_hash, not_key))
        return row["key"] if row else None

    def mark_gone(self, run_id: int, key: str) -> None:
        self.q("UPDATE page SET last_gone_in_sweep = %s WHERE key = %s", (run_id, key))

    def save_page(self, run_id: int, rec: dict) -> None:
        """One page in one transaction: page row, URLs, new version (if any), facts, links."""
        p = rec["page"]
        with self.conn.transaction():
            self.q(
                "INSERT INTO page (key, website, section, title_slug, title, page_type, fetch_outcome, audience, "
                "  needs_js, pii_blocked, content_type, size_bytes, content_hash, latest_version, duplicate_of, depth, "
                "  found_from_key, found_via_url, found_via_source, first_seen_in_run, last_checked, last_changed_at, "
                "  last_seen_in_sweep) "
                "VALUES (%(key)s, %(website)s, %(section)s, %(title_slug)s, %(title)s, %(page_type)s, %(fetch_outcome)s, "
                "  %(audience)s, %(needs_js)s, %(pii_blocked)s, %(content_type)s, %(size_bytes)s, %(content_hash)s, "
                "  %(latest_version)s, %(duplicate_of)s, %(depth)s, %(found_from_key)s, %(found_via_url)s, "
                "  %(found_via_source)s, %(run)s, %(checked_at)s, %(changed_at)s, %(run)s) "
                "ON CONFLICT (key) DO UPDATE SET "
                "  title = COALESCE(EXCLUDED.title, page.title), "
                "  page_type = COALESCE(EXCLUDED.page_type, page.page_type), "
                "  fetch_outcome = EXCLUDED.fetch_outcome, "
                "  needs_js = page.needs_js OR EXCLUDED.needs_js, "
                "  pii_blocked = EXCLUDED.pii_blocked, "
                "  content_type = EXCLUDED.content_type, size_bytes = EXCLUDED.size_bytes, "
                "  content_hash = COALESCE(EXCLUDED.content_hash, page.content_hash), "
                "  latest_version = COALESCE(EXCLUDED.latest_version, page.latest_version), "
                "  duplicate_of = EXCLUDED.duplicate_of, "
                "  depth = LEAST(page.depth, EXCLUDED.depth), "
                "  status = CASE WHEN page.status = 'removed' THEN 'active' ELSE page.status END, "
                "  last_checked = EXCLUDED.last_checked, "
                "  last_changed_at = COALESCE(EXCLUDED.last_changed_at, page.last_changed_at), "
                "  last_seen_in_sweep = EXCLUDED.last_seen_in_sweep",
                {**p, "run": run_id})
            self.add_page_urls(run_id, rec.get("url_key") or p["key"], rec.get("urls", []))
            v = rec.get("version")
            if v:
                self.q("UPDATE page_version SET is_latest = false WHERE page_key = %s AND is_latest", (p["key"],))
                cols = [c for c in PAGE_VERSION_COLUMNS if c in v]
                self.q(f"INSERT INTO page_version ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",
                       [_adapt(c, v[c]) for c in cols])
                for table, rows in (rec.get("facts") or {}).items():
                    self._insert_facts(table, rows)
            self._save_links(run_id, p["key"], rec.get("links") or [])

    def add_page_urls(self, run_id: int, key: str, urls: list[tuple[str, str]]) -> None:
        """Every URL seen for a page is an alias of its key (guide §6.4)."""
        if not urls:
            return
        with self.conn.cursor() as cur:
            cur.executemany("INSERT INTO page_url (url, page_key, how, last_seen_in_sweep) VALUES (%s, %s, %s, %s) "
                            "ON CONFLICT (url) DO UPDATE SET page_key = EXCLUDED.page_key, "
                            "  last_seen_in_sweep = EXCLUDED.last_seen_in_sweep",
                            [(u[:2000], key, how, run_id) for u, how in urls])

    def _insert_facts(self, table: str, rows: list[dict]) -> None:
        if not rows:
            return
        cols = FACT_TABLE_COLUMNS[table] + FACT_COMMON
        sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})"
        with self.conn.cursor() as cur:
            cur.executemany(sql, [[_adapt(c, r.get(c)) for c in cols] for r in rows])

    def _save_links(self, run_id: int, from_key: str, links: list[dict]) -> None:
        if not links:
            return
        with self.conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO link (from_page_key, to_url, anchor_text, location, source_tag, decision, "
                "  first_seen_in_sweep, last_seen_in_sweep) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (from_page_key, to_url, location, source_tag) DO UPDATE SET "
                "  anchor_text = EXCLUDED.anchor_text, decision = EXCLUDED.decision, "
                "  last_seen_in_sweep = EXCLUDED.last_seen_in_sweep",
                [(from_key, l["to_url"][:2000], (l.get("anchor") or "")[:500], l["location"], l["source_tag"],
                  l["decision"], run_id, run_id) for l in links])

    def resolve_link_targets(self) -> None:
        """Fill link.to_page_key from page_url (after a run)."""
        self.q("UPDATE link l SET to_page_key = u.page_key FROM page_url u "
               "WHERE u.url = l.to_url AND l.to_page_key IS DISTINCT FROM u.page_key")

    # --- aliases and programmes ----------------------------------------------------------------

    def upsert_aliases(self, rows: list[dict]) -> None:
        with self.conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO alias (kind, alias_text, target, note, confirmed, source) VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (kind, alias_text) DO UPDATE SET target = EXCLUDED.target, note = EXCLUDED.note",
                [(r["kind"], r["alias_text"], r["target"], r.get("note"), r.get("confirmed", False), r.get("source"))
                 for r in rows])
        self.q("UPDATE alias a SET programme_id = p.id FROM programme p "
               "WHERE a.kind = 'programme' AND p.title_normalised = lower(a.target) AND a.programme_id IS NULL")

    def programme_id(self, title: str, level: Optional[str] = None, duration_years: Optional[float] = None,
                     create: bool = True) -> Optional[int]:
        norm = " ".join(title.lower().split())
        row = self.one("SELECT id FROM programme WHERE title_normalised = %s", (norm,))
        if row is None and not create:
            alias = self.one("SELECT programme_id FROM alias WHERE kind = 'programme' AND lower(alias_text) = %s", (norm,))
            return alias["programme_id"] if alias else None
        if row is None:
            row = self.one("INSERT INTO programme (title, title_normalised, level, duration_years) VALUES (%s, %s, %s, %s) "
                           "ON CONFLICT (title_normalised) DO UPDATE SET title_normalised = EXCLUDED.title_normalised "
                           "RETURNING id", (" ".join(title.split()), norm, level, duration_years))
        elif level or duration_years:
            self.q("UPDATE programme SET level = COALESCE(level, %s), duration_years = COALESCE(duration_years, %s) "
                   "WHERE id = %s", (level, duration_years, row["id"]))
        return row["id"]

    # --- alerts ---------------------------------------------------------------------------------

    def add_alert(self, run_id: Optional[int], kind: str, message: str, severity: str = "warning",
                  page_key: Optional[str] = None, url: Optional[str] = None, details: Optional[dict] = None) -> None:
        self.q("INSERT INTO alert (crawl_run_id, kind, severity, page_key, url, message, details) "
               "VALUES (%s, %s, %s, %s, %s, %s, %s)",
               (run_id, kind, severity, page_key, url, message, Jsonb(details) if details is not None else None))

    # --- end of a complete sweep: page status (guide §6.4) ------------------------------------------

    def pages_not_seen(self, run_id: int) -> list[dict]:
        """Known pages this sweep has not fetched yet (checked at the end, to find removed pages)."""
        return self.q("SELECT p.key, v.final_url, v.requested_url FROM page p "
                      "JOIN page_version v ON v.page_key = p.key AND v.is_latest "
                      "WHERE p.status <> 'removed' AND p.last_seen_in_sweep IS DISTINCT FROM %s "
                      "  AND p.duplicate_of IS NULL", (run_id,))

    def apply_sweep_status(self, run_id: int) -> dict:
        """Only after a complete full sweep. removed: 404/410/redirect-home 3 sweeps in a row;
        orphan: still loads but no link to it in 2 full sweeps."""
        with self.conn.transaction():
            self.q("UPDATE page SET last_linked_in_sweep = %s WHERE key IN "
                   "(SELECT DISTINCT u.page_key FROM link l JOIN page_url u ON u.url = l.to_url "
                   " WHERE l.last_seen_in_sweep = %s AND l.from_page_key <> u.page_key)", (run_id, run_id))
            self.q("UPDATE page SET sweeps_gone = CASE WHEN last_gone_in_sweep = %s AND last_seen_in_sweep IS DISTINCT FROM %s "
                   "  THEN sweeps_gone + 1 ELSE 0 END", (run_id, run_id))
            self.q("UPDATE page SET sweeps_not_linked = CASE WHEN last_seen_in_sweep = %s AND "
                   "  last_linked_in_sweep IS DISTINCT FROM %s AND key <> 'home:index' THEN sweeps_not_linked + 1 "
                   "  WHEN last_linked_in_sweep = %s THEN 0 ELSE sweeps_not_linked END", (run_id, run_id, run_id))
            removed = self.q("UPDATE page SET status = 'removed' WHERE sweeps_gone >= 3 AND status <> 'removed' RETURNING key")
            orphan = self.q("UPDATE page SET status = 'orphan' WHERE sweeps_not_linked >= 2 AND status = 'active' RETURNING key")
            back = self.q("UPDATE page SET status = 'active' WHERE status = 'orphan' AND sweeps_not_linked = 0 RETURNING key")
        return {"removed": [r["key"] for r in removed], "orphan": [r["key"] for r in orphan],
                "active_again": [r["key"] for r in back]}

    # --- chunks (A7) -------------------------------------------------------------------------------

    def pages_to_chunk(self, keys: Optional[list[str]] = None) -> list[dict]:
        """Latest version of every page that still exists, with what chunking needs to know."""
        return self.q(
            "SELECT p.key, p.title AS page_title, p.status, p.pii_blocked, p.duplicate_of, p.last_checked, "
            "  v.version, v.page_type, v.extracted_document, v.parse_summary, v.classification, v.ocr, v.language, "
            "  v.fetched_at, v.content_hash, coalesce(v.final_url, v.requested_url, p.found_via_url) AS url, "
            "  (SELECT max(c.page_version) FROM chunk c WHERE c.page_key = p.key) AS chunked_version "
            "FROM page p JOIN page_version v ON v.page_key = p.key AND v.is_latest "
            + ("WHERE p.key = ANY(%s) " if keys else "") + "ORDER BY p.key", (keys,) if keys else None)

    def links_to_pages(self) -> dict[str, dict]:
        """What the links leading to each page say about it: {page key: {"texts": the link texts,
        most used first, "from_urls": the address of each page that links to it from its content}}.
        Menu links (header, footer) count for the text but not for where a page is linked from."""
        out: dict[str, dict] = {}
        for r in self.q(
                "SELECT l.to_page_key AS key, l.anchor_text AS text, count(*) AS n, bool_or(l.location NOT IN ('header', 'footer')) "
                "  AS in_content FROM link l WHERE l.to_page_key IS NOT NULL AND l.to_page_key <> l.from_page_key "
                "  AND l.anchor_text <> '' GROUP BY 1, 2 ORDER BY 1, in_content DESC, n DESC, length(l.anchor_text) DESC"):
            out.setdefault(r["key"], {"texts": [], "from_urls": []})["texts"].append(r["text"])
        for r in self.q(
                "SELECT DISTINCT l.to_page_key AS key, l.from_page_key, coalesce(v.final_url, v.requested_url) AS url "
                "FROM link l JOIN page_version v ON v.page_key = l.from_page_key AND v.is_latest "
                "WHERE l.to_page_key IS NOT NULL AND l.to_page_key <> l.from_page_key AND l.location NOT IN ('header', 'footer')"):
            out.setdefault(r["key"], {"texts": [], "from_urls": []})["from_urls"].append(r["url"] or "")
        return out

    def facts_for_sentences(self, page_key: str, version: int) -> list[dict]:
        """Fee and charge rows of one page version, shaped like the parser's output (`_kind`)."""
        rows = [{**r, "_kind": "fee_row"} for r in self.q(
            "SELECT * FROM fee_row WHERE page_key = %s AND page_version = %s ORDER BY fact_number", (page_key, version))]
        return rows + [{**r, "_kind": "charge_row"} for r in self.q(
            "SELECT * FROM allied_charge WHERE page_key = %s AND page_version = %s ORDER BY fact_number",
            (page_key, version))]

    def replace_chunks(self, page_key: str, version: int, chunks: list[dict]) -> None:
        """A page's chunks in one transaction: the old ones (any version) go, the new ones come in."""
        with self.conn.transaction():
            # a chunk whose text comes out the same keeps its embedding (embedding is the slow step)
            kept = {r["text"]: r for r in self.q(
                "SELECT text, embedding::text AS embedding, sparse::text AS sparse, embedded_model, embedded_at "
                "FROM chunk WHERE page_key = %s AND embedding IS NOT NULL", (page_key,))} if chunks else {}
            none = {"embedding": None, "sparse": None, "embedded_model": None, "embedded_at": None}
            self.q("DELETE FROM chunk WHERE page_key = %s", (page_key,))
            if chunks:
                with self.conn.cursor() as cur:
                    cur.executemany(
                        "INSERT INTO chunk (chunk_id, page_key, page_version, position, kind, recipe, breadcrumb, "
                        "  text, body_words, blocks, meta, embedding, sparse, embedded_model, embedded_at) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector, %s::sparsevec, %s, %s)",
                        [(c["chunk_id"], page_key, version, i, c["kind"], c["meta"]["recipe"], c["breadcrumb"],
                          c["text"], c["body_words"], c["blocks"], Jsonb(c["meta"]),
                          *(kept.get(c["text"], none)[k] for k in ("embedding", "sparse", "embedded_model", "embedded_at")))
                         for i, c in enumerate(chunks, 1)])

    def chunks_to_embed(self, model: str, limit: Optional[int] = None) -> list[dict]:
        """Chunks with no embedding from this model yet, shortest first (similar lengths batch well)."""
        return self.q("SELECT id, chunk_id, text FROM chunk WHERE embedding IS NULL OR embedded_model IS DISTINCT FROM %s "
                      "ORDER BY length(text), id" + (" LIMIT %s" if limit else ""), (model, limit) if limit else (model,))

    def save_embeddings(self, model: str, rows: list[tuple[int, str, str]]) -> None:
        """rows: (chunk row id, dense vector as '[…]', word weights as '{piece:weight,…}/250002')."""
        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.executemany("UPDATE chunk SET embedding = %s::vector, sparse = %s::sparsevec, embedded_model = %s, "
                            "embedded_at = now() WHERE id = %s", [(dense, sparse, model, row_id) for row_id, dense, sparse in rows])

    def embedding_counts(self, model: str) -> dict:
        return self.one("SELECT count(*) AS chunks, count(*) FILTER (WHERE embedding IS NOT NULL AND embedded_model = %s) AS done "
                        "FROM chunk", (model,))

    # --- counts ---------------------------------------------------------------------------------

    def table_counts(self) -> dict[str, int]:
        tables = ["page", "page_url", "page_version", "link", "crawl_run", "fetch_log", "alert", "alias",
                  "programme", "block_repetition", "chunk"] + list(FACT_TABLE_COLUMNS)
        return {t: self.one(f"SELECT count(*) AS n FROM {t}")["n"] for t in tables}
