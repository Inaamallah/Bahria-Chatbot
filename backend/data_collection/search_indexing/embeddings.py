"""A7 embeddings with bge-m3 (guide §6.10). Set aside: only the quality test's --embed uses it."""
from __future__ import annotations

from typing import Optional

from .. import settings


def embed(chunks: list[dict]) -> Optional[str]:
    """Adds `embedding` (1,024 floats) to each chunk. Returns a problem string or None."""
    try:
        from FlagEmbedding import BGEM3FlagModel
    except ImportError:
        return "not tested: FlagEmbedding missing (pip install -r requirements-embeddings.txt)"
    model = BGEM3FlagModel(settings.EMBED_MODEL, use_fp16=False)
    vecs = model.encode([c["text"] for c in chunks], batch_size=8, max_length=1024)["dense_vecs"]
    for c, v in zip(chunks, vecs):
        c["embedding"] = [round(float(x), 6) for x in v]
    return None
