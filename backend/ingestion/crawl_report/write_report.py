"""Render the crawl report for one run: a self-contained HTML page plus a Markdown version.

Written for anyone checking a crawl, not only developers: every visited link in full, whether it was
parsed, and in plain words why not.
"""
from __future__ import annotations

import html
from datetime import timedelta
from pathlib import Path
from typing import Optional

from ingestion import settings
from ingestion.crawl_report.report_data import STATUSES, fact_count, gather

E = lambda s: html.escape("" if s is None else str(s))  # noqa: E731

CSS = """
:root{--bg:#f6f6f3;--card:#fff;--ink:#1c1c1a;--mute:#66665f;--line:#e3e2dc;--accent:#2455c3;--head:#fafaf7;
--yes:#1a7f37;--yesbg:#e6f4ea;--warn:#8a5a00;--warnbg:#fff3d1;--no:#55554f;--nobg:#eeeee9;--bad:#b42318;--badbg:#fde8e7}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#161615;--card:#1f1f1d;--ink:#ecebe6;--mute:#a3a29b;
--line:#34332f;--accent:#8fb0ff;--head:#252522;--yes:#6fd08c;--yesbg:#16301f;--warn:#f0c060;--warnbg:#3a2f12;--no:#c4c3bb;
--nobg:#2c2c29;--bad:#ff8a80;--badbg:#3d1a17}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1280px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:26px;margin:0 0 4px}
h2{font-size:19px;margin:36px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--line)}
p{margin:6px 0}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
.muted{color:var(--mute)}.small{font-size:13px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:14px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.card .n{font-size:28px;font-weight:650;line-height:1.1}
.card .l{font-size:13px;color:var(--mute)}
.box{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 16px;margin:10px 0}
.box ul{margin:4px 0;padding-left:20px}
.pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12.5px;font-weight:600;white-space:nowrap}
.pill.yes{background:var(--yesbg);color:var(--yes)}.pill.empty{background:var(--warnbg);color:var(--warn)}
.pill.no{background:var(--nobg);color:var(--no)}.pill.failed{background:var(--badbg);color:var(--bad)}
.wrap{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;width:100%}
th,td{text-align:left;vertical-align:top;padding:8px 10px;border-bottom:1px solid var(--line)}
th{background:var(--head);font-size:13px;color:var(--mute);font-weight:600;position:sticky;top:0}
tr:last-child td{border-bottom:none}
td.url{overflow-wrap:anywhere;min-width:260px;max-width:460px}
td.num{text-align:right;white-space:nowrap;color:var(--mute)}
.final{font-size:13px;color:var(--mute)}
.notes{margin:4px 0 0;padding-left:18px;font-size:13px;color:var(--warn)}
.legend{display:grid;grid-template-columns:auto 1fr;gap:6px 12px;align-items:baseline;font-size:14px}
.filters{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:12px 0}
.filters button{font:inherit;font-size:13.5px;border:1px solid var(--line);background:var(--card);color:var(--ink);
border-radius:999px;padding:4px 12px;cursor:pointer}
.filters button[aria-pressed=true]{background:var(--ink);color:var(--card);border-color:var(--ink)}
.filters input{font:inherit;flex:1 1 220px;min-width:0;padding:6px 10px;border:1px solid var(--line);border-radius:8px;
background:var(--card);color:var(--ink)}
.more{display:flex;justify-content:center;margin:10px 0}
.more button{font:inherit;font-size:14px;font-weight:600;border:1px solid var(--line);background:var(--card);color:var(--accent);
border-radius:999px;padding:6px 18px;cursor:pointer}
details.rest summary{cursor:pointer;color:var(--accent);font-size:13.5px;margin-top:2px}
"""

PILL_CLASS = {"parsed": "yes", "parsed_nothing_found": "empty", "failed": "failed"}

# Long lists start with this many rows; a button (tables) or a drop-down arrow (lists in a cell) shows the rest.
SHOW_FIRST = 10

FILTER_SCRIPT = """
const LIMIT=%d,rows=[...document.querySelectorAll('#links tbody tr')],btns=[...document.querySelectorAll('.filters button')],
q=document.getElementById('search'),shown=document.getElementById('shown'),more=document.getElementById('more');
let status='all',expanded=false;
function apply(){const t=q.value.trim().toLowerCase();let n=0;for(const r of rows){const ok=(status==='all'||r.dataset.s===status)
&&(!t||r.textContent.toLowerCase().includes(t));r.hidden=!ok||(!expanded&&n>=LIMIT);if(ok)n++}
const v=expanded?n:Math.min(n,LIMIT);shown.textContent=v<n?v+' of '+n:n;more.hidden=n<=LIMIT;
more.textContent=expanded?'Show fewer \\u25B4':'Show all '+n+' \\u25BE'}
btns.forEach(b=>b.onclick=()=>{status=b.dataset.s;btns.forEach(x=>x.setAttribute('aria-pressed',x===b));apply()});
q.oninput=apply;
more.onclick=()=>{expanded=!expanded;apply();if(!expanded)document.getElementById('links').scrollIntoView({block:'start'})};
apply();
""" % SHOW_FIRST


def write_crawl_report(db, run_id: int, out_root: Path = Path("reports")) -> Path:
    R = gather(db, run_id)
    run = R["run"]
    folder = out_root / f"crawl-{run['started_at'].astimezone(settings.TZ):%Y-%m-%d}_{run_id}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "crawl-report.html").write_text(render_html(R), encoding="utf-8")
    (folder / "crawl-report.md").write_text(render_md(R), encoding="utf-8")
    return folder


# --- words shared by both versions -------------------------------------------------------------------

def _duration(d: Optional[timedelta]) -> str:
    if d is None:
        return "not finished"
    minutes = round(d.total_seconds() / 60)
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60} min"


def run_line(R: dict) -> str:
    run = R["run"]
    started = run["started_at"].astimezone(settings.TZ)
    ended = run["ended_at"].astimezone(settings.TZ) if run["ended_at"] else None
    when = f"{started:%d %b %Y, %H:%M}" + (f"–{ended:%H:%M}" if ended and ended.date() == started.date()
                                           else f" – {ended:%d %b %Y, %H:%M}" if ended else "") + " PKT"
    how = {"completed": "Finished: every link found was visited",
           "stopped": "Stopped early", "paused": "Paused", "running": "Still running"}.get(run["status"], run["status"])
    return f"{when} · took {_duration(R['duration'])} · {how}" + (f": {run['stop_reason']}" if run["stop_reason"] else "")


def in_short(R: dict) -> str:
    c, total = R["counts"], len(R["links"])
    not_parsed = total - c["parsed"] - c["parsed_nothing_found"] - c["failed"]
    return (f"The crawl visited {total:,} links. {c['parsed']:,} were parsed and gave facts, "
            f"{c['parsed_nothing_found']:,} were parsed but nothing was found, and {not_parsed:,} were not parsed "
            f"(text saved only, personal data, duplicates or skipped on purpose)."
            + (f" {c['failed']:,} could not be downloaded." if c["failed"] else ""))


def needs_a_look(R: dict) -> list[str]:
    c, out = R["counts"], []
    if c["failed"]:
        out.append(f"{c['failed']:,} link(s) could not be downloaded (see “Failed”).")
    if c["parsed_nothing_found"]:
        out.append(f"{c['parsed_nothing_found']:,} page(s) were parsed but nothing was found in them "
                   "(see “Parsed, nothing found”).")
    with_notes = sum(1 for l in R["links"] if l["notes"])
    if with_notes:
        out.append(f"{with_notes:,} page(s) have a warning under Details (for example missing values or scanned text).")
    return out


def summary_cards(R: dict) -> list[tuple[str, int]]:
    c = R["counts"]
    return [("Links visited", len(R["links"])), ("Parsed, facts found", c["parsed"]),
            ("Parsed, nothing found", c["parsed_nothing_found"]), ("Text saved only", c["text_only"]),
            ("Personal data (title and link only)", c["personal_data"]),
            ("Duplicates and repeat links", c["duplicate"] + c["same_page"]),
            ("Not downloaded", c["not_downloaded"]), ("Failed", c["failed"])]


def not_followed_line(R: dict) -> str:
    return " · ".join(f"{n:,} {label}" for label, n in R["not_followed"])


# --- HTML --------------------------------------------------------------------------------------------

def _a(url: Optional[str]) -> str:
    if not url:
        return ""
    return f"<a href='{E(url)}'>{E(url)}</a>" if url.startswith(("http://", "https://")) else E(url)


def _cell_list(items: list[str]) -> str:
    """Lines in a table cell: the first SHOW_FIRST, the rest behind a drop-down arrow."""
    rest = items[SHOW_FIRST:]
    return "<br>".join(items[:SHOW_FIRST]) + (
        f"<details class='rest'><summary>Show {len(rest):,} more</summary>{'<br>'.join(rest)}</details>" if rest else "")


def render_html(R: dict) -> str:
    run, h = R["run"], []
    h.append(f"<h1>Crawl report · run {run['id']}</h1><p class='muted'>{E(run_line(R))}</p>")

    # 1 summary
    h.append("<h2>1 · Summary</h2><div class='cards'>" + "".join(
        f"<div class='card'><div class='n'>{n:,}</div><div class='l'>{E(label)}</div></div>"
        for label, n in summary_cards(R) if n or label == "Links visited") + "</div>")
    h.append(f"<p>{E(in_short(R))}</p>")
    look = needs_a_look(R)
    if look:
        h.append("<div class='box'><b>Needs a look</b><ul>" + "".join(f"<li>{E(x)}</li>" for x in look) + "</ul></div>")
    if R["not_followed"]:
        h.append(f"<p class='small muted'>Links found but not followed on purpose (distinct URLs): "
                 f"{E(not_followed_line(R))}.</p>")

    # 2 facts
    h.append("<h2>2 · Facts collected</h2>")
    if R["facts"]:
        rows = "".join(
            f"<tr><td>{E(fact_count(f['kind'], f['n']).split(' ', 1)[1].capitalize())}</td><td class='num'>{f['n']:,}</td>"
            f"<td>" + _cell_list([f"<a href='{E(p['url'])}'>{E(p['title'] or p['url'])}</a> "
                                  f"<span class='muted'>({p['n']:,})</span>" for p in f["pages"]]) + "</td></tr>"
            for f in R["facts"])
        h.append("<div class='wrap'><table><thead><tr><th>What</th><th>How many</th><th>Read from</th></tr></thead>"
                 f"<tbody>{rows}</tbody></table></div>")
    else:
        h.append("<p>No facts were read out in this run.</p>")

    # 3 every link
    h.append(f"<h2>3 · Every link visited ({len(R['links']):,})</h2>")
    h.append("<div class='box'><b>What “Parsed?” means</b><div class='legend' style='margin-top:8px'>" + "".join(
        f"<span><span class='pill {PILL_CLASS.get(s, 'no')}'>{E(label)}</span></span><span>{E(meaning)}</span>"
        for s, (_, label, meaning) in STATUSES.items() if R["counts"][s]) + "</div></div>")
    h.append("<div class='filters' role='group' aria-label='Filter links'>"
             f"<button data-s='all' aria-pressed='true'>All ({len(R['links']):,})</button>" + "".join(
                 f"<button data-s='{s}' aria-pressed='false'>{E(label)} ({R['counts'][s]:,})</button>"
                 for s, (_, label, _) in STATUSES.items() if R["counts"][s])
             + "<input id='search' type='search' placeholder='Search links, titles, details…'>"
             "<span class='small muted'>showing <b id='shown'>" + f"{len(R['links']):,}</b></span></div>")
    body = []
    for l in R["links"]:
        answer = STATUSES[l["status"]][0]
        final = f"<div class='final'>ended at {_a(l['final_url'])}</div>" if l["final_url"] else ""
        details = E(l["result"]) + (f" {_a(l['result_link'])}" if l["result_link"] else "")
        if l["notes"]:
            details += "<ul class='notes'>" + "".join(f"<li>{E(n)}</li>" for n in l["notes"]) + "</ul>"
        body.append(f"<tr data-s='{l['status']}'><td class='num'>{l['n']}</td><td class='url'>{_a(l['url'])}{final}</td>"
                    f"<td>{E(l['title'] or '—')}</td><td>{E(l['type'] or '—')}</td>"
                    f"<td><span class='pill {PILL_CLASS.get(l['status'], 'no')}'>{E(answer)}</span></td><td>{details}</td></tr>")
    h.append("<div class='wrap'><table id='links'><thead><tr><th>#</th><th>Link</th><th>Title</th><th>Type</th>"
             f"<th>Parsed?</th><th>Details</th></tr></thead><tbody>{''.join(body)}</tbody></table></div>"
             "<div class='more'><button id='more' type='button' hidden></button></div>")
    h.append(f"<script>{FILTER_SCRIPT}</script>")
    return document(f"Crawl report run {run['id']}", "".join(h))


def document(title: str, body: str) -> str:
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{E(title)}</title><style>{CSS}</style></head><body><main>{body}</main></body></html>")


# --- Markdown ------------------------------------------------------------------------------------------

def _md_table(headers: list[str], rows: list[list]) -> str:
    esc = lambda s: str("" if s is None else s).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    return "\n".join(["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
                     + ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows])


def render_md(R: dict) -> str:
    run = R["run"]
    out = [f"# Crawl report · run {run['id']}", "", run_line(R), "", "## 1 Summary", "",
           _md_table(["", "Links"], [[label, f"{n:,}"] for label, n in summary_cards(R) if n or label == "Links visited"]),
           "", in_short(R)]
    look = needs_a_look(R)
    if look:
        out += ["", "**Needs a look**", ""] + [f"- {x}" for x in look]
    if R["not_followed"]:
        out += ["", f"Links found but not followed on purpose (distinct URLs): {not_followed_line(R)}."]

    out += ["", "## 2 Facts collected", ""]
    out.append(_md_table(["What", "How many", "Read from"], [
        [fact_count(f["kind"], f["n"]).split(" ", 1)[1].capitalize(), f"{f['n']:,}",
         _md_cell_list([f"{p['title'] or 'untitled'} ({p['n']:,}) {p['url']}" for p in f["pages"]])] for f in R["facts"]])
               if R["facts"] else "No facts were read out in this run.")

    out += ["", f"## 3 Every link visited ({len(R['links']):,})", "", "What “Parsed?” means:", ""]
    out += [f"- **{label}**: {meaning}" for s, (_, label, meaning) in STATUSES.items() if R["counts"][s]]
    headers = ["#", "Link", "Title", "Type", "Details"]
    for s, (_, label, _) in STATUSES.items():
        group = [[l["n"], l["url"] + (f" (ended at {l['final_url']})" if l["final_url"] else ""), l["title"] or "—",
                  l["type"] or "—", l["result"] + (f" {l['result_link']}" if l["result_link"] else "")
                  + "".join(f" · ⚠ {n}" for n in l["notes"])] for l in R["links"] if l["status"] == s]
        if not group:
            continue
        out += ["", f"### {label} ({len(group):,})", "", _md_table(headers, group[:SHOW_FIRST])]
        if group[SHOW_FIRST:]:
            out += ["", f"<details><summary>Show all {len(group):,} (the other {len(group) - SHOW_FIRST:,})</summary>", "",
                    _md_table(headers, group[SHOW_FIRST:]), "", "</details>"]
    return "\n".join(out) + "\n"


def _md_cell_list(items: list[str]) -> str:
    rest = items[SHOW_FIRST:]
    return "; ".join(items[:SHOW_FIRST]) + (
        f" <details><summary>Show {len(rest):,} more</summary>{'<br>'.join(rest)}</details>" if rest else "")
