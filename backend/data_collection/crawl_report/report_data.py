"""Everything the crawl report shows, gathered from PostgreSQL (and MinIO usage) for one run.

Sections (owner's list, minus the dropped quarantine section):
1 summary · 2 coverage · 3 key pages checklist · 4 not fetched, by reason · 5 errors ·
6 validation flags · 7 how each page was found · 8 problems and suggestions
"""
from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from typing import Optional

from data_collection.crawling.page_keys import normalise_url

NOT_FETCHED_REASONS = {
    "external": "external website", "blocked": "blocked (portal, logins, webmail, heyzine, social media, YouTube)",
    "blocked_scheme": "not a web link (mailto:, tel:, javascript:)", "login_link": "login / logout link",
    "other_subdomain": "other *.bahria.edu.pk subdomain", "video_or_audio": "video / audio",
    "depth_limit": "deeper than the depth limit", "robots": "disallowed by robots.txt",
    "trap:pattern_over_limit": "trap: URL pattern over 2,000 URLs", "trap:repeating_path": "trap: repeating path",
    "trap:url_too_long": "trap: URL too long", "invalid": "invalid URL",
    "not_followed_single_page": "single-page re-crawl (links recorded, not followed)",
}
FACT_TABLES = ["fee_row", "allied_charge", "calendar_event", "offering", "eligibility_rule", "faculty_member", "contact"]


def _kind(ct: Optional[str]) -> str:
    ct = (ct or "").lower()
    for k, name in (("pdf", "PDF"), ("image/", "image"), ("json", "JSON (data URL)"), ("wordprocessing", "Word (.docx)"),
                    ("msword", "Word (.doc)"), ("spreadsheet", "Excel (.xlsx)"), ("ms-excel", "Excel (.xls)"),
                    ("presentation", "PowerPoint (.pptx)"), ("powerpoint", "PowerPoint (.ppt)"), ("html", "HTML")):
        if k in ct:
            return name
    return ct.split(";")[0] or "unknown"


def gather(db, files, run_id: int) -> dict:
    run = db.get_run(run_id)
    if run is None:
        raise SystemExit(f"No crawl run {run_id}.")
    R = {"run": run}
    q, one = db.q, db.one

    # --- 1 summary -----------------------------------------------------------------------
    times = [r["elapsed_ms"] for r in q("SELECT elapsed_ms FROM fetch_log WHERE crawl_run_id = %s AND method = 'http' "
                                        "AND elapsed_ms IS NOT NULL AND status_code < 400", (run_id,))]
    req = one("SELECT count(*) AS n, coalesce(sum(bytes), 0) AS b, "
              "count(*) FILTER (WHERE method = 'http') AS http, count(*) FILTER (WHERE method = 'playwright') AS pw "
              "FROM fetch_log WHERE crawl_run_id = %s", (run_id,))
    R["requests"] = {"total": req["n"], "http": req["http"], "playwright": req["pw"], "bytes": int(req["b"]),
                     "avg_ms": round(statistics.mean(times)) if times else None,
                     "median_ms": round(statistics.median(times)) if times else None}
    R["duration"] = (run["ended_at"] - run["started_at"]) if run["ended_at"] else None
    R["repeat_downloads"] = q("SELECT url, count(*) AS n FROM fetch_log WHERE crawl_run_id = %s AND method = 'http' "
                              "AND status_code = 200 GROUP BY url HAVING count(*) > 1 ORDER BY count(*) DESC", (run_id,))
    R["tables"] = db.table_counts()
    try:
        R["minio"] = files.usage()
    except Exception as e:  # noqa: BLE001
        R["minio"] = {"error": str(e)}

    # --- 2 coverage ------------------------------------------------------------------------
    pages = q("SELECT p.*, v.extraction_method, v.validation_outcome, v.rendered_location, v.javascript, "
              "v.version_record->>'layout' AS layout, v.final_url, v.requested_url, v.warnings, v.not_tested "
              "FROM page p LEFT JOIN page_version v ON v.page_key = p.key AND v.is_latest "
              "WHERE p.last_seen_in_sweep = %s", (run_id,))
    R["pages"] = pages
    R["by_website"] = Counter(p["website"] for p in pages)
    R["by_type"] = Counter(p["page_type"] or "(not classified)" for p in pages if not p["duplicate_of"])
    R["by_status"] = Counter(p["status"] for p in pages)
    R["by_outcome"] = Counter((p["fetch_outcome"] or "ok").split(" ")[0] for p in pages)
    R["by_section"] = Counter(f"{p['website']}/{p['section']}" for p in pages)
    R["files_by_type"] = Counter(_kind(p["content_type"]) for p in pages)
    R["js_pages"] = [p for p in pages if p["needs_js"] or p["rendered_location"]]
    fallback = defaultdict(list)
    for p in pages:
        if (p["extraction_method"] or "").startswith("fallback"):
            fallback[p["layout"] or "(unknown)"].append(p)
    R["fallback_by_layout"] = sorted(fallback.items(), key=lambda kv: -len(kv[1]))
    R["redirects_new_id"] = q("SELECT message, url, page_key, details FROM alert WHERE crawl_run_id = %s "
                              "AND kind = 'redirect_to_different_page' ORDER BY id", (run_id,))
    R["duplicates"] = [p for p in pages if p["duplicate_of"]]
    R["pii_pages"] = [p for p in pages if p["pii_blocked"]]
    R["alias_urls"] = one("SELECT count(*) AS n FROM page_url WHERE last_seen_in_sweep = %s AND how IN ('requested', 'redirect') "
                          "AND url <> ALL(SELECT u2.url FROM page_url u2 WHERE u2.how = 'final')", (run_id,))["n"]

    # --- 3 key pages -----------------------------------------------------------------------------
    R["key_pages"] = key_pages(db, run_id, pages)

    # --- 4 not fetched ----------------------------------------------------------------------------
    rows = q("SELECT decision, to_url, min(anchor_text) AS anchor, min(from_page_key) AS from_key, count(*) AS n "
             "FROM link WHERE last_seen_in_sweep = %s AND decision <> 'follow' GROUP BY decision, to_url", (run_id,))
    nf = defaultdict(lambda: {"urls": 0, "links": 0, "examples": []})
    subdomains = Counter()
    external_hosts = Counter()
    for r in rows:
        d = nf[r["decision"]]
        d["urls"] += 1
        d["links"] += r["n"]
        if len(d["examples"]) < 8:
            d["examples"].append(r)
        from urllib.parse import urlsplit
        host = (urlsplit(r["to_url"]).hostname or "") if "://" in r["to_url"] else ""
        if r["decision"] == "other_subdomain":
            subdomains[host] += 1
        if r["decision"] == "external":
            external_hosts[host] += 1
    for outcome, label in (("skipped:over_50mb", "too big (over 50 MB)"), ("skipped:video_or_audio", "video / audio"),
                           ("type_not_supported_yet", "file type not supported yet")):
        hit = [p for p in pages if (p["fetch_outcome"] or "").startswith(outcome)]
        if hit:
            key = {"skipped:over_50mb": "too_big", "skipped:video_or_audio": "video_or_audio_found",
                   "type_not_supported_yet": "unsupported_type"}[outcome]
            nf[key] = {"urls": len(hit), "links": len(hit), "label": label,
                       "examples": [{"to_url": p["found_via_url"] or p["key"], "anchor": p["title"],
                                     "from_key": p["found_from_key"], "size": p["size_bytes"]} for p in hit[:8]]}
    R["not_fetched"] = dict(nf)
    R["subdomains"] = subdomains.most_common()
    R["external_hosts"] = external_hosts.most_common(30)

    # --- 5 errors -----------------------------------------------------------------------------------
    R["errors"] = errors_of_run(db, run_id)
    R["processing_errors"] = q("SELECT message, url, details->>'traceback' AS tb FROM alert WHERE crawl_run_id = %s "
                               "AND kind = 'page_processing_error' ORDER BY id", (run_id,))

    # --- 6 validation flags ------------------------------------------------------------------------
    flags = []
    for t in FACT_TABLES:
        flags += q(f"SELECT '{t}' AS table_name, r AS reason, count(*) AS n, min(f.page_key) AS example "
                   f"FROM {t} f JOIN page_version v ON v.page_key = f.page_key AND v.version = f.page_version "
                   f"CROSS JOIN LATERAL unnest(f.validation_reasons) r "
                   f"WHERE v.crawl_run_id = %s GROUP BY r ORDER BY count(*) DESC", (run_id,))
    R["row_flags"] = flags
    R["row_outcomes"] = {t: q(f"SELECT f.validation_outcome AS outcome, count(*) AS n FROM {t} f JOIN page_version v "
                              f"ON v.page_key = f.page_key AND v.version = f.page_version WHERE v.crawl_run_id = %s "
                              f"GROUP BY 1", (run_id,)) for t in FACT_TABLES}
    R["page_outcomes"] = Counter(p["validation_outcome"] or "(not validated)" for p in pages if not p["duplicate_of"])
    page_checks = Counter()
    for r in q("SELECT page_key, validation->'page_reasons' AS reasons FROM page_version WHERE crawl_run_id = %s "
               "AND validation IS NOT NULL", (run_id,)):
        for x in r["reasons"] or []:
            page_checks[(x["check"], x["outcome"])] += 1
    R["page_checks"] = page_checks.most_common()

    # --- 7 how was this found --------------------------------------------------------------------------
    by_key = {p["key"]: p for p in q("SELECT key, found_from_key, found_via_url, found_via_source, depth, title "
                                     "FROM page")}
    R["chains"] = {p["key"]: chain(by_key, p["key"]) for p in pages}

    # --- alerts ------------------------------------------------------------------------------------------
    R["alerts"] = q("SELECT kind, severity, count(*) AS n, min(message) AS example FROM alert WHERE crawl_run_id = %s "
                    "GROUP BY kind, severity ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END, "
                    "count(*) DESC", (run_id,))
    R["not_tested"] = Counter(n.split(" (")[0].split(":")[0] + ": " + n.split(":", 1)[1].split("(")[0].strip()
                              if ":" in n else n for p in pages for n in (p["not_tested"] or []))
    R["problems"] = problems(R)
    return R


def _error_kind(status, error: str) -> str:
    error = error or ""
    if status in (404, 410):
        return str(status)
    if error.startswith("http_"):
        code = error[5:]
        return "5xx" if code.startswith("5") else code
    if status is not None and status >= 500:
        return "5xx"
    if "Timeout" in error:
        return "timeout"
    if error.startswith("redirect_refused"):
        return "redirect to a refused host"
    if error.startswith("error:"):
        return "connection"
    if error == "too_many_redirects":
        return "too many redirects"
    if status is not None and status >= 400:
        return str(status)
    return "no page recorded"


def errors_of_run(db, run_id: int) -> dict[str, list[dict]]:
    """Every followed link that was downloaded in this run but gave no page, and why.

    The reason comes from the run's `fetch_failed` alerts, or else from the request log. robots.txt
    and sitemap.xml answering 404 is normal (BU has neither) and is not an error.
    """
    q = db.q
    last = {}
    for r in q("SELECT DISTINCT ON (url) url, status_code, error FROM fetch_log WHERE crawl_run_id = %s "
               "AND method = 'http' ORDER BY url, id DESC", (run_id,)):
        n = normalise_url(r["url"])
        if n and not n.endswith(("/robots.txt", "/sitemap.xml")):
            last[n] = r
    reasons = {}
    for a in q("SELECT url, details FROM alert WHERE crawl_run_id = %s AND kind = 'fetch_failed'", (run_id,)):
        d = a["details"] or {}
        reasons[d.get("norm") or normalise_url(a["url"])] = d
    known = {r["url"] for r in q("SELECT url FROM page_url")}
    targets = {r["to_url"] for r in q("SELECT DISTINCT to_url FROM link WHERE last_seen_in_sweep = %s "
                                      "AND decision = 'follow'", (run_id,))}
    errors: dict[str, list[dict]] = defaultdict(list)
    for norm in sorted((targets & set(last)) - known | set(reasons)):
        d, r = reasons.get(norm, {}), last.get(norm, {})
        status = d.get("status", r.get("status_code"))
        error = d.get("error") or r.get("error") or (f"http_{status}" if status and status >= 400 else "")
        kind = _error_kind(status, error)
        errors[kind].append({"url": (r.get("url") or norm), "status_code": status, "error": error or None,
                             "linked_from": [x["from_page_key"] for x in q(
                                 "SELECT DISTINCT from_page_key FROM link WHERE to_url = %s LIMIT 5", (norm,))]})
    return dict(errors)


def chain(by_key: dict, key: str) -> list[dict]:
    out, seen = [], set()
    k = key
    while k and k not in seen and len(out) < 20:
        seen.add(k)
        p = by_key.get(k)
        if p is None:
            break
        out.append({"key": k, "via": p["found_via_url"], "source": p["found_via_source"], "title": p["title"]})
        k = p["found_from_key"]
    return list(reversed(out))


def key_pages(db, run_id: int, pages: list[dict]) -> list[dict]:
    q = db.q
    live = {p["key"]: p for p in pages}
    out = []

    def add(name, expected, found, detail, ok):
        out.append({"page": name, "expected": expected, "found": found, "detail": detail,
                    "result": "found" if ok else ("partly" if found else "NOT FOUND")})

    fees = q("SELECT v.page_key, v.title, v.classification->>'term_status' AS term_status, "
             "(SELECT count(*) FROM fee_row f WHERE f.page_key = v.page_key AND f.page_version = v.version) AS rows "
             "FROM page_version v WHERE v.is_latest AND v.page_type = 'fee_structure' AND v.crawl_run_id = %s "
             "ORDER BY rows DESC", (run_id,))
    best = next((f for f in fees if f["term_status"] == "current"), fees[0] if fees else None)
    add("Current fee structure page", "classified fee_structure, about 46 rows", bool(fees),
        (f"{best['page_key']} '{best['title']}' · {best['rows']} fee rows · term {best['term_status']}" if best else "none")
        + (f" · {len(fees)} fee_structure page(s) in all: " + ", ".join(f"{f['page_key']} ({f['rows']})" for f in fees[:8])
           if fees else ""),
        bool(best) and best["rows"] >= 40)
    r8895 = db.page_key_for_url(normalise_url("https://www.bahria.edu.pk/page/RedirectToPageTemplate?pageContentId=8895&websiteId=1"))
    plans = q("SELECT page_key, title FROM page_version WHERE is_latest AND page_type = 'admission_plan' AND crawl_run_id = %s",
              (run_id,))
    add("Current admission plan", "reached through a redirect (e.g. 8895 -> page:5546)", bool(plans) or bool(r8895),
        f"RedirectToPageTemplate 8895 -> {r8895 or 'not crawled'} · admission_plan pages: "
        + (", ".join(f"{p['page_key']} '{p['title']}'" for p in plans[:6]) or "none"),
        bool(plans) and r8895 == "page:5546")
    cals = q("SELECT page_key, title, (SELECT count(*) FROM calendar_event c WHERE c.page_key = v.page_key AND "
             "c.page_version = v.version) AS rows FROM page_version v WHERE is_latest AND page_type = 'academic_calendar' "
             "AND crawl_run_id = %s", (run_id,))
    add("Academic calendar", "classified academic_calendar", bool(cals),
        ", ".join(f"{c['page_key']} '{c['title']}' ({c['rows']} events)" for c in cals[:6]) or "none", bool(cals))
    lists = [k for k in live if "programtype=" in k]
    details = [k for k in live if "roadmapid=" in k or k.startswith("roadmap:")]
    levels = {lvl: any(lvl in k.lower() for k in lists) for lvl in ("undergraduate", "graduate", "doctorate")}
    add("Programme lists", "Undergraduate, Graduate and Doctorate lists, plus their roadmapId detail pages",
        bool(lists), f"{len(lists)} list page(s): {', '.join(sorted(lists))} · {len(details)} programme detail page(s)",
        all(levels.values()) and bool(details))
    fac = live.get("faculty:index")
    fm = db.one("SELECT count(*) AS n FROM faculty_member f JOIN page_version v ON v.page_key = f.page_key "
                "AND v.version = f.page_version WHERE v.is_latest")["n"]
    profiles = sum(1 for k in live if "facultydetails" in k)
    add("Faculty directory", "found", fac is not None, f"faculty:index {'found' if fac else 'not found'} · "
        f"{fm} faculty_member rows · {profiles} profile page(s) fetched", fac is not None)
    campuses = sorted(k for k in live if k.startswith("campus:"))
    add("Campus pages", "one for each of the 7 campuses", bool(campuses), f"{len(campuses)}: {', '.join(campuses)}",
        len(campuses) >= 7)
    dl = live.get("downloads:1")
    dl_links = q("SELECT decision, count(*) AS n FROM link WHERE from_page_key = 'downloads:1' AND last_seen_in_sweep = %s "
                 "GROUP BY 1", (run_id,))
    files_found = sum(r["n"] for r in dl_links)
    files_fetched = db.one("SELECT count(*) AS n FROM page WHERE found_from_key = 'downloads:1' AND last_seen_in_sweep = %s",
                           (run_id,))["n"]
    add("Downloads page", "its 140+ files found", dl is not None,
        f"downloads:1 {'found' if dl else 'not found'} · {files_found} links on it "
        f"({', '.join(f'{r['decision']} {r['n']}' for r in dl_links)}) · {files_fetched} page(s)/file(s) first found there",
        dl is not None and files_found >= 140)
    ints = [k for k in live if k.startswith("int:")]
    add("International pages", "pages on int.bahria.edu.pk found", bool(ints), f"{len(ints)} page(s) on int.bahria.edu.pk",
        bool(ints))
    lib = [p for p in pages if "2113" in p["key"] or "library" in (p["title"] or "").lower()]
    lib_fb = [p for p in lib if (p["extraction_method"] or "").startswith("fallback")]
    add("Library page", "handled by the fallback, with an alert", bool(lib),
        ", ".join(f"{p['key']} '{p['title']}' · {p['extraction_method']}" for p in lib[:4]) or "not found",
        bool(lib_fb))
    return out


def problems(R: dict) -> list[dict]:
    """Ranked by how much they would hurt answers: 1 wrong or missing fees and dates, 2 lost content, 3 noise."""
    P = []

    def add(rank, text, suggestion):
        P.append({"rank": rank, "problem": text, "suggestion": suggestion})
    for k in R["key_pages"]:
        if k["result"] != "found":
            rank = 1 if any(w in k["page"].lower() for w in ("fee", "calendar", "admission")) else 2
            add(rank, f"Key page {k['result'].lower()}: {k['page']} — {k['detail']}",
                "Check the key-pages section; if the page moved, confirm its new link.")
    quarantine_rows = sum(r["n"] for r in R["row_flags"] if r["table_name"] in ("fee_row", "calendar_event", "allied_charge")
                          and any(q in r["reason"] for q in ("maths", "range", "not_a_number", "several_numbers",
                                                             "multiline", "date_unparsed", "weekday")))
    if quarantine_rows:
        add(1, f"{quarantine_rows} fee/date row flag(s) that would need a human (maths, ranges, unreadable numbers or dates)",
            "See section 6; each row lists its reason.")
    crit_fallback = [p for p in R["pages"] if p["page_type"] in ("fee_structure", "academic_calendar", "admission_plan")
                     and (p["extraction_method"] or "").startswith("fallback")]
    if crit_fallback:
        add(1, f"{len(crit_fallback)} fee/calendar/admission page(s) read by the fallback, not a template rule",
            "Write a template rule for their layout (section 2).")
    n404 = len(R["errors"].get("404", [])) + len(R["errors"].get("410", []))
    if n404:
        add(2, f"{n404} linked URL(s) answer 404/410 (broken links on the BU site)", "Send the list to the BU web team.")
    for k, lst in R["errors"].items():
        if k not in ("404", "410"):
            add(2, f"{len(lst)} linked URL(s) failed: {k}", "See section 5; re-crawl with crawl --url later if it was a "
                                                            "server problem.")
    fb = sum(len(v) for _, v in R["fallback_by_layout"])
    if fb:
        add(2, f"{fb} page(s) in {len(R['fallback_by_layout'])} layout(s) had no template rule (fallback used)",
            "Add template rules for the biggest layouts first (section 2).")
    if R["processing_errors"]:
        add(2, f"{len(R['processing_errors'])} page(s) failed inside the pipeline", "See section 5 for the errors.")
    uns = R["not_fetched"].get("unsupported_type")
    if uns:
        add(2, f"{uns['urls']} file(s) of a type with no reader (stored, marked type_not_supported_yet)",
            "Decide whether .doc/.ppt need a converter.")
    for label, n in R["not_tested"].most_common(5):
        add(2, f"Not tested on {n} page(s): {label}", "Install the missing tool (see the backend README).")
    for kind in ("trap:pattern_over_limit", "trap:repeating_path", "depth_limit"):
        if R["not_fetched"].get(kind):
            add(2, f"{R['not_fetched'][kind]['urls']} URL(s) not followed: {NOT_FETCHED_REASONS.get(kind, kind)}",
                "Check the examples in section 4: real pages or a trap?")
    if R["duplicates"]:
        add(3, f"{len(R['duplicates'])} page(s) have exactly the same main content as another page (stored as aliases)",
            "Usually empty or template pages; see section 2.")
    P.sort(key=lambda p: p["rank"])
    return P
