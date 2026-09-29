"""Render the crawl report (HTML, self-contained, plus a Markdown version) for one run."""
from __future__ import annotations

import html
import json
from pathlib import Path

from .. import settings
from ..quality_test_report.html_rendering import CSS, pill
from .report_data import NOT_FETCHED_REASONS, gather

E = lambda s: html.escape("" if s is None else str(s))  # noqa: E731
SECTIONS = [("summary", "1 Summary"), ("coverage", "2 Coverage"), ("key", "3 Key pages"), ("notfetched", "4 Not fetched"),
            ("errors", "5 Errors"), ("validation", "6 Validation flags"), ("found", "7 How was this found?"),
            ("problems", "8 Problems"), ("scope", "Scope and gaps")]
SCOPE_NOTES = [
    "Scope (set 29 Sep 2026): data collection only. Chunking, embeddings, publishing, quarantine/approval, scheduled "
    "lanes and everything for the chatbot are not part of this run.",
    "Validation runs as flags only: each row's outcome and reasons are stored; nothing is held back. The label "
    "QUARANTINE means 'serious flag'.",
    "Page status (orphan / removed) is only updated after a complete full sweep; a run stopped by a limit changes none.",
    "Links from a page are collected from the whole page (header, main, footer), from PDFs and from rendered pages; "
    "extraction still keeps only the main content.",
]


def _mb(n) -> str:
    return f"{(n or 0) / 1e6:,.1f} MB" if (n or 0) < 1e9 else f"{n / 1e9:,.2f} GB"


def _table(headers: list[str], rows: list[list]) -> str:
    h = "<table class='t'><tr>" + "".join(f"<th>{E(x)}</th>" for x in headers) + "</tr>"
    for r in rows:
        h += "<tr>" + "".join(f"<td>{c if isinstance(c, _Raw) else E(c)}</td>" for c in r) + "</tr>"
    return h + "</table>"


class _Raw(str):
    """Already-escaped HTML inside a table cell."""


def _md_table(headers: list[str], rows: list[list]) -> str:
    esc = lambda s: str("" if s is None else s).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    return "\n".join(["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
                     + ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows])


def write_crawl_report(db, files, run_id: int, out_root: Path = Path("reports")) -> Path:
    R = gather(db, files, run_id)
    run = R["run"]
    folder = out_root / f"crawl-{run['started_at'].astimezone(settings.TZ):%Y-%m-%d}_{run_id}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "crawl-report.html").write_text(render_html(R), encoding="utf-8")
    (folder / "crawl-report.md").write_text(render_md(R), encoding="utf-8")
    return folder


# --- HTML ------------------------------------------------------------------------------------

def render_html(R: dict) -> str:
    run, h = R["run"], []
    h.append(f"<h1>Crawl report · run {run['id']} ({E(run['lane'])})</h1>"
             f"<p class='muted'>{E(run['started_at'].astimezone(settings.TZ).strftime('%Y-%m-%d %H:%M'))} PKT · status "
             f"<b>{E(run['status'])}</b>" + (f" · {E(run['stop_reason'])}" if run["stop_reason"] else "") + "</p>")
    h.append("<nav class='toc'>" + "".join(f"<a href='#{k}'>{E(v)}</a>" for k, v in SECTIONS) + "</nav>")

    # 1 summary
    rq = R["requests"]
    h.append("<h2 id='summary'>1 · Summary</h2><div class='grid2'><div class='card'><dl class='kv'>")
    rows = [("Time taken", str(R["duration"]).split(".")[0] if R["duration"] else "still running / not ended"),
            ("Requests made", f"{rq['total']:,} ({rq['http']:,} plain downloads, {rq['playwright']:,} by the browser)"),
            ("Pages new / changed / unchanged", f"{run['pages_new']:,} / {run['pages_changed']:,} / {run['pages_unchanged']:,}"),
            ("Failed / skipped", f"{run['pages_failed']:,} / {run['pages_skipped']:,}"),
            ("Pages and files seen in this run", f"{len(R['pages']):,}"),
            ("Data downloaded", _mb(rq["bytes"])),
            ("URLs downloaded more than once", f"{len(R['repeat_downloads']):,} (a redirect and a direct link to the same "
                                               "page handled at the same moment)" if R["repeat_downloads"] else "none"),
            ("Average response time", f"{rq['avg_ms']} ms (median {rq['median_ms']} ms)" if rq["avg_ms"] else "—"),
            ("Max pages", f"{run['max_pages']:,}" if run["max_pages"] else "—")]
    h.append("".join(f"<dt>{E(k)}</dt><dd>{E(v)}</dd>" for k, v in rows) + "</dl></div><div class='card'>")
    m = R["minio"]
    if "error" in m:
        h.append(f"<p>MinIO: {E(m['error'])}</p>")
    else:
        h.append(f"<b>MinIO</b> (bucket bahria-raw-files): {m['files']:,} files, {_mb(m['bytes'])}"
                 + _table(["folder", "files", "size"], [[k, f"{v[0]:,}", _mb(v[1])] for k, v in sorted(m["by_section"].items())]))
    h.append("<b>PostgreSQL rows</b>" + _table(["table", "rows"], [[k, f"{v:,}"] for k, v in R["tables"].items()])
             + "<p class='small muted'>Redis holds only the queue and progress of an unfinished run (deleted when a run completes).</p></div></div>")
    if R["alerts"]:
        h.append("<h3>Alerts in this run</h3>" + _table(["severity", "kind", "count", "example"],
                                                         [[_Raw(pill_sev(a["severity"])), a["kind"], a["n"], a["example"][:200]] for a in R["alerts"]]))

    # 2 coverage
    h.append("<h2 id='coverage'>2 · Coverage</h2><div class='grid3'>")
    for title, c in (("By website", R["by_website"]), ("By page type", R["by_type"]), ("By status", R["by_status"]),
                     ("By fetch outcome", R["by_outcome"]), ("Files by type", R["files_by_type"]),
                     ("By raw-file folder", R["by_section"])):
        h.append(f"<div class='card'><b>{E(title)}</b>" + _table(["", "pages"], [[k, f"{v:,}"] for k, v in c.most_common()]) + "</div>")
    h.append("</div>")
    js = R["js_pages"]
    h.append(f"<h3>Pages that needed JavaScript ({len(js)})</h3>")
    if js:
        rows = []
        for p in js[:300]:
            j = p["javascript"] or {}
            cmp_ = j.get("link_comparison") or {}
            rows.append([p["key"], "; ".join(s for s in j.get("signals", []))[:160],
                         "rendered" if p["rendered_location"] else (j.get("render_problem") or j.get("note") or "not rendered"),
                         f"{cmp_.get('static_links', '—')} / {cmp_.get('rendered_links', '—')}",
                         ", ".join(cmp_.get("only_after_rendering", [])[:5]) or "none",
                         ", ".join(f"{d['url']} ({d.get('status')})" for d in cmp_.get("data_responses", [])[:5]) or "none"])
        h.append(_table(["page", "why", "rendered?", "links plain / rendered", "links only after rendering",
                         "data requests captured"], rows))
    h.append("<h3>Pages read by the fallback (no template rule), by layout</h3>")
    if R["fallback_by_layout"]:
        h.append(_table(["layout (top-level boxes of <body>)", "pages", "examples"],
                        [[lay, len(ps), ", ".join(p["key"] for p in ps[:6])] for lay, ps in R["fallback_by_layout"]]))
    else:
        h.append("<p>None.</p>")
    h.append(f"<h3>Redirects that land on a different page ID ({len(R['redirects_new_id'])})</h3>"
             + (_table(["redirect", "from URL"], [[r["message"], r["url"]] for r in R["redirects_new_id"][:200]])
                if R["redirects_new_id"] else "<p>None.</p>"))
    h.append(f"<h3>Duplicate content stored as aliases ({len(R['duplicates'])})</h3>"
             + (_table(["page", "same main content as", "title"], [[p["key"], p["duplicate_of"], p["title"]] for p in R["duplicates"][:300]])
                if R["duplicates"] else "<p>None.</p>"))
    h.append(f"<h3>Personal data: pii_blocked ({len(R['pii_pages'])})</h3><p class='small muted'>Title, link and fingerprint only; "
             "the raw file is not kept.</p>" + (_table(["page", "title"], [[p["key"], p["title"]] for p in R["pii_pages"]])
                                                if R["pii_pages"] else "<p>None.</p>"))

    # 3 key pages
    h.append("<h2 id='key'>3 · Key pages checklist</h2>" + _table(
        ["page", "expected", "result", "what was found"],
        [[k["page"], k["expected"], _Raw(pill({"found": "match", "partly": "n/a"}.get(k["result"], "differs")) + " " + E(k["result"])),
          k["detail"]] for k in R["key_pages"]]))

    # 4 not fetched
    h.append("<h2 id='notfetched'>4 · Not fetched, by reason</h2><p class='small muted'>Counts are distinct URLs "
             "(and how many links pointed at them).</p>")
    rows = []
    for k, v in sorted(R["not_fetched"].items(), key=lambda kv: -kv[1]["urls"]):
        ex = "; ".join(f"{e['to_url']}" + (f" ({e['anchor']})" if e.get("anchor") else "") + (f" {e['size']:,} bytes" if e.get("size") else "")
                       for e in v["examples"][:5])
        rows.append([v.get("label") or NOT_FETCHED_REASONS.get(k, k), f"{v['urls']:,}", f"{v['links']:,}", ex[:600]])
    h.append(_table(["reason", "URLs", "links", "examples"], rows) if rows else "<p>Nothing was refused.</p>")
    if R["subdomains"]:
        h.append("<h3>Other *.bahria.edu.pk subdomains (recorded, not fetched)</h3>"
                 + _table(["subdomain", "URLs"], [[a, b] for a, b in R["subdomains"]]))
    if R["external_hosts"]:
        h.append("<h3>External websites (top 30)</h3>" + _table(["host", "URLs"], [[a, b] for a, b in R["external_hosts"]]))

    # 5 errors
    h.append("<h2 id='errors'>5 · Errors</h2>")
    if not R["errors"] and not R["processing_errors"]:
        h.append("<p>No errors.</p>")
    for kind, lst in sorted(R["errors"].items()):
        h.append(f"<h3>{E(kind)} ({len(lst)})</h3>" + _table(["URL", "status / error", "linked from"],
                                                            [[r["url"], r["status_code"] or r["error"], ", ".join(r["linked_from"])] for r in lst[:300]]))
    if R["processing_errors"]:
        h.append(f"<h3>Pipeline errors ({len(R['processing_errors'])})</h3>" + _table(
            ["URL", "error"], [[r["url"], r["message"]] for r in R["processing_errors"][:100]]))

    # 6 validation
    h.append("<h2 id='validation'>6 · Validation flags (stored as flags; nothing is held back)</h2>")
    h.append("<div class='grid2'><div class='card'><b>Page outcomes</b>" + _table(["outcome", "pages"], [[k, v] for k, v in R["page_outcomes"].most_common()])
             + "</div><div class='card'><b>Row outcomes</b>" + _table(
                 ["table", "outcome", "rows"], [[t, r["outcome"], r["n"]] for t, lst in R["row_outcomes"].items() for r in lst]) + "</div></div>")
    h.append("<h3>Row flags</h3>" + (_table(["table", "reason", "rows", "example page"],
                                            [[r["table_name"], r["reason"], r["n"], r["example"]] for r in R["row_flags"][:200]])
                                     if R["row_flags"] else "<p>No row flags.</p>"))
    h.append("<h3>Page checks that did not pass</h3>" + (_table(["check", "outcome", "pages"], [[c, o, n] for (c, o), n in R["page_checks"]])
                                                         if R["page_checks"] else "<p>All passed.</p>"))

    # 7 how was this found
    chains = {k: [[c["key"], c["source"], c["via"]] for c in v] for k, v in R["chains"].items()}
    h.append("<h2 id='found'>7 · How was this found?</h2><p class='small muted'>Type part of a page key (e.g. page:5546) "
             "to see the chain of links from the homepage.</p><input id='q' placeholder='page key…' "
             "style='width:100%;padding:6px;font-size:14px'><div id='chain' class='card'></div>"
             f"<script>const C={json.dumps(chains, ensure_ascii=False)};const q=document.getElementById('q'),o=document.getElementById('chain');"
             "q.oninput=()=>{const v=q.value.trim().toLowerCase();if(!v){o.innerHTML='';return}"
             "const ks=Object.keys(C).filter(k=>k.toLowerCase().includes(v)).slice(0,20);"
             "o.innerHTML=ks.map(k=>'<p><b>'+k+'</b></p><ol class=clean>'+C[k].map(s=>'<li><code>'+s[0]+'</code> <span class=muted>via '+(s[1]||'')+' '+((s[2]||'').replace(/</g,'&lt;'))+'</span></li>').join('')+'</ol>').join('')||'no match'}</script>")
    kp = [k for k in ("home:index", "page:5546", "page:4666", "page:3172", "faculty:index", "downloads:1") if k in R["chains"]]
    for k in kp:
        h.append(f"<p><b>{E(k)}</b>: " + " → ".join(E(c["key"]) for c in R["chains"][k]) + "</p>")

    # 8 problems
    h.append("<h2 id='problems'>8 · Problems and suggestions (worst first)</h2>")
    h.append(_table(["rank", "problem", "suggestion"],
                    [[{1: "1 wrong/missing fees or dates", 2: "2 lost content", 3: "3 noise"}[p["rank"]], p["problem"], p["suggestion"]]
                     for p in R["problems"]]) if R["problems"] else "<p>None found.</p>")
    h.append("<h2 id='scope'>Scope and gaps</h2><ul class='clean'>" + "".join(f"<li>{E(n)}</li>" for n in SCOPE_NOTES) + "</ul>")
    return document(f"Crawl report run {run['id']}", "".join(h))


def pill_sev(sev: str) -> str:
    return f"<span class='pill {'bad' if sev == 'critical' else 'warn' if sev == 'warning' else 'na'}'>{E(sev)}</span>"


def document(title: str, body: str) -> str:
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{E(title)}</title><style>{CSS}</style></head><body><main>{body}</main></body></html>")


# --- Markdown --------------------------------------------------------------------------------------

def render_md(R: dict) -> str:
    run, rq = R["run"], R["requests"]
    out = [f"# Crawl report · run {run['id']} ({run['lane']})", "",
           f"{run['started_at'].astimezone(settings.TZ):%Y-%m-%d %H:%M} PKT · status **{run['status']}**"
           + (f" · {run['stop_reason']}" if run["stop_reason"] else ""), "", "## 1 Summary", "",
           f"- Time taken: {str(R['duration']).split('.')[0] if R['duration'] else 'not ended'}",
           f"- Requests: {rq['total']:,} ({rq['http']:,} plain, {rq['playwright']:,} browser)",
           f"- Pages new / changed / unchanged / failed / skipped: {run['pages_new']:,} / {run['pages_changed']:,} / "
           f"{run['pages_unchanged']:,} / {run['pages_failed']:,} / {run['pages_skipped']:,}",
           f"- Pages and files seen: {len(R['pages']):,}",
           f"- URLs downloaded more than once: {len(R['repeat_downloads']):,}",
           f"- Data downloaded: {_mb(rq['bytes'])} · average response {rq['avg_ms']} ms (median {rq['median_ms']} ms)"]
    m = R["minio"]
    if "error" not in m:
        out.append(f"- MinIO: {m['files']:,} files, {_mb(m['bytes'])}")
    out.append("- PostgreSQL rows: " + ", ".join(f"{k} {v:,}" for k, v in R["tables"].items()))
    if R["alerts"]:
        out += ["", _md_table(["severity", "alert", "count", "example"], [[a["severity"], a["kind"], a["n"], a["example"][:150]] for a in R["alerts"]])]
    out += ["", "## 2 Coverage", ""]
    for title, c in (("By website", R["by_website"]), ("By page type", R["by_type"]), ("By status", R["by_status"]),
                     ("Files by type", R["files_by_type"]), ("By fetch outcome", R["by_outcome"])):
        out.append(f"**{title}:** " + ", ".join(f"{k} {v:,}" for k, v in c.most_common()))
        out.append("")
    out.append(f"**Pages that needed JavaScript:** {len(R['js_pages'])} ({sum(1 for p in R['js_pages'] if p['rendered_location'])} rendered)")
    out += ["", "**Fallback by layout:**", ""] + ([_md_table(["layout", "pages", "examples"],
                                                            [[l, len(ps), ", ".join(p["key"] for p in ps[:4])] for l, ps in R["fallback_by_layout"]])]
                                                 if R["fallback_by_layout"] else ["none"])
    out += ["", f"**Redirects to a different page ID:** {len(R['redirects_new_id'])} — "
            + "; ".join(r["message"] for r in R["redirects_new_id"][:15]),
            f"**Duplicates stored as aliases:** {len(R['duplicates'])} · **pii_blocked:** {len(R['pii_pages'])}"]
    out += ["", "## 3 Key pages checklist", "", _md_table(["page", "expected", "result", "found"],
                                                         [[k["page"], k["expected"], k["result"], k["detail"]] for k in R["key_pages"]])]
    out += ["", "## 4 Not fetched, by reason", "", _md_table(
        ["reason", "URLs", "links", "examples"],
        [[v.get("label") or NOT_FETCHED_REASONS.get(k, k), v["urls"], v["links"], "; ".join(e["to_url"] for e in v["examples"][:3])]
         for k, v in sorted(R["not_fetched"].items(), key=lambda kv: -kv[1]["urls"])])]
    if R["subdomains"]:
        out += ["", "Other subdomains: " + ", ".join(f"{a} ({b})" for a, b in R["subdomains"])]
    out += ["", "## 5 Errors", ""]
    for kind, lst in sorted(R["errors"].items()):
        out.append(f"**{kind}** ({len(lst)}): " + "; ".join(f"{r['url']} (from {', '.join(r['linked_from'][:2]) or '?'})" for r in lst[:10]))
    if R["processing_errors"]:
        out.append(f"**pipeline errors** ({len(R['processing_errors'])}): " + "; ".join(f"{r['url']}: {r['message'][:100]}" for r in R["processing_errors"][:10]))
    if not R["errors"] and not R["processing_errors"]:
        out.append("No errors.")
    out += ["", "## 6 Validation flags", "", "Page outcomes: " + ", ".join(f"{k} {v}" for k, v in R["page_outcomes"].most_common()), ""]
    out += [_md_table(["table", "reason", "rows", "example"], [[r["table_name"], r["reason"], r["n"], r["example"]] for r in R["row_flags"][:60]])
            if R["row_flags"] else "No row flags."]
    out += ["", "## 7 How was this found?", "", "(Search any page in the HTML report.)", ""]
    for k in ("page:5546", "page:4666", "page:3172", "faculty:index", "downloads:1"):
        if k in R["chains"]:
            out.append(f"- {k}: " + " → ".join(c["key"] for c in R["chains"][k]))
    out += ["", "## 8 Problems and suggestions", "", _md_table(["rank", "problem", "suggestion"],
                                                               [[p["rank"], p["problem"], p["suggestion"]] for p in R["problems"]])
            if R["problems"] else "None found.", "", "## Scope and gaps", ""] + [f"- {n}" for n in SCOPE_NOTES]
    return "\n".join(out) + "\n"
