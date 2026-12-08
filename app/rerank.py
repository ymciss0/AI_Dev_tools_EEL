"""Person A: rerank search results with a cross-encoder.

FAISS compares two vectors made separately (fast, a bit rough). A cross-encoder
reads the requirement and the chunk together (slower, more precise). So:
FAISS top RERANK_CANDIDATES -> cross-encoder -> top k.

On our sample (scripts/compare_embeddings.py): hit@3 92% -> 100%, MRR 0.81 -> 0.87,
about 50 ms per requirement on a laptop CPU.

The returned score is still the FAISS cosine score: the reranker only changes
the order. Which score decides "covered or gap" is step 6.
"""
from functools import lru_cache

import numpy as np

from app import config, embeddings
from app.schemas import Chunk


def search(store, query: str, k: int) -> list[tuple[Chunk, float]]:
    """Top k chunks for a query, as (chunk, cosine score), best first."""
    if config.RERANKER == "none":
        return store.query(query, k)
    hits = store.query(query, max(k, config.RERANK_CANDIDATES))
    if len(hits) <= 1:
        return hits
    scores = rerank_scores(query, [c for c, _ in hits])
    order = np.argsort(-scores, kind="stable")
    return [hits[i] for i in order[:k]]


def rerank_scores(query: str, chunks: list[Chunk]) -> np.ndarray:
    """Cross-encoder score for each chunk (higher = more relevant). Raw values, not 0-1."""
    texts = [embeddings.embedding_text(c) for c in chunks]
    return np.array(list(_model().rerank(query, texts, batch_size=max(1, len(texts)))), dtype=float)


@lru_cache(maxsize=1)
def _model():
    """Load the model once per process. The first call downloads it (~90 MB)."""
    from fastembed.rerank.cross_encoder import TextCrossEncoder   # not needed in mock mode
    return TextCrossEncoder(config.RERANK_MODEL, cache_dir=config.FASTEMBED_CACHE_PATH)
