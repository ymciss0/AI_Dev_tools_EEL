"""The FAISS UI must discard results when their inputs change."""
import os
from pathlib import Path

os.environ.setdefault("LLM_PROVIDER", "mock")
os.environ.setdefault("EMBED_PROVIDER", "mock")
os.environ.setdefault("RERANKER", "none")

from streamlit.testing.v1 import AppTest  # noqa: E402

from app import config, pipeline  # noqa: E402


def test_posting_and_contact_changes_invalidate_generated_results(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STORE_DIR", str(tmp_path / "faiss"))
    data = Path(__file__).resolve().parent.parent / "sample_data"
    at = AppTest.from_file(data.parent / "ui" / "streamlit_app.py").run(timeout=30)
    assert not at.exception
    assert type(at.session_state.store).__name__ == "FaissStore"
    pipeline.add_documents(at.session_state.store,
                           [((data / "sample_cv.txt").read_bytes(), "sample_cv.txt")])
    at.run(timeout=30)
    at.text_area[0].set_value((data / "job_posting_pm.txt").read_text()).run(timeout=30)
    next(b for b in at.button if b.label == "Analyze").click().run(timeout=30)
    next(b for b in at.button if b.label == "Generate resume").click().run(timeout=30)
    assert "resume" in at.session_state and not at.exception

    at.text_input[0].set_value("Taylor Rivera").run(timeout=30)
    assert "resume" not in at.session_state
    at.text_area[0].set_value("New role\nRequirements\n- SQL").run(timeout=30)
    assert "matches" not in at.session_state and not at.exception


def test_alternative_tools_show_in_the_table(tmp_path, monkeypatch):
    """"AWS, GCP, or Azure" with AWS in the CV: GCP is shown as not needed, not as a crash or a claim."""
    monkeypatch.setattr(config, "STORE_DIR", str(tmp_path / "faiss"))
    data = Path(__file__).resolve().parent.parent / "sample_data"
    at = AppTest.from_file(data.parent / "ui" / "streamlit_app.py").run(timeout=30)
    pipeline.add_documents(at.session_state.store,
                           [((data / "sample_cv.txt").read_bytes(), "sample_cv.txt")])
    at.run(timeout=30)
    at.text_area[0].set_value((data / "job_posting_mle.txt").read_text()).run(timeout=30)
    next(b for b in at.button if b.label == "Analyze").click().run(timeout=30)
    assert not at.exception
    table = next(d.value for d in at.dataframe if "Requirement" in d.value.columns).set_index("Requirement")
    assert table.loc["gcp", ""] == "➖"
    assert table.loc["gcp", "Best evidence"] == "Not needed: you have aws"
