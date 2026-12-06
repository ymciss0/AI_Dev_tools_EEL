"""Thin wrapper around the LLM and embedding APIs.

Only this file talks to the provider, so switching models is one change.
"""
import hashlib
import json
import re

import numpy as np

from app import config

_client = None


def is_mock() -> bool:
    return config.LLM_PROVIDER == "mock"


def _openai():
    global _client
    if _client is None:
        from openai import OpenAI  # imported here so mock mode needs no package
        _client = OpenAI(api_key=config.OPENAI_API_KEY or "not-needed",
                         base_url=config.OPENAI_BASE_URL)
    return _client


def chat_json(system: str, user: str, temperature: float = 0.2) -> dict:
    """Ask the model for a JSON object and return it as a dict."""
    if is_mock():
        raise RuntimeError("chat_json called in mock mode; use the rule-based fallback")
    resp = _openai().chat.completions.create(
        model=config.LLM_MODEL,
        temperature=temperature,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": user}],
    )
    text = resp.choices[0].message.content or "{}"
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Some local models wrap JSON in text. Grab the first {...} block.
        m = re.search(r"\{.*\}", text, re.S)
        return json.loads(m.group(0)) if m else {}


# ---------- embeddings ----------

_DIM = 512


def _hash_embed(text: str) -> list[float]:
    """Offline embedding: hashed words and word pairs. Good enough for tests."""
    words = re.findall(r"[a-z0-9+#.]+", text.lower())
    feats = words + [f"{a}_{b}" for a, b in zip(words, words[1:])]
    v = np.zeros(_DIM)
    for f in feats:
        h = int(hashlib.md5(f.encode()).hexdigest(), 16)
        v[h % _DIM] += 1.0 if (h >> 9) % 2 else -1.0
    n = np.linalg.norm(v)
    return (v / n).tolist() if n else v.tolist()


def embed(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    if is_mock():
        return [_hash_embed(t) for t in texts]
    out = []
    for i in range(0, len(texts), 100):  # batch to stay under API limits
        resp = _openai().embeddings.create(model=config.EMBED_MODEL, input=texts[i:i + 100])
        out += [d.embedding for d in resp.data]
    return out
