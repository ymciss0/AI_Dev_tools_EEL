"""Vector store tests: FAISS on disk vs the numpy MemoryStore.

Run: pytest tests/test_store.py -v
Uses mock embeddings (offline), except one test that needs the bge model.
"""
import os
import time
from pathlib import Path

import pytest

from app import config
from app.ingest import ingest
from app.store import FaissStore, MemoryStore, cleanup_old_sessions

DATA = Path(__file__).resolve().parent.parent / "sample_data"
DOCS = ["sample_cv.pdf", "README_ecommerce_growth_analytics.md", "report_formcheck_cv.pdf"]


@pytest.fixture(autouse=True)
def mock_embeddings(monkeypatch):
    monkeypatch.setattr(config, "EMBED_PROVIDER", "mock")


@pytest.fixture
def chunks():
    return [c for f in DOCS for c in ingest((DATA / f).read_bytes(), f)]


QUERIES = ["Strong SQL skills", "Experience with Docker and Kubernetes", "User research experience",
           "Experience with Figma", "pose estimation"]


def test_same_results_as_memory_store(tmp_path, chunks):
    faiss_store, mem = FaissStore("s1", root=tmp_path), MemoryStore("s1")
    assert faiss_store.add(chunks) == mem.add(chunks) == len(chunks)
    for q in QUERIES:
        a, b = faiss_store.query(q, 5), mem.query(q, 5)
        assert [c.id for c, _ in a] == [c.id for c, _ in b], q
        assert all(abs(s1 - s2) < 1e-5 for (_, s1), (_, s2) in zip(a, b))


def test_add_skips_duplicates(tmp_path, chunks):
    s = FaissStore("s1", root=tmp_path)
    assert s.add(chunks[:10]) == 10
    assert s.add(chunks[:15]) == 5                # only the 5 new ones
    assert s.add(chunks[:3] + chunks[:3]) == 0
    assert s.count() == 15
    assert [c.id for c in s.all_chunks()] == [c.id for c in chunks[:15]]   # upload order kept


def test_query_edge_cases(tmp_path, chunks):
    s = FaissStore("s1", root=tmp_path)
    assert s.query("SQL", 3) == []                # empty store
    s.add(chunks[:2])
    assert len(s.query("SQL", 10)) == 2           # k larger than the store


def test_saved_to_disk_and_reloaded(tmp_path, chunks):
    s = FaissStore("s1", root=tmp_path)
    s.add(chunks)
    assert {p.name for p in (tmp_path / "s1").iterdir()} == {"index.faiss", "chunks.json"}
    again = FaissStore("s1", root=tmp_path)       # e.g. after an app restart
    assert again.count() == len(chunks)
    assert again.all_chunks() == s.all_chunks()   # all fields: text, section, role, date
    assert [c.id for c, _ in again.query("SQL", 3)] == [c.id for c, _ in s.query("SQL", 3)]


def test_sessions_are_separate(tmp_path, chunks):
    a, b = FaissStore("alice", root=tmp_path), FaissStore("bob", root=tmp_path)
    a.add(chunks[:5])
    assert b.count() == 0 and b.query("SQL", 3) == []


def test_reset_deletes_the_folder(tmp_path, chunks):
    s = FaissStore("s1", root=tmp_path)
    s.add(chunks)
    s.reset()
    assert s.count() == 0 and not (tmp_path / "s1").exists()
    assert FaissStore("s1", root=tmp_path).count() == 0
    assert s.add(chunks[:2]) == 2                 # still usable after reset


@pytest.mark.parametrize("bad", ["../etc", "a/b", "", "x" * 65, "a b"])
def test_bad_session_ids_are_refused(tmp_path, bad):
    with pytest.raises(ValueError):
        FaissStore(bad, root=tmp_path)


def test_other_embedding_model_is_reembedded(tmp_path, chunks, monkeypatch):
    FaissStore("s1", root=tmp_path).add(chunks)
    monkeypatch.setattr(config, "EMBED_MODEL", "some-other-model")   # e.g. the model changed
    s = FaissStore("s1", root=tmp_path)
    assert s.count() == len(chunks) and len(s.query("SQL", 3)) == 3


def test_cleanup_deletes_only_old_store_folders(tmp_path, chunks):
    FaissStore("old", root=tmp_path).add(chunks[:2])
    FaissStore("new", root=tmp_path).add(chunks[:2])
    (tmp_path / "not_a_store").mkdir()
    old = time.time() - 48 * 3600
    for f in [tmp_path / "old", *(tmp_path / "old").iterdir()]:
        os.utime(f, (old, old))
    assert cleanup_old_sessions(tmp_path, max_age_hours=24) == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == ["new", "not_a_store"]


def _bge_downloaded() -> bool:
    return any(Path(config.FASTEMBED_CACHE_PATH).glob("*bge-small-en-v1.5*"))


@pytest.mark.skipif(not _bge_downloaded(), reason="bge-small model not downloaded")
def test_local_bge_with_faiss(tmp_path, chunks, monkeypatch):
    monkeypatch.setattr(config, "EMBED_PROVIDER", "local")
    monkeypatch.setattr(config, "EMBED_MODEL", "BAAI/bge-small-en-v1.5")
    s = FaissStore("s1", root=tmp_path)
    s.add(chunks)
    top = s.query("Experience building data pipelines with Airflow or similar", 3)
    assert any("Airflow" in c.text for c, _ in top)
    assert all(0 < score <= 1.0001 for _, score in top)
