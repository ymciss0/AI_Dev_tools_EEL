"""End-to-end test in mock mode. No API key or Chroma needed.

Run: LLM_PROVIDER=mock pytest -q
"""
import os
import shutil
from pathlib import Path

os.environ.setdefault("LLM_PROVIDER", "mock")

import pytest  # noqa: E402

from app import pipeline, render  # noqa: E402
from app.ingest import chunk_text  # noqa: E402
from app.store import MemoryStore  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "sample_data"


@pytest.fixture
def store():
    s = MemoryStore("test")
    pipeline.add_documents(s, [((DATA / "sample_cv.txt").read_bytes(), "sample_cv.txt")])
    return s


def test_chunking_keeps_bullets_and_roles():
    chunks = chunk_text((DATA / "sample_cv.txt").read_text(), "cv")
    glm = [c for c in chunks if "GLM pricing" in c.text]
    assert len(glm) == 1
    assert glm[0].section == "experience"
    assert "Northwind" in glm[0].role
    assert glm[0].date.startswith("2021")


def test_analyze_finds_gaps(store):
    posting = (DATA / "job_posting_pm.txt").read_text()
    reqs, matches, cov = pipeline.analyze(store, posting)
    assert "sql" in reqs.tools
    by_req = {m.requirement: m for m in matches}
    assert by_req["sql"].covered
    assert not by_req["figma"].covered        # not in the CV, must be a gap
    assert "figma" in cov["gaps"]


def test_resume_is_grounded(store, tmp_path):
    posting = (DATA / "job_posting_mle.txt").read_text()
    reqs, matches, _ = pipeline.analyze(store, posting)
    resume, warnings, kw = pipeline.build_resume(store, reqs, matches, "Jordan Rivera", "jordan@example.com")
    ids = {c.id for c in store.all_chunks()}
    bullets = [b for e in resume.experience for b in e.bullets]
    assert bullets and all(b.source_id in ids for b in bullets)
    assert "kubernetes" not in [s.lower() for s in resume.skills]   # not in the CV
    assert kw["after"]["score"] > 0

    out = render.render_resume(resume, render.list_templates("resume")[0], tmp_path / "r.docx")
    assert out.exists() and out.stat().st_size > 0
    letter = pipeline.build_cover_letter(store, reqs, matches, "Jordan Rivera")
    out2 = render.render_cover_letter(letter, render.list_templates("cover")[0], tmp_path / "c.docx")
    assert out2.exists()


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice not installed")
def test_pdf(store, tmp_path):
    reqs, matches, _ = pipeline.analyze(store, (DATA / "job_posting_pm.txt").read_text())
    resume, _, _ = pipeline.build_resume(store, reqs, matches, "Jordan Rivera")
    pdf = render.to_pdf(render.render_resume(resume, render.list_templates("resume")[0], tmp_path / "r.docx"))
    assert pdf.exists()
