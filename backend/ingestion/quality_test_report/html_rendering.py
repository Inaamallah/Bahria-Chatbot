"""report.html: one self-contained file per page (plus a run index). Opens offline.

No external CSS/JS/fonts; images from the BU site are replaced with
placeholders so opening the report never contacts the server.
"""
from __future__ import annotations

import html
import json
import re
from collections import Counter
from typing import Any, Optional

from bs4 import BeautifulSoup

from ingestion.extract.html_pages import block_text
from ingestion.extract.text_cleaning import one_line
from ingestion.page_pipeline import PageResult

E = lambda s: html.escape("" if s is None else str(s))  # noqa: E731

CSS = """
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1b;--mute:#6b6b66;--line:#e2e1dc;--accent:#2455c3;
--ok:#1a7f37;--okbg:#e6f4ea;--warn:#9a6700;--warnbg:#fff4d6;--bad:#b42318;--badbg:#fde8e7;
--ins:#d7f5dd;--del:#fbd3d0;--hl:#fff1a8;--code:#f1f0ec}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#161615;--card:#1f1f1d;--ink:#ecebe6;
--mute:#a09f98;--line:#35342f;--accent:#8fb0ff;--ok:#6fd08c;--okbg:#17301f;--warn:#f0c14b;--warnbg:#342a10;
--bad:#ff8a80;--badbg:#3a1a18;--ins:#1d3b25;--del:#4a1f1c;--hl:#4a4212;--code:#2a2926}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1400px;margin:0 auto;padding:16px}
h1{font-size:22px;margin:8px 0}h2{font-size:18px;margin:28px 0 10px;padding-top:8px;border-top:1px solid var(--line)}
h3{font-size:15px;margin:16px 0 6px}a{color:var(--accent)}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin:10px 0}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:12px}.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
@media (max-width:900px){.grid2,.grid3{grid-template-columns:1fr}}
dl.kv{display:grid;grid-template-columns:max-content 1fr;gap:4px 14px;margin:0}dl.kv dt{color:var(--mute)}dl.kv dd{margin:0;overflow-wrap:anywhere}
.pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap}
.PASS,.ok{background:var(--okbg);color:var(--ok)}.FLAG,.warn{background:var(--warnbg);color:var(--warn)}
.QUARANTINE,.bad{background:var(--badbg);color:var(--bad)}.na{background:var(--code);color:var(--mute)}
.tag{display:inline-block;font:11px/1.6 ui-monospace,Consolas,monospace;background:var(--code);color:var(--mute);
padding:0 6px;border-radius:4px;margin-right:6px}
table.t{border-collapse:collapse;width:100%;font-size:13px}table.t th,table.t td{border:1px solid var(--line);padding:3px 6px;vertical-align:top;text-align:left}
table.t th{background:var(--code)}.scroll{overflow:auto;max-height:560px}
td.copied{background:var(--hl)}td.missing{background:var(--del)}td.ml{outline:2px dashed var(--warn);outline-offset:-2px}
.blk{border-left:3px solid var(--line);padding:4px 8px;margin:6px 0;white-space:pre-wrap;overflow-wrap:anywhere}
.blk.nav{opacity:.6;border-color:var(--warn)}.blk.heading{font-weight:600;border-color:var(--accent)}
.blk.ocr_line{border-color:#9b59b6}
.notkept{background:var(--hl);border-left:3px solid var(--bad);padding:6px 8px;margin:6px 0;white-space:pre-wrap}
.diff{white-space:pre-wrap;line-height:1.7;font-size:13px}.diff ins{background:var(--ins);text-decoration:none}
.diff del{background:var(--del)}.diff .eq{color:var(--mute)}
iframe{width:100%;height:640px;border:1px solid var(--line);border-radius:6px;background:#fff}
.muted{color:var(--mute)}.small{font-size:12px}code,pre{font-family:ui-monospace,Consolas,monospace;font-size:12px}
pre{background:var(--code);padding:8px;border-radius:6px;overflow:auto;max-height:400px;white-space:pre-wrap}
details>summary{cursor:pointer;font-weight:600;margin:6px 0}
ul.clean{margin:4px 0;padding-left:18px}.num{text-align:right;font-variant-numeric:tabular-nums}
nav.toc{position:sticky;top:0;background:var(--bg);padding:6px 0;border-bottom:1px solid var(--line);z-index:5;font-size:13px}
nav.toc a{margin-right:10px}.gap{border-left:3px solid var(--warn);background:var(--warnbg)}
"""

SECTIONS = [("summary", "1 Summary"), ("coverage", "2 Coverage"), ("leaks", "3 Leaks"), ("side", "4 Side by side"),
            ("second", "5 Second opinion"), ("tables", "6 Tables"), ("facts", "7 Facts"), ("chunks", "8 Chunks"),
            ("hygiene", "9 Hygiene"), ("checklist", "10 Review"), ("known", "Known answers"),
            ("details", "Pipeline details")]


def pill(outcome: Optional[str]) -> str:
    cls = {"PASS": "PASS", "PASS WITH FLAG": "FLAG", "QUARANTINE": "QUARANTINE", "FAIL": "bad", "match": "ok",
           "differs": "bad", "n/a": "na", "not tested": "na", True: "ok", False: "bad"}.get(outcome, "na")
    return f'<span class="pill {cls}">{E(outcome if outcome is not None else "n/a")}</span>'


def _offline_html(fragment: Optional[str]) -> str:
    if not fragment:
        return ""
    soup = BeautifulSoup(fragment, "lxml")
    for img in soup.find_all("img"):
        img.replace_with(soup.new_string(f"[image: {img.get('alt') or img.get('src', '')[-40:]}]"))
    for t in soup.find_all(["link", "script", "style", "iframe", "object", "embed", "video", "audio", "source"]):
        t.decompose()
    for t in soup.find_all(True):
        if t.get("style") and "url(" in t["style"]:
            del t["style"]
        if t.name == "a":
            t["target"] = "_blank"
    body = soup.body
    return "".join(str(c) for c in body.children) if body else str(soup)


def _grid_table(b: dict) -> str:
    meta = b.get("grid_meta", {})
    copied = {tuple(x) for x in meta.get("copied", [])}
    missing = {tuple(x) for x in meta.get("missing", [])}
    ml = {tuple(x) for x in meta.get("multiline", [])}
    h = ['<table class="t">']
    for t in b.get("title_rows") or []:
        h.append(f'<tr><th colspan="{max(1, len(b["header"]))}">{E(t)} <span class="tag">title row</span></th></tr>')
    h.append("<tr>" + "".join(f"<th>{E(x)}</th>" for x in b["header"]) + "</tr>")
    for i, row in enumerate(b["rows"]):
        cells = []
        for j, v in enumerate(row):
            cls = " ".join(c for c, s in (("copied", copied), ("missing", missing), ("ml", ml)) if (i, j) in s)
            cells.append(f'<td class="{cls}">{E(v).replace(chr(10), "<br>⏎ ")}</td>')
        h.append(f"<tr>{''.join(cells)}</tr>")
    h.append("</table>")
    return "".join(h)


def _block_html(b: dict) -> str:
    label = b["type"] + (f" h{b['level']}" if b["type"] == "heading" else "") + \
        (" (button)" if b.get("from") == "toggle" else "") + (f" · {b['nav_reason']}" if b.get("nav_reason") else "") + \
        (f" · p{b['page']}" if b.get("page") else "") + (f" · conf {b['confidence']}" if b.get("confidence") is not None else "") + \
        (f" · footnote {b['footnote_marker']}" if b.get("footnote_marker") else "")
    if b["type"] == "table":
        body = (f"<div class='small muted'>caption: {E(b.get('caption'))}</div>" if b.get("caption") else "") + \
            f'<div class="scroll">{_grid_table(b)}</div>'
        return f'<div class="blk table"><span class="tag">{E(b["id"])} {E(label)}</span>{body}</div>'
    if b["type"] == "list":
        body = "<ul class='clean'>" + "".join(f"<li>{E(i)}</li>" for i in b["items"]) + "</ul>"
        return f'<div class="blk list"><span class="tag">{E(b["id"])} {E(label)}</span>{body}</div>'
    return f'<div class="blk {E(b["type"])}"><span class="tag">{E(b["id"])} {E(label)}</span>{E(b.get("text", ""))}</div>'


def _diff_html(d: dict) -> str:
    out = []
    for op, text in d["ops"]:
        if op == "eq":
            w = text.split()
            t = text if len(w) <= 30 else " ".join(w[:12]) + " … " + " ".join(w[-12:])
            out.append(f'<span class="eq">{E(t)} </span>')
        elif op == "del":
            out.append(f"<del title='in the {E(d['label'])}, missing from the extraction'>{E(text)}</del> ")
        else:
            out.append(f"<ins title='in the extraction, not in the {E(d['label'])}'>{E(text)}</ins> ")
    return "".join(out)


def _fact_cells(f: dict) -> tuple[list[str], list[str]]:
    k = f.get("_kind")
    ok = lambda b: "✓" if b else "✗"  # noqa: E731
    if k == "fee_row":
        t_ok = None not in (f["per_credit_hour"], f["first_sem_credit_hours"], f["first_sem_tuition"]) and \
            f["per_credit_hour"] * f["first_sem_credit_hours"] == f["first_sem_tuition"]
        tot_ok = None not in (f["first_sem_tuition"], f["total_per_semester"]) and \
            f["first_sem_tuition"] + (f["misc_per_semester"] or 0) == f["total_per_semester"]
        n = lambda v: f"{v:,}" if isinstance(v, int) else "—"  # noqa: E731
        return (["programme (raw → name)", "campus", "yrs", "per cr hr", "cr hrs", "tuition", "misc", "total",
                 "rate×hrs=tuition", "tuition+misc=total"],
                [f"{f['programme_label_raw']} → {f['programme'] or '?'}" + (f"<br><span class='muted small'>{E(f['section'])}</span>" if f.get('section') else ""),
                 E(", ".join(f["campus_codes"]) or "—"), E(f["duration_years"]), n(f["per_credit_hour"]),
                 n(f["first_sem_credit_hours"]), n(f["first_sem_tuition"]), n(f["misc_per_semester"]),
                 n(f["total_per_semester"]), ok(t_ok), ok(tot_ok)])
    if k == "charge_row":
        return (["fee head", "amount", "raw", "split from ⏎ cell"],
                [E(f["fee_head"]), f"{f['amount']:,}" if f["amount"] is not None else "—", E(f["amount_raw"]),
                 "yes" if f["split_from_multiline"] else ""])
    d = f.get("date", {})
    dates = ", ".join(d.get("dates", [])) or "—"
    extra = []
    if k == "admission_plan_row":
        extra = [E(f.get("programme")), E(f.get("day_raw")), E(f.get("weekday_check"))]
    return (["campus (from)", "term", "activity", "raw date", "dates", "kind/status/qualifier", "timing"]
            + (["programme", "day", "weekday check"] if k == "admission_plan_row" else []),
            [f"{E(f.get('campus'))}<br><span class='muted small'>{E(f.get('campus_label_raw'))}</span>", E(f.get("term")),
             E(f.get("activity")), E(d.get("raw_text")), E(dates),
             E(f"{d.get('date_kind')} / {d.get('status')} / {d.get('qualifier') or '—'}" + ("" if d.get("year_known", True) else " / year unknown")),
             E(f.get("timing"))] + extra)


def _facts_table(facts: list[dict], rows_v: dict[int, dict], all_facts: list[dict]) -> str:
    if not facts:
        return "<p class='muted'>No parsed rows.</p>"
    groups: dict[str, list] = {}
    for f in facts:
        groups.setdefault(f.get("_kind"), []).append(f)
    out = []
    for kind, fs in groups.items():
        cols, _ = _fact_cells(fs[0])
        h = [f"<h3>{E(kind)} ({len(fs)})</h3><div class='scroll'><table class='t'><tr><th>#</th>"
             + "".join(f"<th>{E(c)}</th>" for c in cols) + "<th>outcome</th><th>reasons</th></tr>"]
        for f in fs:
            idx = all_facts.index(f)
            v = rows_v.get(idx, {})
            _, cells = _fact_cells(f)
            reasons = ", ".join(v.get("reasons", [])) + (" <span class='muted small'>" + E("; ".join(v.get("info", []))) + "</span>" if v.get("info") else "")
            h.append(f"<tr><td>{idx}<br><span class='muted small'>{E(f['table_block'])} r{f['row_index']}</span></td>"
                     + "".join(f"<td>{c}</td>" for c in cells) + f"<td>{pill(v.get('outcome'))}</td><td class='small'>{reasons}</td></tr>")
        h.append("</table></div>")
        out.append("".join(h))
    return "".join(out)


def render_page(pr: PageResult, a: dict, run: dict) -> str:
    fr = pr.fetch
    h: list[str] = []
    title = (pr.doc or {}).get("title") or pr.url
    h.append(f"<h1>{E(title)}</h1><p class='muted'>{E(pr.url)}</p>")
    h.append("<nav class='toc'>" + "".join(f"<a href='#{k}'>{E(v)}</a>" for k, v in SECTIONS) + "</nav>")
    if pr.error:
        h.append(f"<div class='card QUARANTINE'>Not processed: {E(pr.error)}</div>")
        h.append("<h3>Redirect chain</h3>" + _hops(fr.hops))
        return "".join(h)
    doc, cl, v = pr.doc, pr.classification, pr.validation
    counts = Counter(b["type"] for b in doc["blocks"])
    text_len = sum(len(block_text(b)) for b in doc["blocks"])
    st = pr.stability

    # 1 summary ---------------------------------------------------------
    stab = ("stable ✓" if st.get("stable") else "NOT stable ✗" if st.get("stable") is False else "—") + \
        (f" <span class='muted small'>({E(st.get('note'))})</span>" if st.get("note") else "")
    terms = ", ".join(f"{t['term']} ({t['status']})" for t in cl.terms) or "none found"
    h.append("<h2 id='summary'>1 · Summary</h2><div class='card'><dl class='kv'>")
    rows = [
        ("URL", E(pr.url)), ("Redirect chain", _hops(fr.hops)),
        ("Canonical key", f"<code>{E(pr.key)}</code> · doc_id <code>{E(doc['doc_id'])}</code>"),
        ("Content type", E(fr.content_type) + (" · raw reused from store" if fr.from_cache else " · freshly fetched")),
        ("Extraction method", E(doc["extraction"]["method"]) + f" · text source {E(doc['extraction']['text_source'])} · ocr {E(doc['extraction']['ocr'])}"),
        ("Page type", f"<b>{E(cl.page_type)}</b> score {cl.score} · runner-up {E(cl.runner_up)} {cl.runner_up_score}"
         + (" · <span class='pill bad'>pii_blocked</span>" if cl.pii_blocked else "")),
        ("Terms", E(terms) + f" · page term status {E(cl.term_status)} <span class='muted small'>(today {E(run['today'])}, Asia/Karachi)</span>"),
        ("Language", E(doc["language"])),
        ("Blocks", E(", ".join(f"{k} {n}" for k, n in counts.items())) + f" · text {text_len:,} chars"),
        ("Fingerprint", f"<code>{E(doc['extraction']['content_hash'][:23])}…</code> · {stab}"
         + (f" · changed since last run: {E(pr.fingerprint_changed)}" if pr.fingerprint_changed is not None else " · first time seen")),
        ("Warnings", "<br>".join(E(w) for w in doc["warnings"]) or "none"),
        ("Validation", pill(v.page_outcome) + (" · <b>needs one-time human approval</b> (first version of a new critical page)"
                                             if v.publish_gate.get("needs_one_time_human_approval") else "")
         + (f" · {E(v.publish_gate.get('production_note'))}" if v.publish_gate.get("production_note") else "")),
        ("What A8 would do", E(_a8(pr))),
    ]
    h.extend(f"<dt>{k}</dt><dd>{val}</dd>" for k, val in rows)
    h.append("</dl></div>")
    gaps = list(pr.not_tested) + _gaps(pr)
    if gaps:
        h.append("<div class='card gap'><b>Not tested / simplified on this page</b><ul class='clean'>"
                 + "".join(f"<li>{E(g)}</li>" for g in gaps) + "</ul></div>")
    probs = a.get("problems", [])
    h.append(f"<div class='card'><b>Problems on this page ({len(probs)})</b>, worst first"
             + ("<ol class='clean'>" + "".join(f"<li><span class='tag'>{E(p['category'])}</span>{E(p['problem'])}</li>" for p in probs) + "</ol>"
                if probs else "<p class='muted'>None found.</p>") + "</div>")

    # 2 coverage --------------------------------------------------------
    h.append("<h2 id='coverage'>2 · Coverage: was anything lost?</h2>")
    cov = a.get("coverage")
    if not cov:
        h.append("<p class='muted'>Not applicable (not an HTML page: the whole file is the content).</p>")
    else:
        h.append("<div class='card'><table class='t'><tr><th>label</th><th class='num'>blocks</th><th class='num'>words</th></tr>"
                 + "".join(f"<tr><td>{E(k)}</td><td class='num'>{n}</td><td class='num'>{cov['words'].get(k, 0)}</td></tr>"
                           for k, n in sorted(cov["counts"].items())) + "</table></div>")
        if cov["not_kept"]:
            h.append(f"<h3>Not kept anywhere ({len(cov['not_kept'])}) — text outside header, main and footer</h3>")
            h.extend(f"<div class='notkept'><span class='tag'>{E(r['type'])} · {r['words']} words</span>{E(r['text'])}</div>"
                     for r in cov["not_kept"])
        else:
            h.append("<p>✓ Every text block of the page is kept or was cut as header / footer / nav.</p>")
        h.append("<details><summary>All body text blocks with their label</summary><div class='scroll'>"
                 + "".join(f"<div class='blk'><span class='tag'>{E(r['label'])}</span>{E(one_line(r['text'])[:300])}</div>" for r in cov["rows"])
                 + "</div></details>")

    # 3 leaks -----------------------------------------------------------
    h.append("<h2 id='leaks'>3 · Leaks: did junk get in?</h2>")
    lk = a.get("leaks", [])
    h.append("<div class='card'>" + ("<p>✓ No footer canary, copyright, UAN, campus address, top-menu run, "
                                      "noise phrase, repeated block or script/CSS fragment in the kept text.</p>" if not lk else
                                      "<table class='t'><tr><th>kind</th><th>where</th></tr>"
                                      + "".join(f"<tr><td>{E(l['kind'])}</td><td>{E(l['detail'])}</td></tr>" for l in lk) + "</table>") + "</div>")

    # 4 side by side --------------------------------------------------
    h.append("<h2 id='side'>4 · Side by side</h2><div class='grid2'>")
    main_html = pr.html.main_html if pr.html else None
    if main_html:
        src = f"<!doctype html><meta charset='utf-8'><style>body{{font:13px system-ui;margin:8px}}table{{border-collapse:collapse}}td,th{{border:1px solid #ccc;padding:2px 4px}}</style>{_offline_html(main_html)}"
        h.append(f"<div><h3>Main box, from the saved HTML (scripts removed, images as placeholders)</h3>"
                 f"<iframe sandbox='allow-popups' srcdoc=\"{html.escape(src, quote=True)}\"></iframe></div>")
    elif pr.pdf:
        h.append(f"<div><h3>PDF text (PyMuPDF, all pages)</h3><pre>{E(pr.pdf.main_text[:60000])}</pre></div>")
    else:
        h.append("<div><h3>Main box</h3><p class='muted'>No main box on this page (fallback or image).</p></div>")
    h.append("<div><h3>Extracted blocks</h3><div class='scroll' style='max-height:640px'>"
             + "".join(_block_html(b) for b in doc["blocks"]) + "</div></div></div>")
    d = a.get("diff")
    if d:
        h.append(f"<h3>Word diff: {E(d['label'])} vs extracted text</h3>")
        if d.get("note"):
            h.append(f"<p class='muted'>{E(d['note'])}</p>")
        else:
            h.append(f"<p class='small'><del>missing from extraction</del> {d['missing']} words · "
                     f"<ins>extra in extraction</ins> {d['extra']} words · source {d['src_words']} words, extracted {d['ext_words']} words</p>"
                     f"<div class='card diff scroll'>{_diff_html(d)}</div>")

    # 5 second opinion ---------------------------------------------------
    h.append("<h2 id='second'>5 · Second opinion (trafilatura — a hint, not the truth)</h2>")
    so = a.get("second")
    if not so:
        h.append("<p class='muted'>Only run on HTML pages.</p>")
    else:
        h.append(f"<div class='card'>{so['pct_of_ours_in_theirs']}% of our words are also in trafilatura's text; "
                 f"{so['pct_of_theirs_in_ours']}% of trafilatura's words are in ours "
                 f"(ours {so['ours_words']:,} words, theirs {so['theirs_words']:,}).</div><div class='grid2'>"
                 f"<div><h3>Only trafilatura found ({len(so['only_theirs'])})</h3>"
                 + ("".join(f"<div class='notkept'>{E(t)}</div>" for t in so["only_theirs"]) or "<p class='muted'>nothing</p>")
                 + f"</div><div><h3>Only we found ({len(so['only_ours'])})</h3>"
                 + ("".join(f"<div class='blk'>{E(t[:400])}</div>" for t in so["only_ours"]) or "<p class='muted'>nothing</p>")
                 + (f"<p class='small muted'>Tables trafilatura did not reproduce: {E(', '.join(so['tables_only_ours']))}</p>" if so["tables_only_ours"] else "")
                 + "</div></div>")

    # 6 tables -----------------------------------------------------------
    h.append("<h2 id='tables'>6 · Tables</h2>")
    tabs = a.get("tables", [])
    if not tabs:
        h.append("<p class='muted'>No tables.</p>")
    rows_v = {r["index"]: r for r in v.rows}
    all_facts = (pr.parse or {}).get("facts", [])
    for t in tabs:
        b = t["block"]
        h.append(f"<div class='card'><h3>{E(b['id'])} · {len(b['rows'])} rows × {len(b['header'])} columns"
                 f"{' · parsed' if t['parsed'] else ''}</h3>"
                 + (f"<p class='small muted'>not parsed: {E(t['skip_reason'])}</p>" if t["skip_reason"] else "")
                 + "<p class='small'>Legend: <span class='tag' style='background:var(--hl)'>filled from a merged cell</span>"
                   "<span class='tag' style='background:var(--del)'>no cell in the HTML</span>"
                   "<span class='tag' style='outline:2px dashed var(--warn)'>line break inside the cell (⏎)</span></p>")
        if t["issues"]:
            h.append("<details open><summary>Row issues (" + str(len(t["issues"])) + ")</summary><table class='t'>"
                     "<tr><th>row</th><th>issue</th><th>detail</th></tr>"
                     + "".join(f"<tr><td>{i['row']}</td><td>{E(i['kind'])}</td><td>{E(i['detail'])}</td></tr>" for i in t["issues"])
                     + "</table></details>")
        h.append("<div class='grid2'>")
        h.append("<div><b>Raw HTML table, as a browser shows it</b><div class='scroll'>"
                 + (_offline_html(t["raw_html"]).replace("<table", "<table class='t'", 1) if t["raw_html"] else "<p class='muted'>(PDF / fallback table: no HTML)</p>")
                 + "</div></div>")
        h.append(f"<div><b>Grid after the grid builder</b><div class='scroll'>{_grid_table(b)}</div></div></div>")
        if t["facts"]:
            h.append("<b>Typed rows</b>" + _facts_table(t["facts"], rows_v, all_facts))
        h.append("</div>")

    # 7 facts ------------------------------------------------------------
    h.append("<h2 id='facts'>7 · Facts (Output 2) with validation</h2>")
    if pr.parse is None:
        h.append(f"<p class='muted'>{E(pr.parser_note)}</p>")
    else:
        p = pr.parse
        h.append(f"<div class='card small'>parser <b>{E(p['parser'])}</b> · rows {E(p['fact_kinds'])} · tables parsed {E(p['tables_parsed'])}"
                 + (f"<br>page flags: {E('; '.join(p['page_flags']))}" if p["page_flags"] else "")
                 + (f"<br>column map: <code>{E(json.dumps(p['column_map'], ensure_ascii=False))}</code>" if p["column_map"] else "")
                 + (f"<br>footnotes: {E(json.dumps(p['footnotes'], ensure_ascii=False))}" if p["footnotes"] else "")
                 + ("<br>notes: " + E("; ".join(p["notes"])) if p["notes"] else "") + "</div>")
        h.append(_facts_table(all_facts, rows_v, all_facts))
    h.append("<h3>Validation checks (6.9)</h3><table class='t'><tr><th>check</th><th>result</th><th>detail</th></tr>"
             + "".join(f"<tr><td>{E(c['check'])}</td><td>{pill(c['outcome']) if c['ran'] else pill('n/a')}</td><td>{E(c['detail'])}</td></tr>"
                       for c in v.checks) + "</table>")

    # 8 chunks ---------------------------------------------------------
    ch = a.get("chunks", [])
    h.append(f"<h2 id='chunks'>8 · Chunks ({len(ch)})</h2>")
    if pr.chunk_notes:
        h.append("<p class='small muted'>" + E(" · ".join(pr.chunk_notes)) + "</p>")
    for c in ch:
        fl = " ".join(f"<span class='pill {'warn' if 'end of page' in f else 'bad'}'>{E(f)}</span>" for f in c["flags"])
        h.append(f"<details class='card'><summary>{E(c['chunk_id'])} · {E(c['kind'])} · {c['body_words']} words {fl}"
                 f"<div class='small muted'>{E(c['breadcrumb'])}</div></summary><pre>{E(c['text'])}</pre>"
                 f"<div class='small muted'>meta: {E(json.dumps(c['meta'], ensure_ascii=False))}"
                 f"{' · embedding ✓' if c.get('has_embedding') else ''}</div></details>")

    # 9 hygiene ----------------------------------------------------------
    h.append("<h2 id='hygiene'>9 · Text hygiene</h2><table class='t'><tr><th>check</th><th>result</th><th>detail</th></tr>"
             + "".join(f"<tr><td>{E(x['check'])}</td><td>{pill(x['result'])}</td><td>{E(x['detail'])}</td></tr>" for x in a.get("hygiene", []))
             + "</table>")

    # 10 checklist -------------------------------------------------------
    heads = [f"{'  ' * ((b.get('level') or 3) - 1)}{b['text']}" for b in doc["blocks"] if b["type"] == "heading"][:25]
    dates = [f["date"]["raw_text"] + " → " + ", ".join(f["date"]["dates"] or [f["date"]["status"]])
             for f in all_facts if isinstance(f.get("date"), dict)][:12]
    h.append("<h2 id='checklist'>10 · Your review checklist</h2><div class='card'>")
    for q, hint in [
        ("Are the headings in the right place?", "Heading order found:\n" + ("\n".join(heads) or "(no headings)")),
        ("Are the tables readable?", f"{len(tabs)} table(s); compare the raw and grid views in section 6."),
        ("Is anything important missing?", "Check section 2 (not kept anywhere), the word diff in 4, and 'only trafilatura found' in 5."),
        ("Are the dates right?", "\n".join(dates) or "No parsed dates on this page."),
    ]:
        h.append(f"<label style='display:block;margin:8px 0'><input type='checkbox'> <b>{E(q)}</b></label><pre>{E(hint)}</pre>")
    h.append("</div>")

    # known answers --------------------------------------------------------
    h.append("<h2 id='known'>Known answers (guide Appendix A, observed 23 Sep 2026)</h2>")
    ka = a.get("known", [])
    if not ka:
        h.append("<p class='muted'>No known answer covers this page.</p>")
    else:
        h.append("<p class='small muted'>The site may have changed since 23 Sep 2026. A difference is reported, not forced to match.</p>"
                 "<table class='t'><tr><th>page</th><th>check</th><th>expected</th><th>observed</th><th>status</th></tr>"
                 + "".join(f"<tr><td>{E(k['page'])}</td><td>{E(k['check'])}</td><td>{E(k['expected'])}</td><td>{E(k['observed'])}</td><td>{pill(k['status'])}</td></tr>" for k in ka)
                 + "</table>")

    # pipeline details -------------------------------------------------------
    h.append("<h2 id='details'>Pipeline details</h2>")
    sig = "".join(f"<tr><td>{E(t)}</td>" + "".join(f"<td class='num'>{s.get(k, 0):g}</td>" for k in ("title_words", "body_words", "table_shape", "url_hint"))
                  + f"<td class='num'><b>{sum(s.values()):g}</b></td></tr>"
                  for t, s in sorted(cl.signals.items(), key=lambda x: -sum(x[1].values())))
    h.append("<details class='card' open><summary>A4 classification signals</summary><table class='t'><tr><th>type</th><th>title words</th>"
             "<th>body words</th><th>table shape</th><th>URL hint</th><th>total</th></tr>" + sig + "</table>"
             + (f"<p class='small'>{E('; '.join(cl.notes))}</p>" if cl.notes else "")
             + (f"<p class='small'>personal data: {E('; '.join(cl.pii_reasons))}</p>" if cl.pii_reasons else "") + "</details>")
    if pr.html:
        sf = pr.html.safety
        h.append("<details class='card'><summary>A3 template rule and safety checks</summary><table class='t'>"
                 + "".join(f"<tr><td>{E(k)}</td><td>{pill(bool(v2))}</td></tr>" for k, v2 in sf.items()) + "</table>"
                 + (f"<p class='small'>{E('; '.join(pr.html.notes))}</p>" if pr.html.notes else "")
                 + f"<p class='small'>Removed before extraction: {len(pr.html.junk_removed)} script/style/iframe/noscript element(s). "
                   f"Repetition check: {E(pr.repetition)}</p></details>")
    if st.get("diff"):
        h.append("<details class='card' open><summary>Stability: what changed between the two fetches</summary><pre>"
                 + E("\n".join(st["diff"])) + "</pre></details>")
    if pr.js:
        h.append("<details class='card' open><summary>JavaScript</summary><pre>" + E(json.dumps(
            {k: v2 for k, v2 in pr.js.items() if k != "static"}, indent=2, ensure_ascii=False)) + "</pre>"
            + (("<h3>Static extraction (before rendering)</h3>" + "".join(_block_html(b) for b in pr.js["static"]["blocks"]))
               if pr.js.get("static") else "") + "</details>")
    if pr.embedded_images:
        h.append("<details class='card' open><summary>Images in the main box (" + str(len(pr.embedded_images)) + ")</summary><table class='t'>"
                 "<tr><th>image</th><th>status</th><th>quick-check words</th><th>mean conf</th></tr>"
                 + "".join(f"<tr><td class='small'>{E(i['src'])}<br>alt: {E(i.get('alt'))}</td><td>{E(i.get('status'))}</td>"
                           f"<td>{E(', '.join(i.get('words') or []))}</td><td>{E(i.get('mean_conf'))}</td></tr>" for i in pr.embedded_images)
                 + "</table></details>")
    if pr.pdf:
        h.append("<details class='card' open><summary>PDF</summary><dl class='kv'>"
                 f"<dt>metadata</dt><dd>{E(json.dumps(pr.pdf.metadata, ensure_ascii=False))}</dd>"
                 f"<dt>pages</dt><dd>{pr.pdf.page_count} ({pr.pdf.pages_with_text} with a text layer)</dd></dl>"
                 "<h3>PyMuPDF vs pdfplumber tables</h3>"
                 + ("".join(f"<p><b>page {c['page']}</b>: PyMuPDF {c['pymupdf_tables']}, pdfplumber {c['pdfplumber_tables']} table(s)"
                            + ("<ul class='clean'>" + "".join(f"<li>{E(x)}</li>" for x in c["differences"]) + "</ul>" if c["differences"] else " — agree ✓")
                            + "</p>" for c in pr.pdf.table_comparison) or "<p class='muted'>no tables found by either</p>")
                 + "</details>")
    return "".join(h)


def _hops(hops: list[dict]) -> str:
    if not hops:
        return "—"
    return "<br>".join(f"{E(x.get('status'))} {E(x['url'])}" + (f" → {E(x.get('location'))}" if x.get("location") else "") for x in hops)


def _a8(pr: PageResult) -> str:
    v = pr.validation
    if pr.fingerprint_changed is False:
        return "Nothing: the fingerprint is unchanged, so production stops at A2."
    if not v.searchable:
        return "Save title and link only; never searchable (personal data)."
    if v.page_outcome == "QUARANTINE":
        return "Hold in quarantine for an admin; the old verified version keeps serving."
    if v.publish_gate.get("needs_one_time_human_approval"):
        return "Hold for the one-time human approval (first version of a new critical page), then publish."
    if v.page_outcome == "PASS WITH FLAG":
        return "Publish; answers from flagged rows add 'please confirm with Admissions'."
    return "Publish the new version after the smoke test."


def _gaps(pr: PageResult) -> list[str]:
    g = ["A8 publish and the A9 admin console are not built; the summary says what A8 would do."]
    if pr.repetition.get("note"):
        g.append(f"Repetition check (menus seen on most pages → nav): {pr.repetition['note']}.")
    if pr.parser_note:
        g.append(pr.parser_note)
    if pr.html is not None:
        g.append("Footer campus addresses are cut, but saving them once as contact rows (contacts.py) is not built yet.")
    if pr.doc and pr.doc.get("language") == "en":
        g.append("Language: lingua has no Roman Urdu model, so Roman Urdu text would show as 'en'.")
    return g


def document(title: str, body: str) -> str:
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{E(title)}</title><style>{CSS}</style></head><body><main>{body}</main></body></html>")


def render_index(run: dict, rows: list[dict]) -> str:
    h = [f"<h1>Extraction quality · run {E(run['run_id'])}</h1><p class='muted'>today {E(run['today'])} (Asia/Karachi) · "
         f"{len(rows)} URL(s) · options {E(run['options'])}</p>"]
    if run.get("tools"):
        h.append("<div class='card gap'><b>Tools</b><ul class='clean'>" + "".join(f"<li>{E(t)}</li>" for t in run["tools"]) + "</ul></div>")
    h.append("<table class='t'><tr><th>key</th><th>page type</th><th>extraction</th><th class='num'>blocks</th><th class='num'>tables</th>"
             "<th class='num'>rows parsed</th><th>outcome</th><th class='num'>problems</th><th>worst problem</th></tr>")
    for r in rows:
        h.append(f"<tr><td><a href='{E(r['href'])}'>{E(r['key'])}</a><br><span class='small muted'>{E(r['url'])}</span></td>"
                 f"<td>{E(r['page_type'])}</td><td>{E(r['method'])}</td><td class='num'>{r['blocks']}</td><td class='num'>{r['tables']}</td>"
                 f"<td class='num'>{r['rows']}</td><td>{pill(r['outcome']) if r['outcome'] else '—'}</td><td class='num'>{r['problems']}</td>"
                 f"<td class='small'>{E(r['worst'])}</td></tr>")
    h.append("</table>")
    return document(f"Extraction quality {run['run_id']}", "".join(h))
