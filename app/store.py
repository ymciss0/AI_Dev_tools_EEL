"""Person A: vector store. FAISS on disk, one folder per user session.

Each session folder (STORE_DIR/<session_id>/) holds:
- index.faiss   the vectors. FAISS stores only numbers and integer ids.
- chunks.json   the chunks (text, section, role...) and the embedding model used.

Our data is small (~50-300 chunks per user), so we use exact search:
IndexFlatIP on normalized vectors = cosine similarity, < 1 ms.
(IVF and HNSW are approximate indexes for millions of vectors.)

Privacy: "Delete my documents" (reset) removes the folder. Folders not used
for STORE_TTL_HOURS are deleted when a new session starts.

MemoryStore (numpy) has the same methods. Used by tests and if faiss is missing.
"""
import json
import re
import shutil
import time
from pathlib import Path

import numpy as np

from app import config, embeddings
from app.schemas import Chunk


def _vectors(chunks: list[Chunk]) -> np.ndarray:
    return embeddings.embed_documents([embeddings.embedding_text(c) for c in chunks])


def _model_info() -> dict:
    return {"provider": config.EMBED_PROVIDER, "model": config.EMBED_MODEL}


class FaissStore:
    """Exact cosine search with FAISS, saved to disk after every change."""

    def __init__(self, collection: str = "default", root: str | Path | None = None):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", collection):
            raise ValueError(f"bad session id: {collection!r}")   # no "../" in paths
        self.dir = Path(root or config.STORE_DIR) / collection
        self._chunks: dict[int, Chunk] = {}    # FAISS id -> Chunk
        self._index = None
        self._load()

    # ----- the 5 methods the app uses -----

    def add(self, chunks: list[Chunk]) -> int:
        existing = {c.id for c in self._chunks.values()}
        new, seen = [], set()
        for c in chunks:
            if c.id not in existing and c.id not in seen:
                new.append(c)
                seen.add(c.id)
        if not new:
            return 0
        self._add_vectors(new, _vectors(new))
        self._save()
        return len(new)

    def query(self, text: str, k: int = 3) -> list[tuple[Chunk, float]]:
        if not self._chunks:
            return []
        q = embeddings.embed_query(text).reshape(1, -1)
        scores, ids = self._index.search(q, min(k, len(self._chunks)))
        return [(self._chunks[int(i)], float(s)) for s, i in zip(scores[0], ids[0]) if i != -1]

    def all_chunks(self) -> list[Chunk]:
        return list(self._chunks.values())

    def count(self) -> int:
        return len(self._chunks)

    def reset(self):
        """Forget everything and delete the session folder from disk."""
        self._chunks, self._index = {}, None
        shutil.rmtree(self.dir, ignore_errors=True)

    # ----- internals -----

    def _add_vectors(self, chunks: list[Chunk], vecs: np.ndarray):
        import faiss
        if self._index is None:
            self._index = faiss.IndexIDMap(faiss.IndexFlatIP(vecs.shape[1]))
        start = max(self._chunks, default=-1) + 1
        ids = np.arange(start, start + len(chunks), dtype=np.int64)
        self._index.add_with_ids(np.ascontiguousarray(vecs, dtype=np.float32), ids)
        self._chunks.update(zip(ids.tolist(), chunks))

    def _save(self):
        import faiss
        self.dir.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self._index, str(self.dir / "index.faiss.tmp"))
        (self.dir / "chunks.json.tmp").write_text(json.dumps({
            "embedding": _model_info(),
            "chunks": [[i, c.model_dump()] for i, c in self._chunks.items()],
        }))
        # replace both files only when both are fully written
        (self.dir / "index.faiss.tmp").replace(self.dir / "index.faiss")
        (self.dir / "chunks.json.tmp").replace(self.dir / "chunks.json")

    def _load(self):
        import faiss
        meta_path, index_path = self.dir / "chunks.json", self.dir / "index.faiss"
        if not meta_path.exists():
            return
        meta = json.loads(meta_path.read_text())
        chunks = {int(i): Chunk(**c) for i, c in meta["chunks"]}
        if meta.get("embedding") == _model_info() and index_path.exists():
            self._index, self._chunks = faiss.read_index(str(index_path)), chunks
            return
        # Saved with another embedding model (or index missing): embed the texts again.
        if chunks:
            ordered = list(chunks.values())
            self._add_vectors(ordered, _vectors(ordered))
            self._save()


class MemoryStore:
    """Simple numpy store, same methods. Used for tests and when faiss is not installed."""

    def __init__(self, collection: str = "default"):
        self.collection = collection
        self.chunks: list[Chunk] = []
        self.vecs = np.zeros((0, 0))

    def add(self, chunks: list[Chunk]) -> int:
        existing = {c.id for c in self.chunks}
        new = [c for c in chunks if c.id not in existing]
        if not new:
            return 0
        v = _vectors(new)
        self.vecs = v if self.vecs.size == 0 else np.vstack([self.vecs, v])
        self.chunks += new
        return len(new)

    def query(self, text: str, k: int = 3) -> list[tuple[Chunk, float]]:
        if not self.chunks:
            return []
        q = embeddings.embed_query(text)
        sims = self.vecs @ q   # vectors are normalized: dot product = cosine
        idx = np.argsort(-sims)[:k]
        return [(self.chunks[i], float(sims[i])) for i in idx]

    def all_chunks(self) -> list[Chunk]:
        return list(self.chunks)

    def count(self) -> int:
        return len(self.chunks)

    def reset(self):
        self.chunks, self.vecs = [], np.zeros((0, 0))


def cleanup_old_sessions(root: str | Path | None = None, max_age_hours: float | None = None) -> int:
    """Delete session folders not changed for max_age_hours. Returns how many.

    Only folders made by FaissStore (with a chunks.json) are deleted, so a wrong
    STORE_DIR can never remove anything else.
    """
    root = Path(root or config.STORE_DIR)
    max_age = (config.STORE_TTL_HOURS if max_age_hours is None else max_age_hours) * 3600
    removed = 0
    for d in root.glob("*/") if root.exists() else []:
        if not (d / "chunks.json").exists():
            continue
        newest = max((f.stat().st_mtime for f in d.iterdir()), default=d.stat().st_mtime)
        if time.time() - newest > max_age:
            shutil.rmtree(d, ignore_errors=True)
            removed += 1
    return removed


def get_store(collection: str = "default"):
    """One store per user session, so users never see each other's data."""
    try:
        import faiss  # noqa: F401
    except ImportError:
        return MemoryStore(collection)
    cleanup_old_sessions()
    return FaissStore(collection)
