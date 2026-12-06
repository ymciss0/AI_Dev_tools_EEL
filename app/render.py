"""Person C: fill a Word template and convert it to PDF.

A template is any .docx file. We keep its page setup, header, footer,
fonts and styles, clear the body, and write the content with these styles:
Title, Subtitle, Heading 1, Heading 2, List Bullet, Normal.
If a style is missing (e.g. a user's own file), we fall back to Normal.
"""
import shutil
import subprocess
import tempfile
from pathlib import Path

import docx
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml.ns import qn

from app.schemas import CoverLetterJSON, ResumeJSON

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"


def list_templates(kind: str = "resume") -> list[Path]:
    return sorted(TEMPLATE_DIR.glob(f"{kind}_*.docx"))


def _open_clean(template: str | Path):
    d = docx.Document(str(template))
    body = d.element.body
    for el in list(body):
        if el.tag != qn("w:sectPr"):
            body.remove(el)
    return d


def _para(d, text: str, style: str, fallback_prefix: str = ""):
    try:
        return d.add_paragraph(text, style=style)
    except KeyError:
        p = d.add_paragraph(fallback_prefix + text)
        if style in ("Title", "Heading 1", "Heading 2"):
            for run in p.runs:
                run.bold = True
        return p


def _content_width(d):
    s = d.sections[0]
    return s.page_width - s.left_margin - s.right_margin


def render_resume(r: ResumeJSON, template: str | Path, out_path: str | Path) -> Path:
    d = _open_clean(template)
    _para(d, r.name or "Your Name", "Title")
    if r.contact:
        _para(d, r.contact, "Subtitle")
    if r.summary:
        _para(d, "Summary", "Heading 1")
        _para(d, r.summary, "Normal")
    if r.experience:
        _para(d, "Experience", "Heading 1")
        for e in r.experience:
            head = e.role + (f" — {e.org}" if e.org else "")
            p = _para(d, head + (f"\t{e.dates}" if e.dates else ""), "Heading 2")
            p.paragraph_format.tab_stops.add_tab_stop(_content_width(d), WD_TAB_ALIGNMENT.RIGHT)
            for b in e.bullets:
                _para(d, b.text, "List Bullet", fallback_prefix="• ")
    if r.skills:
        _para(d, "Skills", "Heading 1")
        _para(d, ", ".join(r.skills), "Normal")
    if r.education:
        _para(d, "Education", "Heading 1")
        for line in r.education:
            _para(d, line, "Normal")
    out = Path(out_path)
    d.save(str(out))
    return out


def render_cover_letter(c: CoverLetterJSON, template: str | Path, out_path: str | Path) -> Path:
    d = _open_clean(template)
    _para(d, c.name or "Your Name", "Title")
    if c.contact:
        _para(d, c.contact, "Subtitle")
    _para(d, f"Dear {c.recipient or 'Hiring Manager'},", "Normal")
    for para in c.paragraphs:
        _para(d, para, "Normal")
    _para(d, c.closing or "Sincerely,", "Normal")
    _para(d, c.name, "Normal")
    out = Path(out_path)
    d.save(str(out))
    return out


def to_pdf(docx_path: str | Path, timeout: int = 90) -> Path:
    """Convert with LibreOffice (installed in the Docker image)."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("LibreOffice not found. Install it or use the Docker image.")
    src = Path(docx_path).resolve()
    with tempfile.TemporaryDirectory() as profile:  # separate profile avoids lock errors
        subprocess.run([soffice, f"-env:UserInstallation=file://{profile}", "--headless",
                        "--convert-to", "pdf", "--outdir", str(src.parent), str(src)],
                       check=True, capture_output=True, timeout=timeout)
    return src.with_suffix(".pdf")
