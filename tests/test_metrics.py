"""Tests for app/metrics.py and scripts/evaluate.py. Mock mode, no API key.

Run: LLM_PROVIDER=mock python -m pytest -q tests/test_metrics.py
"""
import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("LLM_PROVIDER", "mock")

from app import metrics  # noqa: E402
from app.schemas import Chunk, Match, Requirements  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

MLE = Requirements(
    must_have=["Experience with PyTorch or TensorFlow", "Strong Python and SQL"],
    nice_to_have=["Terraform"],
    tools=["pytorch", "tensorflow", "python", "sql", "terraform"],
)


def test_or_group_counts_once():
    units = {u["label"]: u for u in metrics.keyword_units(MLE)}
    assert "pytorch or tensorflow" in units
    assert "pytorch" not in units and "tensorflow" not in units


def test_must_have_keywords_weigh_double():
    units = {u["label"]: u["weight"] for u in metrics.keyword_units(MLE)}
    assert units["python"] == 2.0
    assert units["terraform"] == 1.0


def test_having_one_alternative_is_full_credit():
    cov = metrics.keyword_coverage(MLE, "Built models in PyTorch with Python and SQL")
    assert "pytorch or tensorflow" in cov["found"]
    assert cov["missing"] == ["terraform"]
    # weights: or-group 2 + python 2 + sql 2 + terraform 1 = 7; found 6
    assert abs(cov["score"] - 6 / 7) < 1e-9


def test_top_coverage_counts_only_first_n():
    c = Chunk(id="1", text="Wrote SQL queries", source_doc="cv")
    m = Match(requirement="Strong SQL skills", kind="must_have", chunks=[c], covered=True)
    assert metrics.top_coverage([m], ["Wrote SQL queries"], n=5)["score"] == 1.0
    assert metrics.top_coverage([m], ["a", "b", "Wrote SQL queries"], n=2)["score"] == 0.0


def test_label_agreement_skips_partial():
    ms = [Match(requirement="A", kind="must_have", covered=True),
          Match(requirement="B", kind="must_have", covered=True),
          Match(requirement="C", kind="must_have", covered=False)]
    labels = [{"requirement": "A", "status": "covered"},
              {"requirement": "B", "status": "partial"},
              {"requirement": "C", "status": "covered"}]
    res = metrics.label_agreement(ms, labels)
    assert res["score"] == 0.5 and res["disagree"] == ["C"] and len(res["partial"]) == 1


def test_grounding_stats_counts_warnings():
    from app.schemas import ResumeJSON
    w = ["Reverted bullet to your original wording ...", "Removed bullet with unknown source: ...",
         "Removed skills not found in your documents: ['Figma']"]
    s = metrics.grounding_stats(w, ResumeJSON())
    assert (s["bullets_reverted"], s["bullets_removed"], s["other_fixes"]) == (1, 1, 1)


def test_evaluate_script_runs(tmp_path):
    env = {**os.environ, "LLM_PROVIDER": "mock"}
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "evaluate.py"), "--out", str(tmp_path)],
                       capture_output=True, text=True, env=env, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    summary = (tmp_path / "summary.md").read_text()
    assert "caught 5 of 5" in summary
    assert (tmp_path / "retrieval_check.csv").exists()
    assert (tmp_path / "blind" / "answer_key.json").exists()
