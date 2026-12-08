"""Part C integration checks for built-in templates and source traceability."""
import os
from pathlib import Path

os.environ.setdefault("LLM_PROVIDER", "mock")

from docx import Document  # noqa: E402

from app import pipeline, render  # noqa: E402
from app.store import MemoryStore  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "sample_data"


def test_resume_export_links_each_bullet_to_source(tmp_path):
    store = MemoryStore("export-test")
    pipeline.add_documents(store, [((DATA / "sample_cv.txt").read_bytes(), "sample_cv.txt")])
    reqs, matches, _ = pipeline.analyze(store, (DATA / "job_posting_pm.txt").read_text())
    resume, _, _ = pipeline.build_resume(store, reqs, matches, "Jordan Rivera")
    source_map = {c.id: c for c in store.all_chunks()}
    out = render.render_resume(resume, render.list_templates()[0],
                               tmp_path / "resume.docx", sources=source_map)
    document = Document(out)
    xml = document.element.xml
    bullets = [b for job in resume.experience for b in job.bullets]
    assert bullets
    assert "Evidence sources" in [p.text for p in document.paragraphs]
    assert xml.count('w:hyperlink w:anchor="evidence_S') == len(bullets)
    assert xml.count('w:bookmarkStart w:id=') >= len({b.source_id for b in bullets})
    for bullet in bullets:
        assert source_map[bullet.source_id].text in xml


def test_only_built_in_templates_are_listed():
    assert len(render.list_templates("resume")) == 3
    assert len(render.list_templates("cover")) == 2
    assert "{{ name }}" in [p.text for p in Document(render.list_templates()[0]).paragraphs]
