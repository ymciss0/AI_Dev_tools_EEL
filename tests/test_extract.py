"""Tests for the posting parser (app/extract.py), checked against the
hand-labeled answer key in sample_data/eval_labels.json.

Run: LLM_PROVIDER=mock python -m pytest -q tests/test_extract.py
"""
import json
import os
from pathlib import Path

os.environ.setdefault("LLM_PROVIDER", "mock")

import pytest  # noqa: E402

from app import extract, llm  # noqa: E402
from app.extract import extract_requirements, find_terms, mentions, or_groups  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "sample_data"
LABELS = json.loads((DATA / "eval_labels.json").read_text())
POSTINGS = ["job_posting_mle.txt", "job_posting_pm.txt"]


def parse(name):
    return extract_requirements((DATA / name).read_text())


@pytest.mark.parametrize("name", POSTINGS)
def test_title_company_seniority(name):
    reqs, want = parse(name), LABELS[name]["expected_requirements"]
    assert reqs.title == want["title"]
    assert reqs.company == want["company"]
    assert reqs.seniority == want["seniority"]


@pytest.mark.parametrize("name", POSTINGS)
def test_all_requirements_found(name):
    reqs, want = parse(name), LABELS[name]["expected_requirements"]
    assert reqs.must_have == want["must_have"]
    assert reqs.nice_to_have == want["nice_to_have"]


def test_about_the_role_is_not_a_requirement():
    reqs = parse("job_posting_pm.txt")
    assert not any("ship data-driven features" in r for r in reqs.must_have + reqs.nice_to_have)


@pytest.mark.parametrize("name", POSTINGS)
def test_expected_tools_found(name):
    reqs, want = parse(name), LABELS[name]["expected_requirements"]
    found = {t.lower() for t in reqs.tools}
    missing = [t for t in want["tools"] if t.lower() not in found]
    assert missing == []


@pytest.mark.parametrize("name", POSTINGS)
def test_or_groups(name):
    assert or_groups(parse(name)) == LABELS[name]["or_groups"]


@pytest.mark.parametrize("text", ["Ran A/B tests", "a/b testing", "designed AB tests", "split testing"])
def test_ab_testing_aliases(text):
    assert mentions("a/b testing", text)
    assert "a/b testing" in find_terms(text)


@pytest.mark.parametrize("term, text", [("r", "R&D budget"), ("go", "Golang"), ("go", "good"),
                                        ("sql", "nosqlite"), ("spark", "sparked")])
def test_no_false_matches(term, text):
    # Short terms must match whole words only.
    assert not mentions(term, text)


@pytest.mark.parametrize("term, text", [("r", "Python, SQL, R, pandas"), ("sql", "Strong SQL skills")])
def test_short_terms_still_match(term, text):
    assert mentions(term, text)


def test_company_from_title_line():
    reqs = extract_requirements("Data Analyst at Acme Corp\n\nRequirements\n- SQL\n")
    assert reqs.title == "Data Analyst"
    assert reqs.company == "Acme Corp"


def test_llm_gaps_are_filled_from_rules(monkeypatch):
    """If the model leaves out company, seniority or a tool, the rule-based parse fills it."""
    monkeypatch.setattr(llm, "is_mock", lambda: False)
    monkeypatch.setattr(llm, "chat_json", lambda system, user, **kw: {
        "title": "Associate Product Manager", "company": "", "seniority": "",
        "must_have": ["Strong SQL skills"], "nice_to_have": [], "tools": ["SQL"]})
    reqs = extract.extract_requirements((DATA / "job_posting_pm.txt").read_text())
    assert reqs.company == "Fabrikam Analytics"
    assert reqs.seniority == "junior"
    assert "a/b testing" in [t.lower() for t in reqs.tools]
    assert reqs.must_have == ["Strong SQL skills"]   # the model's own answer is kept


def test_llm_failure_falls_back_to_rules(monkeypatch):
    def boom(*a, **kw):
        raise ConnectionError("API down")
    monkeypatch.setattr(llm, "is_mock", lambda: False)
    monkeypatch.setattr(llm, "chat_json", boom)
    reqs = extract.extract_requirements((DATA / "job_posting_mle.txt").read_text())
    assert reqs.company == "Litware Health" and len(reqs.must_have) == 6


def test_gaps_match_answer_key():
    """End to end: the gap list for each posting matches the hand-labeled gaps."""
    from app import pipeline
    from app.store import MemoryStore
    store = MemoryStore("gaps")
    pipeline.add_documents(store, [((DATA / "sample_cv.txt").read_bytes(), "sample_cv.txt")])
    expected = {
        # mlflow: tools need an exact mention, and the CV never names MLflow.
        "job_posting_mle.txt": {"kubernetes", "terraform", "mlflow", "MLflow or similar experiment tracking",
                                "Terraform"},
        "job_posting_pm.txt": {"Experience writing product requirements and user stories", "figma",
                               "mixpanel", "amplitude", "Experience with Mixpanel or Amplitude",
                               "Experience with Figma"},
    }
    for name, want in expected.items():
        _, _, cov = pipeline.analyze(store, (DATA / name).read_text())
        assert set(cov["gaps"]) == want, name
