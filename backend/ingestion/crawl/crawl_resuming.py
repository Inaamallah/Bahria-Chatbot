"""Rebuild a run's crawl queue from PostgreSQL when Redis has lost it (guide §6.4; owner's rule).

Normally `--resume` finds the queue in Redis (saved to disk) and simply puts the items that were
"in progress" back. If Redis was wiped, the progress is rebuilt from what PostgreSQL recorded:

- every URL in `fetch_log` for the run counts as already fetched (never downloaded again);
- every `link` seen in the run with decision `follow` whose target was not fetched is queued again,
  one level deeper than the page it was found on.

Rebuilt items are downloaded by their normalised URL (the link table stores that form); the BU
server ignores the case of paths and parameter names, so this is the same page.
"""
from __future__ import annotations

from ingestion.crawl.page_keys import normalise_url


def rebuild_queue(db, queue, run_id: int) -> dict:
    fetched = {n for n in (normalise_url(u) for u in db.fetched_urls(run_id)) if n}
    queue.mark_seen(sorted(fetched))
    queued = 0
    for link in db.followed_links(run_id):
        norm = link["to_url"]
        if not norm or norm in fetched or queue.is_seen(norm):
            continue
        queue.push({"url": norm, "norm": norm, "depth": (link.get("from_depth") or 0) + 1,
                    "from_key": link["from_page_key"], "from_url": link.get("from_url"),
                    "source": link.get("source_tag") or "a", "anchor": (link.get("anchor_text") or "")[:300],
                    "location": link.get("location") or "main", "kind": "page", "rebuilt": True})
        queued += 1
    if not fetched and not queued:
        return {"fetched": 0, "queued": 0, "note": "nothing recorded for this run yet"}
    return {"fetched": len(fetched), "queued": queued}
