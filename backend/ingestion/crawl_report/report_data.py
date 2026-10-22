"""Everything the crawl report shows, gathered from PostgreSQL for one run.

The report answers, in plain words: which links did the crawl visit, and was each one parsed (facts
read out into tables) or not, and if not, why. Sections: 1 summary · 2 facts collected ·
3 every link visited.
"""
from __future__ import annotations

from collections import Counter
from typing import Optional

from ingestion.crawl.page_keys import normalise_url

# Every visited link gets one of these, in this order in the report:
# (short answer to "Parsed?", filter label, what it means)
STATUSES = {
    "parsed": ("Yes", "Parsed", "Facts were read out of the page into tables (fees, dates, programmes, people, contacts)."),
    "parsed_nothing_found": ("Yes, but empty", "Parsed, nothing found",
                             "The page looked like a fee, contact or faculty page, so a parser ran, but it found no rows."),
    "text_only": ("No", "Text saved only",
                  "The text was saved, but there is no parser for this kind of page (news, general information, policies)."),
    "personal_data": ("No", "Personal data",
                      "The page lists personal data (e.g. enrolment numbers or merit lists). Only its title and link were kept."),
    "duplicate": ("No", "Duplicate", "Exactly the same content as another page, so it was not read again."),
    "same_page": ("No", "Same page, other link", "This link leads to a page already visited through another link."),
    "not_downloaded": ("No", "Not downloaded",
                       "Skipped on purpose: it redirects to a site the crawl does not visit, is too big, is video or "
                       "audio, or is a file type that cannot be read yet."),
    "failed": ("Failed", "Failed", "The page could not be downloaded."),
}

NOT_FOLLOWED_REASONS = {
    "blocked_scheme": "email, phone and script links", "other_subdomain": "other *.bahria.edu.pk sites",
    "external": "external websites", "blocked": "portals, logins, social media and YouTube",
    "login_link": "login / logout links", "video_or_audio": "video or audio", "depth_limit": "too many clicks deep",
    "robots": "disallowed by robots.txt", "trap:pattern_over_limit": "endless URL patterns (traps)",
    "trap:repeating_path": "repeating paths (traps)", "trap:url_too_long": "URLs too long (traps)",
    "invalid": "invalid URLs", "not_followed_single_page": "not followed (single-page re-crawl)",
}

PAGE_KINDS = {
    "general": "General", "fee_structure": "Fee structure", "academic_calendar": "Academic calendar",
    "admission_plan": "Admission plan", "scholarship": "Scholarship", "merit_list": "Merit list",
    "faculty_directory": "Faculty directory", "faculty_profile": "Teacher profile", "programme_detail": "Programme details",
    "programme_catalogue": "Programme list", "contact": "Contacts", "news_event": "News / event",
    "policy_document": "Policy", "image": "Image",
}

PARSER_NAMES = {"fees": "fee", "calendar": "academic calendar", "admission_plan": "admission plan",
                "programmes": "programme", "programme_detail": "programme details", "faculty": "faculty",
                "contacts": "contacts"}

# fact kind -> (one, many)
FACT_NAMES = {
    "fee_row": ("fee row", "fee rows"), "charge_row": ("other charge (fines, service fees)", "other charges (fines, service fees)"),
    "calendar_row": ("academic calendar event", "academic calendar events"),
    "admission_plan_row": ("admission plan row", "admission plan rows"), "programme_row": ("programme", "programmes"),
    "faculty_row": ("faculty member", "faculty members"), "contact_row": ("contact", "contacts"),
}

FAILURE_TEXT = {
    "404": "Page not found (404)", "410": "Page removed (410)", "5xx": "Server error", "timeout": "No answer (timed out)",
    "connection": "Could not connect", "too many redirects": "Too many redirects",
    "redirected outside the crawl": "Redirects to a site the crawl does not visit",
    "no page recorded": "No page was saved (reason not recorded)",
}

# Page checks shown as a note in plain words; None = not shown (publishing is out of scope, and the
# layout and JavaScript checks are about extraction internals, not about what was read)
_CHECK_NOTES = {
    "First version of a new critical page": None,
    "Page does not need JavaScript": None,
    "Main content from the template rule (not the fallback)": None,
    "OCR text: numbers need human approval": "Scanned document: text read by OCR, numbers may be wrong",
}
_FALLBACK_ON_IMPORTANT_PAGE = "Unusual layout on an important page: check that the right text was read"


def fact_count(kind: str, n: int) -> str:
    one, many = FACT_NAMES.get(kind, (kind.removesuffix("_row").replace("_", " "),) * 2)
    return f"{n:,} {one if n == 1 else many}"


def file_type(ct: Optional[str]) -> str:
    ct = (ct or "").lower()
    for k, name in (("pdf", "PDF"), ("image/", "Image"), ("json", "Data (JSON)"), ("wordprocessing", "Word"),
                    ("msword", "Word"), ("spreadsheet", "Excel"), ("ms-excel", "Excel"), ("presentation", "PowerPoint"),
                    ("powerpoint", "PowerPoint"), ("html", "Web page")):
        if k in ct:
            return name
    return ct.split(";")[0] or "—"


def type_label(content_type: Optional[str], page_type: Optional[str]) -> str:
    """'PDF · Fee structure'; just 'Image' for an image."""
    parts = [file_type(content_type)]
    kind = PAGE_KINDS.get(page_type)
    if kind and kind not in parts:
        parts.append(kind)
    return " · ".join(parts)


def page_status(page: dict) -> tuple[str, str]:
    """(status, what happened in plain words) for one stored page. `page` holds the page row plus its
    latest version's parse_summary, parser_note and pii_reasons."""
    outcome = page.get("fetch_outcome") or "ok"
    if outcome.startswith("skipped:"):
        why = {"over_50mb": "file over 50 MB", "video_or_audio": "video or audio"}.get(outcome[8:], outcome[8:])
        return "not_downloaded", f"Not downloaded: {why}"
    if outcome.startswith("type_not_supported"):
        return "not_downloaded", "Saved, but this file type cannot be read yet"
    if page.get("duplicate_of"):
        return "duplicate", "Same content as"
    if page.get("pii_blocked"):
        why = "; ".join(page.get("pii_reasons") or []) or "personal data"
        return "personal_data", f"Personal data ({why}): only the title and link were kept"
    summary = page.get("parse_summary") or {}
    if summary.get("parser"):
        kinds = summary.get("fact_kinds") or {}
        found = [fact_count(k, n) for k, n in kinds.items() if n]
        if found:
            return "parsed", ", ".join(found)
        return "parsed_nothing_found", f"The {PARSER_NAMES.get(summary['parser'], summary['parser'])} parser ran but found nothing"
    if page.get("page_type") == "image":
        image_status = (page.get("parser_note") or "").rsplit(": ", 1)[-1]
        return "text_only", {"ocr": "Image inside a page; its text was read (OCR)",
                             "no_text_found_skipped": "Image inside a page; no text in it"}.get(
            image_status, f"Image inside a page; not read ({image_status or 'unknown'})")
    kind = PAGE_KINDS.get(page.get("page_type"), (page.get("page_type") or "this kind of").replace("_", " "))
    return "text_only", f"Text saved; no parser for {kind.lower()} pages"


def page_notes(page: dict, status: str) -> list[str]:
    """Warnings worth reading: failed page checks and anything that could not be read."""
    notes = []
    for r in ((page.get("validation") or {}).get("page_reasons") or []):
        check = r.get("check")
        if r.get("outcome") == "PASS":
            continue
        if check == "Main content from the template rule (not the fallback)" and r.get("outcome") == "QUARANTINE":
            notes.append(_FALLBACK_ON_IMPORTANT_PAGE)
            continue
        if check in _CHECK_NOTES:
            if _CHECK_NOTES[check]:
                notes.append(_CHECK_NOTES[check])
            continue
        detail = (r.get("detail") or check or "").split(" — ")[0]
        if detail.startswith("empty_page:") and status == "parsed_nothing_found":
            continue
        notes.append(detail.split(": ", 1)[1] if detail.startswith("empty_page:") else detail)
    for n in page.get("not_tested") or []:
        if n.startswith("ocrmypdf_failed"):
            notes.append("Scanned PDF: its text could not be read (OCR failed)")
        else:
            notes.append("Not fully read: " + n.splitlines()[0].split(" (")[0].removeprefix("not tested: "))
    return notes


def gather(db, run_id: int) -> dict:
    run = db.get_run(run_id)
    if run is None:
        raise SystemExit(f"No crawl run {run_id}.")
    q = db.q
    R = {"run": run, "duration": (run["ended_at"] - run["started_at"]) if run["ended_at"] else None}

    # the exact URL as requested (original spelling) and when, by normalised URL
    fetched: dict[str, tuple[str, object]] = {}
    for r in q("SELECT url, min(fetched_at) AS at FROM fetch_log WHERE crawl_run_id = %s AND method = 'http' "
               "GROUP BY url ORDER BY 2", (run_id,)):
        fetched.setdefault(normalise_url(r["url"]) or r["url"], (r["url"], r["at"]))

    pages = q("SELECT p.key, p.title, p.page_type, p.content_type, p.fetch_outcome, p.pii_blocked, p.duplicate_of, "
              "p.found_via_url, p.last_checked, v.requested_url, v.final_url, v.fetched_at, v.parse_summary, "
              "v.parser_note, v.validation, v.not_tested, v.classification->'pii_reasons' AS pii_reasons "
              "FROM page p LEFT JOIN page_version v ON v.page_key = p.key AND v.is_latest "
              "WHERE p.last_seen_in_sweep = %s", (run_id,))
    by_key = {p["key"]: p for p in pages}
    others = {p["duplicate_of"] for p in pages if p["duplicate_of"]} - set(by_key)
    for p in q("SELECT p.key, p.found_via_url, v.requested_url, v.final_url FROM page p LEFT JOIN page_version v "
               "ON v.page_key = p.key AND v.is_latest WHERE p.key = ANY(%s)", (list(others),)) if others else []:
        by_key[p["key"]] = p

    def url_of(p: dict) -> str:
        return p.get("requested_url") or p.get("found_via_url") or p["key"]

    def when(url: str, fallback=None):
        return fetched.get(normalise_url(url) or url, (None, fallback))[1]

    links = []
    for p in pages:
        status, result = page_status(p)
        url = url_of(p)
        final = p.get("final_url")
        row = {"key": p["key"], "url": url,
               "final_url": final if final and normalise_url(final) != normalise_url(url) else None,
               "title": p["title"], "status": status, "result": result, "result_link": None,
               "type": type_label(p["content_type"], p["page_type"]), "notes": page_notes(p, status),
               "at": when(url, p.get("fetched_at") or p.get("last_checked"))}
        if status == "duplicate":
            other = by_key.get(p["duplicate_of"])
            row["result_link"] = (other.get("final_url") or url_of(other)) if other else p["duplicate_of"]
        links.append(row)

    # links that led to a page already visited through another link
    for r in q("SELECT u.url, u.page_key FROM page_url u WHERE u.how = 'requested' AND u.last_seen_in_sweep = %s",
               (run_id,)):
        p = by_key.get(r["page_key"])
        if p is None or normalise_url(url_of(p)) == r["url"]:
            continue
        raw, at = fetched.get(r["url"], (r["url"], None))
        links.append({"key": None, "url": raw, "final_url": None, "title": p["title"], "status": "same_page",
                      "result": "Leads to the same page as", "result_link": p.get("final_url") or url_of(p),
                      "type": file_type(p["content_type"]), "notes": [], "at": at})

    for kind, lst in errors_of_run(db, run_id).items():
        for e in lst:
            links.append({"key": None, "url": e["url"], "final_url": None, "title": e["link_text"],
                          "status": "not_downloaded" if kind == "redirected outside the crawl" else "failed",
                          "result": e.get("message") or FAILURE_TEXT.get(kind, f"Error: {kind}"), "result_link": None,
                          "type": "", "notes": [], "at": when(e["url"])})

    links.sort(key=lambda l: (l["at"] is None, l["at"] or 0, l["url"]))
    for i, l in enumerate(links, 1):
        l["n"] = i
    R["links"] = links
    R["counts"] = Counter(l["status"] for l in links)

    # facts: what the parsers read out, and from which pages
    facts: dict[str, dict] = {}
    for l in links:
        if l["status"] != "parsed":
            continue
        for kind, n in ((by_key[l["key"]].get("parse_summary") or {}).get("fact_kinds") or {}).items():
            if n:
                f = facts.setdefault(kind, {"kind": kind, "n": 0, "pages": []})
                f["n"] += n
                f["pages"].append({"title": l["title"], "url": l["url"], "n": n})
    R["facts"] = sorted(facts.values(), key=lambda f: -f["n"])

    R["not_followed"] = [(NOT_FOLLOWED_REASONS.get(r["decision"], r["decision"].replace("_", " ")), r["n"]) for r in q(
        "SELECT decision, count(DISTINCT to_url) AS n FROM link WHERE last_seen_in_sweep = %s AND decision <> 'follow' "
        "GROUP BY decision ORDER BY 2 DESC", (run_id,))]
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
    if error.startswith("redirect_refused") or (status is not None and 300 <= status < 400):
        # the fetcher only stops on a redirect when the next hop is a host or path it does not visit
        return "redirected outside the crawl"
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
    and sitemap.xml answering 404 is normal (BU has neither) and is not an error. Pages that broke
    inside the pipeline come from the `page_processing_error` alerts.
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
    broken = {}
    for a in q("SELECT url, message FROM alert WHERE crawl_run_id = %s AND kind = 'page_processing_error'", (run_id,)):
        broken[normalise_url(a["url"]) or a["url"]] = a["message"]
    known = {r["url"] for r in q("SELECT url FROM page_url")}
    targets = {r["to_url"] for r in q("SELECT DISTINCT to_url FROM link WHERE last_seen_in_sweep = %s "
                                      "AND decision = 'follow'", (run_id,))}
    errors: dict[str, list[dict]] = {}
    for norm in sorted((targets & set(last)) - known | set(reasons) | set(broken)):
        d, r = reasons.get(norm, {}), last.get(norm, {})
        status = d.get("status", r.get("status_code"))
        error = d.get("error") or r.get("error") or (f"http_{status}" if status and status >= 400 else "")
        kind = "error while reading" if norm in broken else _error_kind(status, error)
        text = q("SELECT min(anchor_text) AS t FROM link WHERE to_url = %s", (norm,))
        errors.setdefault(kind, []).append({
            "url": r.get("url") or norm, "status_code": status, "error": error or None,
            "link_text": (text[0]["t"] if text else None) or None,
            "message": f"Error while reading the page: {broken[norm]}" if norm in broken else None})
    return errors
