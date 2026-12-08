"""Gap detection tests: tools need an exact mention, sentences use two thresholds.

Run: pytest tests/test_match.py -v
Offline (fake store), except the negative test that needs the local models.
"""
from pathlib import Path

import pytest

from app import config
from app.match import coverage, match_requirements, strength
from app.schemas import Chunk, Match, Requirements


class FakeStore:
    """Returns fixed (chunk, cosine) hits, so thresholds can be tested exactly."""

    def __init__(self, chunks, score):
        self.chunks, self.score = chunks, score

    def query(self, text, k):
        return [(c, self.score) for c in self.chunks[:k]]

    def all_chunks(self):
        return list(self.chunks)


PYTORCH = Chunk(id="1", text="Fine-tuned a BERT model with PyTorch", source_doc="cv")
SURVEY = Chunk(id="2", text="Ran a survey of 300 students on study tools", source_doc="cv")


@pytest.fixture(autouse=True)
def thresholds(monkeypatch):
    monkeypatch.setattr(config, "RERANKER", "none")
    monkeypatch.setattr(config, "MATCH_THRESHOLD", 0.68)
    monkeypatch.setattr(config, "WEAK_THRESHOLD", 0.62)


def _one(store, text, kind):
    reqs = Requirements(**{{"tool": "tools", "must_have": "must_have"}[kind]: [text]})
    return match_requirements(reqs, store)[0]


def test_tool_needs_exact_mention():
    store = FakeStore([PYTORCH], score=0.95)            # very similar, but not the same tool
    assert _one(store, "tensorflow", "tool").covered is False
    assert strength(_one(store, "tensorflow", "tool")) == "gap"   # tools are never "weak"
    assert _one(store, "pytorch", "tool").covered is True


@pytest.mark.parametrize("score,expected", [(0.70, "covered"), (0.68, "covered"),
                                            (0.665, "weak"), (0.62, "weak"), (0.619, "gap")])
def test_sentence_two_levels(score, expected):
    m = _one(FakeStore([SURVEY], score), "User research experience", "must_have")
    assert strength(m) == expected
    assert m.covered is (expected == "covered")


def test_named_tool_in_sentence_covers_it():
    m = _one(FakeStore([PYTORCH], score=0.30), "Experience with PyTorch", "must_have")
    assert m.covered and m.chunks[0].id == "1"


def test_coverage_lists_weak_inside_gaps():
    ms = [Match(requirement="a", kind="must_have", score=0.9, covered=True),
          Match(requirement="b", kind="must_have", score=0.65),
          Match(requirement="c", kind="must_have", score=0.40),
          Match(requirement="figma", kind="tool", score=0.65)]
    cov = coverage(ms)
    assert cov["gaps"] == ["b", "c", "figma"]
    assert cov["weak"] == ["b"]
    assert cov["must_have"] == pytest.approx(1 / 3)


def test_or_list_alternatives_are_not_gaps_and_not_covered():
    aws = Chunk(id="3", text="Deployed models on AWS with SageMaker", source_doc="cv")
    reqs = Requirements(must_have=["Experience with a cloud platform (AWS, GCP, or Azure)"],
                        tools=["aws", "gcp", "azure", "kubernetes"])
    ms = {m.requirement: m for m in match_requirements(reqs, FakeStore([aws], score=0.95))}
    assert strength(ms["aws"]) == "covered"
    for tool in ("gcp", "azure"):
        assert ms[tool].covered is False                      # never claimed
        assert ms[tool].alternative_to == "aws"
        assert strength(ms[tool]) == "alternative"
    assert strength(ms["kubernetes"]) == "gap"                # not in any "or" list
    cov = coverage(list(ms.values()))
    assert cov["gaps"] == ["kubernetes"]
    assert cov["alternatives"] == {"gcp": "aws", "azure": "aws"}
    assert cov["overall"] == pytest.approx(4 / 5)             # sentence + aws + 2 alternatives


def _models_downloaded() -> bool:
    cache = Path(config.FASTEMBED_CACHE_PATH)
    return any(cache.glob("*bge-small-en-v1.5*")) and any(cache.glob("*ms-marco-MiniLM-L-6-v2*"))


NON_TECH_CV = """Sam Lee
SUMMARY
Store manager with 6 years of experience in retail and coffee shops.
EXPERIENCE
Store Manager, Bluebird Coffee — 2021 - 2024
- Managed a team of 12 baristas and built weekly staff schedules
- Tracked daily sales and inventory in a spreadsheet and placed orders with suppliers
- Presented monthly sales results to the owner
SKILLS
Customer service, team leadership, scheduling, inventory, Microsoft Excel
"""


@pytest.mark.skipif(not _models_downloaded(), reason="local models not downloaded")
def test_non_tech_cv_has_no_covered_tech_requirements(monkeypatch):
    """Negative test: a store manager CV vs a tech posting must show only gaps."""
    monkeypatch.setattr(config, "EMBED_PROVIDER", "local")
    monkeypatch.setattr(config, "EMBED_MODEL", "BAAI/bge-small-en-v1.5")
    monkeypatch.setattr(config, "RERANKER", "local")
    from app.ingest import chunk_text
    from app.store import MemoryStore
    store = MemoryStore()
    store.add(chunk_text(NON_TECH_CV, "retail_cv.txt"))
    reqs = Requirements(must_have=["Strong SQL skills", "Experience working in Agile teams",
                                   "Ability to present findings to non-technical stakeholders",
                                   "3+ years building and deploying machine learning models in production"],
                        tools=["sql", "python", "docker"])
    matches = match_requirements(reqs, store)
    assert not any(m.covered for m in matches)
    assert all(strength(m) == "gap" for m in matches)
