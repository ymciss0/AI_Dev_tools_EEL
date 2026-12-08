"""Person A: vector store. Chroma when available, in-memory otherwise.

Both stores have the same methods: add, query, all_chunks, count, reset.
"""
import numpy as np

from app import config, llm
from app.schemas import Chunk


class MemoryStore:
    """Simple numpy store. Used for tests and when Chroma is not installed."""

    def __init__(self, collection: str = "default"):
        self.collection = collection
        self.chunks: list[Chunk] = []
        self.vecs = np.zeros((0, 0))

    def add(self, chunks: list[Chunk]) -> int:
        existing = {c.id for c in self.chunks}
        new = [c for c in chunks if c.id not in existing]
        if not new:
            return 0
        v = np.array(llm.embed([c.text for c in new]))
        self.vecs = v if self.vecs.size == 0 else np.vstack([self.vecs, v])
        self.chunks += new
        return len(new)

    def query(self, text: str, k: int = 3) -> list[tuple[Chunk, float]]:
        if not self.chunks:
            return []
        q = np.array(llm.embed([text])[0])
        norms = np.linalg.norm(self.vecs, axis=1) * (np.linalg.norm(q) or 1)
        sims = self.vecs @ q / np.where(norms == 0, 1, norms)
        idx = np.argsort(-sims)[:k]
        return [(self.chunks[i], float(sims[i])) for i in idx]

    def all_chunks(self) -> list[Chunk]:
        return list(self.chunks)

    def count(self) -> int:
        return len(self.chunks)

    def reset(self):
        self.chunks, self.vecs = [], np.zeros((0, 0))


class ChromaStore:
    """Chroma with our own embeddings (so we control the model)."""

    def __init__(self, collection: str = "default"):
        import chromadb
        if config.CHROMA_HOST:
            self.client = chromadb.HttpClient(
                host=config.CHROMA_HOST, port=config.CHROMA_PORT,
                headers={"Content-Type": "application/json"},
            )
        else:
            self.client = chromadb.PersistentClient(path=config.CHROMA_PATH)
        self.name = collection
        self.col = self.client.get_or_create_collection(collection, metadata={"hnsw:space": "cosine"})

    def add(self, chunks: list[Chunk]) -> int:
        if not chunks:
            return 0
        existing = set(self.col.get(ids=[c.id for c in chunks])["ids"])
        new = [c for c in chunks if c.id not in existing]
        if not new:
            return 0
        self.col.add(
            ids=[c.id for c in new],
            documents=[c.text for c in new],
            embeddings=llm.embed([c.text for c in new]),
            metadatas=[{"source_doc": c.source_doc, "section": c.section,
                        "role": c.role, "date": c.date} for c in new],
        )
        return len(new)

    def _to_chunk(self, id_, doc, meta) -> Chunk:
        return Chunk(id=id_, text=doc, **{k: meta.get(k, "") for k in ("source_doc", "section", "role", "date")})

    def query(self, text: str, k: int = 3) -> list[tuple[Chunk, float]]:
        n = self.count()
        if n == 0:
            return []
        r = self.col.query(query_embeddings=llm.embed([text]), n_results=min(k, n))
        return [(self._to_chunk(i, d, m), 1.0 - dist)   # cosine distance -> similarity
                for i, d, m, dist in zip(r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0])]

    def all_chunks(self) -> list[Chunk]:
        r = self.col.get()
        return [self._to_chunk(i, d, m) for i, d, m in zip(r["ids"], r["documents"], r["metadatas"])]

    def count(self) -> int:
        return self.col.count()

    def reset(self):
        self.client.delete_collection(self.name)
        self.col = self.client.get_or_create_collection(self.name, metadata={"hnsw:space": "cosine"})


def get_store(collection: str = "default"):
    """One collection per user session, so users never see each other's data."""
    try:
        return ChromaStore(collection)
    except ImportError:
        if config.CHROMA_HOST:
            raise  # a configured remote store must not silently lose persistence
        return MemoryStore(collection)
