"""Ingestion tests: headings, document types, CV roles and error messages.

Run: pytest tests/test_ingest.py -v
No API key or model needed.
"""
import io
from pathlib import Path

import pytest

from app.chunkers import (CV_SECTIONS, MAX_WORDS, REPORT_SECTIONS, _course, chunk_cv, clean_markdown,
                          find_headings, section_for)
from app.ingest import IngestError, chunk_text, classify_document, ingest, normalize_text, read_file

DATA = Path(__file__).resolve().parent.parent / "sample_data"
CV_TXT = (DATA / "sample_cv.txt").read_text()
HEADINGS = ("SUMMARY", "EXPERIENCE", "PROJECTS", "EDUCATION", "SKILLS")


def load(name: str) -> str:
    return read_file((DATA / name).read_bytes(), name)


# ---------- 1. Golden heading names -> section ----------
# Found a new heading in a real CV or report? Add it here first, see it fail,
# then add the keyword to the table in app/chunkers.py.

CV_HEADINGS = [
    ("Experience", "experience"), ("Work Experience", "experience"),
    ("Professional Experience", "experience"), ("Work History", "experience"),
    ("Employment History", "experience"), ("Relevant Experience", "experience"),
    ("Internships", "experience"),
    ("Projects", "projects"), ("Academic Projects", "projects"), ("Project Experience", "projects"),
    ("Skills", "skills"), ("Technical Skills", "skills"), ("Technical Skills & Tools", "skills"),
    ("Technologies", "skills"), ("Core Competencies", "skills"),
    ("Education", "education"), ("Education & Certifications", "education"),
    ("Academic Background", "education"),
    ("Summary", "summary"), ("Professional Summary", "summary"), ("Profile", "summary"),
    ("Career Objective", "summary"), ("About Me", "summary"),
    ("Relevant Coursework", "coursework"),
    ("Certifications", "certifications"), ("Licenses & Certifications", "certifications"),
    ("Leadership Experience", "leadership"), ("Volunteer Experience", "volunteer"),
    ("Publications", "publications"), ("Honors & Awards", "awards"),
    ("References", "skip"),
]

REPORT_HEADINGS = [
    ("Abstract", "summary"), ("Introduction", "summary"), ("Overview", "summary"),
    ("Background", "summary"),
    ("Data", "data"), ("Dataset", "data"),
    ("Methods", "methods"), ("Methodology", "methods"), ("Approach", "methods"),
    ("Pipeline overview", "methods"), ("Implementation", "methods"),
    ("System Architecture", "methods"),
    ("Results", "results"), ("Evaluation", "results"), ("Experiments", "results"),
    ("Analyses", "results"), ("Findings", "results"),
    ("Discussion", "discussion"), ("Limitations", "discussion"),
    ("Conclusion", "conclusion"), ("Conclusions", "conclusion"),
    ("Installation", "skip"), ("Getting Started", "skip"), ("Usage", "skip"),
    ("Run it", "skip"), ("Repo structure", "skip"), ("License", "skip"),
    ("References", "skip"), ("Acknowledgments", "skip"), ("Contributing", "skip"),
]


@pytest.mark.parametrize("title,section", CV_HEADINGS)
def test_cv_heading(title, section):
    assert section_for(title, CV_SECTIONS) == section


@pytest.mark.parametrize("title,section", REPORT_HEADINGS)
def test_report_heading(title, section):
    assert section_for(title, REPORT_SECTIONS) == section


# ---------- 2. Headings found in the sample files ----------

def test_readme_headings():
    text = load("README_ecommerce_growth_analytics.md")
    assert find_headings(text, "readme") == [
        ("ShopLens — E-Commerce Growth Analytics", "other"),   # the title, used as role
        ("Pipeline overview", "methods"), ("Analyses", "results"),
        ("Repo structure", "skip"), ("Run it", "skip"), ("License", "skip"),
    ]


def test_report_headings():
    text = load("report_formcheck_cv.pdf")
    titles = [t for t, _ in find_headings(text, "report")]
    assert titles == ["Abstract", "Data", "Methods", "Pose estimation",
                      "Joint angles and rep segmentation", "Form assessment", "Feedback app",
                      "Results", "Discussion", "Summary"]


def test_not_headings():
    """Lines that look a bit like headings but are not."""
    cv = "EXPERIENCE\nData Scientist, Acme — 2021 - 2024\n- Built tools for analysts\n1. Built tools\n"
    assert find_headings(cv, "cv") == [("EXPERIENCE", "experience")]
    assert find_headings("```\n# just a comment\n```\n## Results\n", "readme") == [("Results", "results")]


# ---------- 3. Document type ----------

@pytest.mark.parametrize("name,doc_type", [
    ("sample_cv.txt", "cv"), ("sample_cv.docx", "cv"), ("sample_cv.pdf", "cv"),
    ("README_ecommerce_growth_analytics.md", "readme"), ("report_formcheck_cv.pdf", "report"),
])
def test_classify(name, doc_type):
    assert classify_document(load(name), name) == doc_type


def test_classify_cv_without_headings():
    text = "\n".join(l for l in CV_TXT.splitlines() if l not in HEADINGS)
    assert classify_document(text, "cv.txt") == "cv"   # many bullets and dates


# ---------- 4. CV: same chunks from TXT, DOCX and PDF ----------

def test_cv_formats_give_same_chunks():
    expected = [(c.text, c.section, c.role) for c in chunk_text(load("sample_cv.txt"), "cv")]
    assert len(expected) == 18
    for name in ("sample_cv.docx", "sample_cv.pdf"):
        got = [(c.text, c.section, c.role) for c in chunk_text(load(name), "cv")]
        assert got == expected, name


def test_pdf_bullet_glyphs_are_cleaned():
    assert normalize_text(" Built models\n▪ Wrote SQL") == "- Built models\n- Wrote SQL"
    assert normalize_text("develop-\nment of ﬁles") == "development of files"


# ---------- 5. CV variants: sections and roles ----------

NORTHWIND = "Data Scientist, Northwind Insurance — 2021 - 2024"
GLM = "GLM pricing"   # a bullet under the Northwind role


def _variant(**replace) -> str:
    text = CV_TXT
    for old, new in replace.items():
        text = text.replace(old, new)
    return text


def _chunk(chunks, contains):
    found = [c for c in chunks if contains in c.text]
    assert len(found) == 1, contains
    return found[0]


@pytest.mark.parametrize("name,text", [
    ("original", CV_TXT),
    ("no summary", CV_TXT.replace("SUMMARY\nData scientist with 3 years of experience building "
                                  "and deploying machine learning models.\n", "")),
    ("colons", _variant(EXPERIENCE="Experience:", SKILLS="Skills:")),
    ("renamed", _variant(SUMMARY="Professional Summary", EXPERIENCE="Work History",
                         SKILLS="Technical Skills & Tools", EDUCATION="Education & Certifications")),
    ("other order", CV_TXT.split("SKILLS")[0].replace("EXPERIENCE", "SKILLS\n" + CV_TXT.split("SKILLS\n")[1] + "\nEXPERIENCE")),
])
def test_cv_variants_keep_sections_and_roles(name, text):
    chunks = chunk_text(text, "cv.txt")
    glm = _chunk(chunks, GLM)
    assert glm.section == "experience"
    assert glm.role == NORTHWIND
    assert glm.date == "2021 - 2024"
    assert _chunk(chunks, "Fine-tuned a BERT").role == "Restaurant Review Sentiment App"
    assert _chunk(chunks, "Python, SQL, R").section == "skills"


@pytest.mark.parametrize("header,role,date", [
    ("Data Scientist, Northwind Insurance\nJan 2021 - Dec 2024",
     "Data Scientist, Northwind Insurance | Jan 2021 - Dec 2024", "Jan 2021 - Dec 2024"),
    ("Northwind Insurance\nData Scientist\n2021 - 2024",
     "Northwind Insurance | Data Scientist | 2021 - 2024", "2021 - 2024"),
    ("Data Scientist at Northwind Insurance (2021 - 2024)",
     "Data Scientist at Northwind Insurance (2021 - 2024)", "2021 - 2024"),
])
def test_cv_role_formats(header, role, date):
    glm = _chunk(chunk_text(CV_TXT.replace(NORTHWIND, header), "cv.txt"), GLM)
    assert (glm.role, glm.date) == (role, date)


@pytest.mark.parametrize("keep_blank_lines", [True, False])   # False = like a PDF
def test_cv_without_headings_still_finds_roles(keep_blank_lines):
    lines = [l for l in CV_TXT.splitlines() if l not in HEADINGS]
    if not keep_blank_lines:
        lines = [l for l in lines if l.strip()]
    chunks = chunk_text("\n".join(lines), "cv.txt")
    assert _chunk(chunks, GLM).role == NORTHWIND
    assert _chunk(chunks, "churn").role == "Data Analyst Intern, Contoso Retail — 2020"
    assert _chunk(chunks, "Fine-tuned a BERT").role == "Restaurant Review Sentiment App"
    assert _chunk(chunks, "MS in Data Science").role == ""   # education keeps no project role


# A PDF cuts long bullets at the page width; the rest can start with a capital,
# a number or a dash. Text as pypdf gives it for a LibreOffice-made PDF.
WRAP_ROLE = "Data Scientist, Northwind Insurance — 2021 - 2024"
WRAP_BULLET = "- Built a customer churn model in scikit-learn and deployed it as a batch job on"


@pytest.mark.parametrize("rest", ["AWS SageMaker for three regional teams",
                                  "30% fewer cancellations in the first quarter",
                                  "– saving two days of work each month",
                                  "2. It now serves one million users a day"])
def test_pdf_wrapped_bullet_is_joined(rest):
    text = "\n".join(["EXPERIENCE", WRAP_ROLE, WRAP_BULLET, rest,
                      "- Second bullet with enough text to be kept"])
    chunks = chunk_cv(text, "cv.pdf")
    assert [c.text for c in chunks] == [WRAP_BULLET[2:] + " " + rest,
                                        "Second bullet with enough text to be kept"]
    assert {c.role for c in chunks} == {WRAP_ROLE}   # the rest never becomes a role


@pytest.mark.parametrize("after, role", [
    (["Northwind Labs", "Analyst | 2019 - 2021"], "Northwind Labs | Analyst | 2019 - 2021"),
    (["Contoso Retail — Analyst"], "Contoso Retail — Analyst"),
    (["Review Classifier"], "Review Classifier"),          # a project title, no date
])
def test_new_entry_after_full_width_bullet_is_not_joined(after, role):
    text = "\n".join(["EXPERIENCE", WRAP_ROLE, WRAP_BULLET + " AWS"] + after +
                     ["- Second bullet with enough text to be kept"])
    chunks = chunk_cv(text, "cv.pdf")
    assert chunks[0].text == WRAP_BULLET[2:] + " AWS"
    assert _chunk(chunks, "Second bullet").role == role


def test_numbered_list_is_not_joined():
    text = "\n".join(["EXPERIENCE", WRAP_ROLE, "1. " + WRAP_BULLET[2:], "2. Second bullet with enough text"])
    assert len(chunk_cv(text, "cv.pdf")) == 2


# ---------- 6. Report and README chunks ----------

def test_readme_chunks():
    chunks = ingest((DATA / "README_ecommerce_growth_analytics.md").read_bytes(), "README.md")
    assert {c.section for c in chunks} == {"summary", "methods", "results"}
    assert all(c.role == "ShopLens — E-Commerce Growth Analytics" for c in chunks)
    assert all(c.date == "Spring 2026" for c in chunks)                     # from the intro
    text = " ".join(c.text for c in chunks)
    assert "pip install" not in text and "airflow standalone" not in text   # "Run it" skipped
    assert "raw CSVs" not in text                                           # code block dropped


def test_readme_has_no_badges_or_markdown():
    chunks = ingest((DATA / "README_ecommerce_growth_analytics.md").read_bytes(), "README.md")
    text = " ".join(c.text for c in chunks)
    assert "img.shields.io" not in text and "**" not in text and "`" not in text
    assert _chunk(chunks, "Ingest and clean").text.startswith("Ingest and clean (pipeline/clean.py)")


@pytest.mark.parametrize("line,clean", [
    ("![CI](https://x/y.svg) ![License](https://x/z.svg)", ""),
    ("**Bold** and `code` and [a link](http://z)", "Bold and code and a link"),
    ("> quoted **`nested`**", "quoted nested"),
    ("snake_case_name and 2 * 3 * 4 stay", "snake_case_name and 2 * 3 * 4 stay"),
])
def test_clean_markdown(line, clean):
    assert clean_markdown(line) == clean


def test_report_chunks():
    chunks = ingest((DATA / "report_formcheck_cv.pdf").read_bytes(), "report.pdf")
    by_section = {c.section for c in chunks}
    assert {"summary", "data", "methods", "results", "discussion"} <= by_section
    assert _chunk(chunks, "MediaPipe Pose").section == "methods"   # under "2.1", keeps "methods"
    abstract = _chunk(chunks, "Poor form during squats")
    assert "98.1%" in abstract.text                               # not cut mid-sentence


def test_report_title_date_and_subsections():
    chunks = ingest((DATA / "report_formcheck_cv.pdf").read_bytes(), "report.pdf")
    title = ("FormCheck: Real-Time Feedback on Leg Day Exercises with Pose Estimation"
             " (Applied Computer Vision)")
    assert all(c.role.startswith(title) for c in chunks)          # title on every chunk
    assert all(c.date == "Fall 2025" for c in chunks)
    assert _chunk(chunks, "MediaPipe Pose").role == title + " › Pose estimation"
    assert _chunk(chunks, "Rep counting was accurate").role == title   # sub-heading ends at "3. Results"
    text = " ".join(c.text for c in chunks)
    assert "Musa Okafor" not in text                              # front matter is not a chunk
    assert "0.91 0.74" not in text and "0.94 0.86" not in text    # table rows dropped
    assert "Table 1. Form error detection" in text                # caption kept


@pytest.mark.parametrize("line,course", [
    ("Applied Computer Vision — Final Project Report, Fall 2025", "Applied Computer Vision"),
    ("CS 231N | Spring 2024", "CS 231N"),
    ("Final Project Report, 2023", ""),
])
def test_course_from_front_matter(line, course):
    assert _course(line) == course


def test_long_paragraph_is_split_on_sentences():
    para = " ".join(f"Sentence {i} says something useful about the project here." for i in range(40))
    chunks = chunk_text("# Notes\n\n" + para, "notes.txt")
    assert len(chunks) > 1
    assert all(len(c.text.split()) <= MAX_WORDS for c in chunks)
    assert all(c.text.endswith(".") for c in chunks)              # cut between sentences
    assert " ".join(c.text for c in chunks) == para               # nothing lost


# ---------- 7. Errors ----------

def _blank_pdf() -> bytes:
    from pypdf import PdfWriter
    w, buf = PdfWriter(), io.BytesIO()
    w.add_blank_page(612, 792)
    w.write(buf)
    return buf.getvalue()


@pytest.mark.parametrize("data,name,message", [
    (b"", "empty.txt", "no text found"),
    (b"  \n\n ", "spaces.txt", "no text found"),
    (None, "scanned.pdf", "scanned PDF"),
    (b"not a pdf", "broken.pdf", "could not read"),
    (b"\x89PNG", "photo.png", "not supported"),
    (b"Jordan", "short.txt", "nothing long enough"),
])
def test_errors(data, name, message):
    with pytest.raises(IngestError, match=message) as err:
        ingest(_blank_pdf() if data is None else data, name)
    assert str(err.value).startswith(name)   # the user sees which file failed
