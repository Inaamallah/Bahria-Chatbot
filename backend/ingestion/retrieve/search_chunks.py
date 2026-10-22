"""Find the chunks that answer a question (guide §8.5, way 2).

Three searches over the `chunk` table, each giving its best 40:
  keyword   PostgreSQL full text on `tsv` (same words),
  meaning   bge-m3 dense vector, cosine distance (same idea),
  words     bge-m3 sparse weights (exact codes such as "BS (CS)" and names).
They are merged by RRF (a chunk earns 1 / (60 + rank) from each list), the asked campus is preferred
(a soft filter: university-wide chunks stay), and the best are returned with the page they came
from. An optional reranker (bge-reranker-v2-m3) then re-reads the merged candidates.
Only the newest version of each page that is still active is searched.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from ingestion import settings
from ingestion.embed import embedder

# newest, still-active version of every page, with where it came from
_FROM = """FROM chunk c
  JOIN page p ON p.key = c.page_key AND p.status = 'active'
  JOIN page_version v ON v.page_key = c.page_key AND v.version = c.page_version AND v.is_latest"""
_COLUMNS = "c.id, c.chunk_id, c.page_key, c.text, c.meta, p.title, v.final_url, v.page_type, p.last_checked"


@dataclass
class Hit:
    id: int
    chunk_id: str
    page_key: str
    text: str
    title: Optional[str]
    url: Optional[str]
    page_type: Optional[str]
    campus: Optional[str]
    last_checked: Optional[object]
    ranks: dict = field(default_factory=dict)       # search name -> rank (1 = best)
    score: float = 0.0
    rerank_score: Optional[float] = None


def _keyword_query(text: str) -> str:
    """Words only: the user's brackets and quotes must not be read as search syntax."""
    return " ".join(re.findall(r"[\w][\w.+-]*", text))


def search(db, question: str, campus: Optional[str] = None, keep: int = settings.RETRIEVE_ANSWER_CHUNKS,
           rerank: bool = False) -> tuple[list[Hit], list[str]]:
    """(best chunks, notes). Notes say what was skipped, e.g. no embeddings yet."""
    notes: list[str] = []
    n = settings.RETRIEVE_PER_SEARCH
    lists: dict[str, list[dict]] = {}

    lists["keyword"] = db.q(
        f"SELECT {_COLUMNS}, ts_rank(c.tsv, q) AS s {_FROM}, websearch_to_tsquery('english', %(q)s) AS q "
        "WHERE c.tsv @@ q ORDER BY s DESC LIMIT %(n)s", {"q": _keyword_query(question), "n": n})

    try:
        (dense, weights), = embedder.encode([question])
        params = {"d": embedder.as_vector(dense), "s": embedder.as_sparse_vector(weights), "n": n,
                  "m": settings.EMBED_MODEL}
        lists["meaning"] = db.q(
            f"SELECT {_COLUMNS} {_FROM} WHERE c.embedding IS NOT NULL AND c.embedded_model = %(m)s "
            "ORDER BY c.embedding <=> %(d)s::vector LIMIT %(n)s", params)
        if weights:
            lists["words"] = db.q(
                f"SELECT {_COLUMNS} {_FROM} WHERE c.sparse IS NOT NULL AND c.embedded_model = %(m)s "
                "ORDER BY c.sparse <#> %(s)s::sparsevec LIMIT %(n)s", params)
    except ImportError:
        notes.append("meaning and word-weight searches skipped: FlagEmbedding is missing "
                     "(pip install -r requirements-embeddings.txt)")
    if "meaning" in lists and not lists["meaning"]:
        notes.append("meaning search found no embedded chunks: run `python -m ingestion embed` first")

    hits: dict[int, Hit] = {}
    for name, rows in lists.items():
        for rank, r in enumerate(rows, 1):
            h = hits.get(r["id"])
            if h is None:
                meta = r["meta"] or {}
                h = hits[r["id"]] = Hit(r["id"], r["chunk_id"], r["page_key"], r["text"], r["title"], r["final_url"],
                                        r["page_type"], meta.get("campus"), r["last_checked"])
            h.ranks[name] = rank
            h.score += 1 / (settings.RETRIEVE_RRF_K + rank)

    if campus:
        for h in hits.values():
            if h.campus == campus:
                h.score *= settings.RETRIEVE_CAMPUS_BOOST
            elif h.campus:
                h.score *= settings.RETRIEVE_OTHER_CAMPUS_FACTOR
    merged = sorted(hits.values(), key=lambda h: -h.score)[:settings.RETRIEVE_KEEP]

    if rerank and merged:
        reranked = _rerank(question, merged)
        if reranked is None:
            notes.append("rerank skipped: FlagEmbedding is missing")
        else:
            merged = reranked
    return merged[:keep], notes


_reranker = None


def _rerank(question: str, hits: list[Hit]) -> Optional[list[Hit]]:
    global _reranker
    try:
        if _reranker is None:
            from FlagEmbedding import FlagReranker
            _reranker = FlagReranker(settings.RERANK_MODEL, use_fp16=False)
    except ImportError:
        return None
    scores = _reranker.compute_score([[question, h.text] for h in hits], normalize=True)
    for h, s in zip(hits, scores if isinstance(scores, list) else [scores]):
        h.rerank_score = float(s)
    return sorted(hits, key=lambda h: -(h.rerank_score or 0))
