"""Embedding tests. Mock tests run offline; the real-model test is skipped
when BAAI/bge-small-en-v1.5 is not downloaded yet.

Run: pytest tests/test_embeddings.py -v
"""
from pathlib import Path

import numpy as np
import pytest

from app import config, embeddings
from app.schemas import Chunk


@pytest.fixture
def mock(monkeypatch):
    monkeypatch.setattr(config, "EMBED_PROVIDER", "mock")


def test_mock_vectors_are_normalized_and_stable(mock):
    v = embeddings.embed_documents(["Wrote SQL queries", "Ran a survey", ""])
    assert v.shape == (3, 512)
    assert np.allclose(np.linalg.norm(v[:2], axis=1), 1.0)
    assert np.allclose(v, embeddings.embed_documents(["Wrote SQL queries", "Ran a survey", ""]))
    assert embeddings.embed_query("SQL").shape == (512,)


def test_embedding_text_puts_text_first():
    c = Chunk(id="1", text="Wrote SQL queries", source_doc="cv", role="Data Analyst Intern, Contoso")
    assert embeddings.embedding_text(c) == "Wrote SQL queries (Data Analyst Intern, Contoso)"
    assert embeddings.embedding_text(c.model_copy(update={"role": ""})) == "Wrote SQL queries"


def test_query_prefix_only_for_local_bge(monkeypatch):
    seen = []
    monkeypatch.setattr(embeddings, "_embed", lambda texts: seen.extend(texts) or np.zeros((1, 3)))
    monkeypatch.setattr(config, "EMBED_PROVIDER", "local")
    monkeypatch.setattr(config, "EMBED_MODEL", "BAAI/bge-small-en-v1.5")
    embeddings.embed_query("SQL")
    monkeypatch.setattr(config, "EMBED_PROVIDER", "mock")
    embeddings.embed_query("SQL")
    assert seen == [embeddings.BGE_QUERY_PREFIX + "SQL", "SQL"]


def _bge_downloaded() -> bool:
    return any(Path(config.FASTEMBED_CACHE_PATH).glob("*bge-small-en-v1.5*"))


@pytest.mark.skipif(not _bge_downloaded(), reason="bge-small model not downloaded")
def test_local_bge_finds_the_right_bullet(monkeypatch):
    monkeypatch.setattr(config, "EMBED_PROVIDER", "local")
    monkeypatch.setattr(config, "EMBED_MODEL", "BAAI/bge-small-en-v1.5")
    docs = ["Wrote SQL queries to build weekly sales reports",
            "Ran a survey of 300 students on study tools",
            "Deployed the model as a Streamlit app in Docker on AWS"]
    v = embeddings.embed_documents(docs)
    assert v.shape == (3, 384)
    q = embeddings.embed_query("Strong SQL skills")
    assert int(np.argmax(v @ q)) == 0
    q = embeddings.embed_query("Experience with a cloud platform")
    assert int(np.argmax(v @ q)) == 2
