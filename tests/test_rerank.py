"""Reranker tests. Offline except one test that needs the downloaded models.

Run: pytest tests/test_rerank.py -v
"""
from pathlib import Path

import numpy as np
import pytest

from app import config, rerank
from app.schemas import Chunk
from app.store import MemoryStore

TEXTS = ["Wrote SQL queries to build weekly sales reports",
         "Worked with product managers and engineers in an Agile team, tracking work in Jira",
         "Ran a survey of 300 students on study tools",
         "Deployed the model as a Streamlit app in Docker on AWS"]


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setattr(config, "EMBED_PROVIDER", "mock")
    s = MemoryStore()
    s.add([Chunk(id=str(i), text=t, source_doc="cv") for i, t in enumerate(TEXTS)])
    return s


def test_none_keeps_faiss_order(store, monkeypatch):
    monkeypatch.setattr(config, "RERANKER", "none")
    assert rerank.search(store, "SQL", 2) == store.query("SQL", 2)


def test_reranker_changes_order_but_keeps_cosine_scores(store, monkeypatch):
    monkeypatch.setattr(config, "RERANKER", "local")
    monkeypatch.setattr(config, "RERANK_CANDIDATES", 4)
    # fake cross-encoder: prefers the survey chunk, then the Docker one
    fake = {"2": 5.0, "3": 1.0}
    monkeypatch.setattr(rerank, "rerank_scores",
                        lambda q, chunks: np.array([fake.get(c.id, -5.0) for c in chunks]))
    cosine = dict((c.id, s) for c, s in store.query("anything", 4))
    top = rerank.search(store, "anything", 2)
    assert [c.id for c, _ in top] == ["2", "3"]
    assert all(s == cosine[c.id] for c, s in top)     # scores are still cosine


def test_small_store(store, monkeypatch):
    monkeypatch.setattr(config, "RERANKER", "local")
    empty = MemoryStore()
    assert rerank.search(empty, "SQL", 3) == []


def _models_downloaded() -> bool:
    cache = Path(config.FASTEMBED_CACHE_PATH)
    return any(cache.glob("*bge-small-en-v1.5*")) and any(cache.glob("*ms-marco-MiniLM-L-6-v2*"))


@pytest.mark.skipif(not _models_downloaded(), reason="bge-small / ms-marco models not downloaded")
def test_local_reranker_finds_agile(monkeypatch):
    monkeypatch.setattr(config, "EMBED_PROVIDER", "local")
    monkeypatch.setattr(config, "EMBED_MODEL", "BAAI/bge-small-en-v1.5")
    monkeypatch.setattr(config, "RERANKER", "local")
    s = MemoryStore()
    s.add([Chunk(id=str(i), text=t, source_doc="cv") for i, t in enumerate(TEXTS)])
    top = rerank.search(s, "Experience working in Agile teams", 1)
    assert "Agile" in top[0][0].text
