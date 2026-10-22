"""A7 embeddings with bge-m3 (guide §6.10): each chunk's text as numbers the meaning search compares.

One pass of the model gives two things per text: the dense vector (1,024 numbers: texts that mean
the same lie close together) and the word weights (how much each word piece matters: exact words
such as "BS (AI)" or a room name). The `embed` command stores both on the chunk table; the quality
test's --embed only adds the dense vector to its chunks.jsonl. The model runs on this machine:
nothing is sent anywhere. A question is embedded with the same functions at search time.
"""
from __future__ import annotations

from typing import Optional

from ingestion import settings

_model = None


def load_model():
    """The bge-m3 model, loaded once. Raises ImportError when FlagEmbedding is not installed."""
    global _model
    if _model is None:
        from FlagEmbedding import BGEM3FlagModel
        _model = BGEM3FlagModel(settings.EMBED_MODEL, use_fp16=False)
    return _model


def encode(texts: list[str], batch_size: int = settings.EMBED_BATCH_SIZE) -> list[tuple[list[float], dict[int, float]]]:
    """(dense vector, {word piece id: weight}) for each text."""
    out = load_model().encode(texts, batch_size=batch_size, max_length=settings.EMBED_MAX_TOKENS,
                              return_dense=True, return_sparse=True)
    return [([float(x) for x in dense], {int(piece): float(w) for piece, w in weights.items()})
            for dense, weights in zip(out["dense_vecs"], out["lexical_weights"])]


def token_count(text: str) -> int:
    return len(load_model().tokenizer(text, add_special_tokens=True)["input_ids"])


def as_vector(dense: list[float]) -> str:
    """pgvector's text form: '[0.1,0.2,…]'."""
    return "[" + ",".join(f"{x:.6f}" for x in dense) + "]"


def as_sparse_vector(weights: dict[int, float]) -> str:
    """pgvector's sparsevec text form, which counts from 1: '{5:0.21,907:0.4}/250002'."""
    pieces = ",".join(f"{piece + 1}:{w:.5f}" for piece, w in sorted(weights.items()) if w > 0)
    return "{" + pieces + "}/" + str(settings.EMBED_VOCABULARY_SIZE)


def embed(chunks: list[dict]) -> Optional[str]:
    """Adds `embedding` (1,024 floats) to each chunk. Returns a problem string or None."""
    try:
        load_model()
    except ImportError:
        return "not tested: FlagEmbedding missing (pip install -r requirements-embeddings.txt)"
    for c, (dense, _) in zip(chunks, encode([c["text"] for c in chunks])):
        c["embedding"] = [round(x, 6) for x in dense]
    return None
