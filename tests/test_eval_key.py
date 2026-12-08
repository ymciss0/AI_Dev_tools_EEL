"""The matching answer key (sample_data/eval_matching.json) must stay valid.

Every evidence quote must be found in a chunk of its profile's documents, so a
change to chunking can't silently break scripts/evaluate_matching.py.
Offline: no models needed.

Run: pytest tests/test_eval_key.py -v
"""
import json
from pathlib import Path

import pytest

from app.ingest import ingest

DATA = Path(__file__).resolve().parent.parent / "sample_data"
KEY = json.loads((DATA / "eval_matching.json").read_text())
PROFILES = KEY["profiles"]


@pytest.mark.parametrize("name", list(PROFILES))
def test_files_exist_and_evidence_is_in_the_chunks(name):
    profile = PROFILES[name]
    chunks = [c for f in profile["files"] for c in ingest((DATA / f).read_bytes(), f)]
    assert chunks
    for posting, labels in profile.get("postings", {}).items():
        assert (DATA / posting).exists()
        for label in labels:
            assert label["status"] in ("covered", "partial", "gap")
            assert label["status"] == "gap" or label["kind"] == "tool" or label["evidence"], label
            for quote in label["evidence"]:
                assert any(quote in c.text for c in chunks), f"{name}: {quote!r} not in any chunk"
