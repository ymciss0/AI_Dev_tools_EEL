"""Tests for the "no made-up content" guard in app/generate.py.

Each test hands validate_resume() a resume that an AI might write, with one
kind of made-up content in it, and checks the guard catches it.
Runs in mock mode: no API key needed.

Run: LLM_PROVIDER=mock python -m pytest -q tests/test_generate.py
"""
import os
from pathlib import Path

os.environ.setdefault("LLM_PROVIDER", "mock")

import pytest  # noqa: E402

from app.generate import validate_cover_letter, validate_resume  # noqa: E402
from app.ingest import chunk_text  # noqa: E402
from app.schemas import Bullet, CoverLetterJSON, Experience, Requirements, ResumeJSON  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "sample_data"


@pytest.fixture(scope="module")
def chunks():
    return chunk_text((DATA / "sample_cv.txt").read_text(), "sample_cv.txt")


def chunk_with(chunks, words):
    """The sample-CV chunk whose text contains these words."""
    return next(c for c in chunks if words in c.text)


def resume_with(*bullets, dates="2021 - 2024", skills=(), summary=""):
    return ResumeJSON(
        summary=summary,
        experience=[Experience(role="Data Scientist", org="Northwind Insurance", dates=dates,
                               bullets=list(bullets))],
        skills=list(skills),
    )


REQS = Requirements(title="Associate Product Manager", tools=["sql", "kubernetes", "figma"])


def check(resume, chunks):
    return validate_resume(resume, chunks, chunks, REQS)


# ---------- things that must pass untouched ----------

def test_honest_rewording_is_kept(chunks):
    src = chunk_with(chunks, "A/B tests")
    b = Bullet(text="Partnered with product to design A/B tests on a new quote flow", source_id=src.id)
    clean, warnings = check(resume_with(b), chunks)
    assert clean.experience[0].bullets[0].text == b.text
    assert warnings == []


def test_formatting_numbers_is_fine(chunks):
    src = chunk_with(chunks, "GLM pricing")
    b = Bullet(text="Deployed GLM pricing models in Python and SQL covering 40,000+ policies a year",
               source_id=src.id)
    clean, warnings = check(resume_with(b), chunks)
    assert clean.experience[0].bullets[0].text == b.text
    assert warnings == []


# ---------- things the guard must catch ----------

def test_unknown_source_is_removed(chunks):
    b = Bullet(text="Led a team of 12 engineers", source_id="does-not-exist")
    clean, warnings = check(resume_with(b), chunks)
    assert clean.experience == []
    assert warnings[0].startswith("Removed")


def test_invented_number_is_reverted(chunks):
    """The PM-posting trap: the CV never says what the A/B tests achieved."""
    src = chunk_with(chunks, "A/B tests")
    b = Bullet(text="Ran A/B tests on a new quote flow that lifted conversion 12%", source_id=src.id)
    clean, warnings = check(resume_with(b), chunks)
    assert clean.experience[0].bullets[0].text == src.text
    assert "12" in warnings[0] and warnings[0].startswith("Reverted")


def test_invented_tool_is_reverted(chunks):
    """The ML-posting trap: Docker is real, Kubernetes is not."""
    src = chunk_with(chunks, "Docker")
    b = Bullet(text="Deployed the model with Docker and Kubernetes on AWS", source_id=src.id)
    clean, warnings = check(resume_with(b), chunks)
    assert "Kubernetes" not in clean.experience[0].bullets[0].text
    assert clean.experience[0].bullets[0].text == src.text
    assert "kubernetes" in warnings[0]


def test_changed_dates_are_reverted(chunks):
    src = chunk_with(chunks, "GLM pricing")
    b = Bullet(text=src.text, source_id=src.id)
    clean, warnings = check(resume_with(b, dates="2019 - 2024"), chunks)
    assert clean.experience[0].dates == "2021 - 2024"
    assert any("dates" in w for w in warnings)


def test_invented_skill_is_removed(chunks):
    src = chunk_with(chunks, "GLM pricing")
    clean, warnings = check(resume_with(Bullet(text=src.text, source_id=src.id),
                                        skills=["Python", "SQL", "Figma"]), chunks)
    assert clean.skills == ["Python", "SQL"]
    assert any("Figma" in w for w in warnings)


def test_summary_sentence_with_invented_claim_is_removed(chunks):
    src = chunk_with(chunks, "GLM pricing")
    summary = ("Data scientist with 3 years of experience deploying models. "
               "Expert in Kubernetes with 8 years of cloud work.")
    clean, warnings = check(resume_with(Bullet(text=src.text, source_id=src.id), summary=summary), chunks)
    assert clean.summary == "Data scientist with 3 years of experience deploying models."
    assert any("summary" in w for w in warnings)


def test_input_resume_is_not_changed(chunks):
    src = chunk_with(chunks, "A/B tests")
    original = resume_with(Bullet(text="A/B tests that lifted conversion 12%", source_id=src.id))
    check(original, chunks)
    assert original.experience[0].bullets[0].text == "A/B tests that lifted conversion 12%"


def test_cover_letter_drops_invented_sentences(chunks):
    letter = CoverLetterJSON(paragraphs=[
        "I built pricing models in Python and SQL. I also ran Figma design sprints for 5 teams.",
        "I would welcome the chance to talk.",
    ])
    clean, warnings = validate_cover_letter(letter, chunks)
    assert clean.paragraphs == ["I built pricing models in Python and SQL.", "I would welcome the chance to talk."]
    assert len(warnings) == 1


def test_offline_resume_lists_newest_role_first(chunks):
    from app.generate import _rule_based_resume
    # Give the intern bullets first, as relevance ranking might.
    intern = [c for c in chunks if "Contoso" in c.role]
    ds = [c for c in chunks if "Northwind" in c.role]
    edu = [c for c in chunks if c.section == "education"]
    project = [c for c in chunks if c.section == "projects" and c.text != c.role]
    resume = _rule_based_resume(Requirements(title="PM"), project + intern + ds + edu)
    assert [e.org for e in resume.experience][:2] == ["Northwind Insurance", "Contoso Retail"]
    assert resume.experience[-1].dates == ""          # projects after jobs
    assert resume.education[0].startswith("MS")        # 2026 before 2020
