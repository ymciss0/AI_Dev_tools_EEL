"""A damaged file must not prevent a valid file from being indexed."""
import os
from pathlib import Path

os.environ.setdefault("LLM_PROVIDER", "mock")
os.environ.setdefault("EMBED_PROVIDER", "mock")
os.environ.setdefault("RERANKER", "none")

from app.store import MemoryStore  # noqa: E402
from ui.upload import add_uploaded_files  # noqa: E402


def test_mixed_upload_keeps_valid_document():
    good = Path(__file__).resolve().parent.parent / "sample_data" / "sample_cv.txt"
    store = MemoryStore("mixed-upload")
    count, problems = add_uploaded_files(
        store, [(b"", "empty.txt"), (good.read_bytes(), good.name)]
    )
    assert count > 0
    assert count == store.count()
    assert len(problems) == 1
    assert problems[0].startswith("empty.txt:")
