"""The readable export: exports/<date>/, one folder per page, to browse what was collected.

Folders use the same names as the raw files in MinIO:
    exports/<date>/<website>/<section>/<title-slug>__<page-key>/
        extracted.md      the extracted document (Output 1)
        facts.json        the parse summary and the fact rows of the latest version
        validation.json   every validation check and each row's outcome (flags only)
        removed.md        what extraction cut (header, footer, menus, text kept nowhere)
    exports/<date>/index.html   every page, with filters by type and status

Everything comes from PostgreSQL (the latest version of each page); nothing is fetched.
"""
from __future__ import annotations

import html
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from database.storage.readable_paths import page_folder

from ingestion import settings
from ingestion.readable_markdown import extracted_md

FACT_TABLES = ["fee_row", "allied_charge", "calendar_event", "offering", "eligibility_rule", "faculty_member", "contact"]
MAX_PATH = 250          # Windows paths longer than ~260 characters fail without long-path support
E = lambda s: html.escape("" if s is None else str(s))  # noqa: E731


def _json_default(o):
    if isinstance(o, (datetime, date)):
        return o.isoformat()
    if isinstance(o, Decimal):
        return float(o)
    return str(o)


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, default=_json_default)


def _folder(root: Path, p: dict) -> Path:
    rel = page_folder(p["website"], p["section"], p["title_slug"], p["key"])
    path = root / rel
    too_long = len(str(path.resolve())) + len("/validation.json") - MAX_PATH
    if too_long > 0:           # keep the page key, shorten the title part of the folder name
        slug = p["title_slug"][:max(8, len(p["title_slug"]) - too_long)].rstrip("-")
        path = root / page_folder(p["website"], p["section"], slug, p["key"])
    return path


def export(db, out_root: Path = Path("exports"), today: date | None = None) -> Path:
    today = today or datetime.now(settings.TZ).date()
    root = out_root / today.isoformat()
    root.mkdir(parents=True, exist_ok=True)
    pages = db.q("SELECT p.*, v.version, v.extracted_document, v.parse_summary, v.parser_note, v.validation, "
                 "v.validation_outcome, v.removed_report_md, v.extraction_method, v.fetched_at, v.final_url "
                 "FROM page p LEFT JOIN page_version v ON v.page_key = p.key AND v.is_latest ORDER BY p.key")
    facts: dict[tuple, dict[str, list]] = {}
    for t in FACT_TABLES:
        for r in db.q(f"SELECT f.* FROM {t} f JOIN page_version v ON v.page_key = f.page_key "
                      f"AND v.version = f.page_version AND v.is_latest ORDER BY f.page_key, f.fact_number"):
            facts.setdefault((r["page_key"], r["page_version"]), {}).setdefault(t, []).append(r)
    rows = []
    for p in pages:
        folder = _folder(root, p)
        entry = {"key": p["key"], "title": p["title"], "type": p["page_type"] or "(none)", "status": p["status"],
                 "outcome": p["fetch_outcome"] or "ok", "validation": p["validation_outcome"] or "",
                 "website": p["website"], "section": p["section"], "duplicate_of": p["duplicate_of"],
                 "pii": p["pii_blocked"], "url": p["final_url"] or p["found_via_url"], "href": None}
        if p["version"] is not None and not p["duplicate_of"]:
            folder.mkdir(parents=True, exist_ok=True)
            doc = p["extracted_document"]
            if doc:
                # personal-data pages and images keep a reduced document: fill the fields extracted.md shows
                doc = {"language": None, "warnings": [], **doc,
                       "source": {"url": p["found_via_url"], "final_url": p["final_url"], **(doc.get("source") or {})},
                       "extraction": {"method": "", "text_source": "", "ocr": False, **(doc.get("extraction") or {})}}
            text = extracted_md(doc) if doc and doc.get("blocks") is not None \
                else f"# {p['title'] or p['key']}\n\nNo extracted document ({p['fetch_outcome']}).\n"
            if doc and doc.get("pii_blocked"):
                text += "\n" + doc.get("note", "Personal data: only the title, link and fingerprint are kept.") + "\n"
            (folder / "extracted.md").write_text(text, encoding="utf-8")
            (folder / "facts.json").write_text(_dump({"parser_note": p["parser_note"], **(p["parse_summary"] or {}),
                                                      "facts": facts.get((p["key"], p["version"]), {})}), encoding="utf-8")
            (folder / "validation.json").write_text(_dump(p["validation"] or {"note": "not validated (no extracted document)"}),
                                                    encoding="utf-8")
            (folder / "removed.md").write_text(p["removed_report_md"] or f"# Removed from {p['key']}\n\n"
                                               + ("Personal data: nothing is kept but the title, link and fingerprint.\n"
                                                  if p["pii_blocked"] else "Not an HTML page: nothing is cut; the whole "
                                                                           "file is the content.\n"), encoding="utf-8")
            entry["href"] = folder.relative_to(root).as_posix() + "/extracted.md"
        rows.append(entry)
    (root / "index.html").write_text(index_html(rows, today), encoding="utf-8")
    return root


def index_html(rows: list[dict], today: date) -> str:
    types = sorted({r["type"] for r in rows})
    statuses = sorted({r["status"] for r in rows})
    data = json.dumps(rows, ensure_ascii=False, default=_json_default)
    from ingestion.quality_test_report.html_rendering import CSS
    return f"""<!doctype html><html lang='en'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'><title>BU pages export</title><style>{CSS}</style></head>
<body><main><h1>BU website: everything collected</h1>
<p class='muted'>Export of {today.isoformat()} · {len(rows):,} pages and files · each link opens the page's extracted.md
(its folder also has facts.json, validation.json and removed.md).</p>
<div class='card'>Type <select id='ft'><option value=''>all</option>{''.join(f"<option>{E(t)}</option>" for t in types)}</select>
 Status <select id='fs'><option value=''>all</option>{''.join(f"<option>{E(s)}</option>" for s in statuses)}</select>
 Search <input id='fq' placeholder='key or title'> <span id='n' class='muted'></span></div>
<div class='scroll' style='max-height:none'><table class='t'><thead><tr><th>page</th><th>title</th><th>type</th><th>status</th>
<th>fetch</th><th>validation</th><th>folder</th></tr></thead><tbody id='rows'></tbody></table></div>
<script>
const R={data};
const e=s=>(s==null?'':String(s)).replace(/&/g,'&amp;').replace(/</g,'&lt;');
function draw(){{const t=ft.value,s=fs.value,q=fq.value.toLowerCase();
const f=R.filter(r=>(!t||r.type===t)&&(!s||r.status===s)&&(!q||(r.key+' '+(r.title||'')).toLowerCase().includes(q)));
n.textContent=f.length+' shown';
rows.innerHTML=f.slice(0,3000).map(r=>'<tr><td><code>'+e(r.key)+'</code>'+(r.url?'<br><a class=small href="'+e(r.url)+'">source</a>':'')+
'</td><td>'+e(r.title)+(r.pii?' <span class="pill bad">pii_blocked</span>':'')+'</td><td>'+e(r.type)+'</td><td>'+e(r.status)+
'</td><td>'+e(r.outcome)+(r.duplicate_of?'<br>same as '+e(r.duplicate_of):'')+'</td><td>'+e(r.validation)+'</td><td>'+
(r.href?'<a href="'+e(r.href)+'">'+e(r.website+'/'+r.section)+'</a>':'—')+'</td></tr>').join('');}}
[ft,fs].forEach(x=>x.onchange=draw);fq.oninput=draw;draw();
</script></main></body></html>"""
