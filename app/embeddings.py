"""Person A: turn text into vectors for search.

Main choice: "local" = fastembed + BAAI/bge-small-en-v1.5, run on this machine.
Documents are never sent to an API. The model is ~67 MB and gives 384 numbers
per text. It is downloaded once, on first use, to FASTEMBED_CACHE_PATH.

Other providers (EMBED_PROVIDER), not used by default:
- "mock":   hashed words, no model. Used by the offline tests (LLM_PROVIDER=mock).
- "openai": OpenAI embeddings API. Only if set on purpose.

All vectors are normalized, so a dot product = cosine similarity.
"""
import hashlib
import os
import re
from functools import lru_cache

import numpy as np

from app import config
from app.schemas import Chunk

# The models are public. A saved but expired HuggingFace token makes the
# download fail with "401", so we don't send it. Must be set before fastembed loads.
os.environ.setdefault("HF_HUB_DISABLE_IMPLICIT_TOKEN", "1")

# bge v1.5 models search better when the QUERY (not the document) starts with this.
# On our sample: hit@3 77% -> 92% (scripts/compare_embeddings.py).
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def embedding_text(chunk: Chunk) -> str:
    """The text we embed for a chunk: its text, then its role as context.

    "Wrote SQL queries to build weekly sales reports (Data Analyst Intern, Contoso Retail — 2020)"
    Only chunk.text is shown to the user. Text first: with the role first, all
    chunks of the same job looked alike (MRR 0.71 vs 0.81 on our sample).
    """
    return f"{chunk.text} ({chunk.role})" if chunk.role else chunk.text


def embed_documents(texts: list[str]) -> np.ndarray:
    """One normalized vector per text. Shape (len(texts), dim)."""
    return _embed(texts)


def embed_query(text: str) -> np.ndarray:
    """Vector for a search query (e.g. a job requirement). Shape (dim,)."""
    if config.EMBED_PROVIDER == "local" and "bge" in config.EMBED_MODEL.lower():
        text = BGE_QUERY_PREFIX + text
    return _embed([text])[0]


def _embed(texts: list[str]) -> np.ndarray:
    if not texts:
        return np.zeros((0, 0), dtype=np.float32)
    if config.EMBED_PROVIDER == "mock":
        v = np.array([_hash_embed(t) for t in texts])
    elif config.EMBED_PROVIDER == "openai":
        v = _openai_embed(texts)
    else:
        v = np.array(list(_local_model().embed(texts, batch_size=64)))
    v = v.astype(np.float32)
    norms = np.linalg.norm(v, axis=1, keepdims=True)
    return v / np.where(norms == 0, 1, norms)


@lru_cache(maxsize=1)
def _local_model():
    """Load the model once per process. The first call downloads it."""
    from fastembed import TextEmbedding   # imported here so mock mode needs no package
    return TextEmbedding(config.EMBED_MODEL, cache_dir=config.FASTEMBED_CACHE_PATH)


def _openai_embed(texts: list[str]) -> np.ndarray:
    from openai import OpenAI
    client = OpenAI(api_key=config.OPENAI_API_KEY or "not-needed", base_url=config.OPENAI_BASE_URL)
    out = []
    for i in range(0, len(texts), 100):   # batch to stay under API limits
        resp = client.embeddings.create(model=config.EMBED_MODEL, input=texts[i:i + 100])
        out += [d.embedding for d in resp.data]
    return np.array(out)


_DIM = 512


def _hash_embed(text: str) -> list[float]:
    """Offline embedding for tests: hashed words and word pairs."""
    words = re.findall(r"[a-z0-9+#.]+", text.lower())
    feats = words + [f"{a}_{b}" for a, b in zip(words, words[1:])]
    v = np.zeros(_DIM)
    for f in feats:
        h = int(hashlib.md5(f.encode()).hexdigest(), 16)
        v[h % _DIM] += 1.0 if (h >> 9) % 2 else -1.0
    return v.tolist()
