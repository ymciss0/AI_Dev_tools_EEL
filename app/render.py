"""Person C: render built-in docxtpl templates and convert to PDF.

Each exported resume bullet links to a source entry in the evidence appendix.
"""
import shutil
import subprocess
import tempfile
from pathlib import Path

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docxtpl import DocxTemplate

from app.schemas import Chunk, CoverLetterJSON, ResumeJSON

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"


def list_templates(kind: str = "resume") -> list[Path]:
    if kind not in ("resume", "cover"):
        raise ValueError("Unknown built-in template type")
    # The original repository contained blank style-only files. Rebuild them
    # when a developer runs the UI locally without rebuilding the Docker image.
    files = sorted(TEMPLATE_DIR.glob(f"{kind}_*.docx"))
    if not files or not any("{{ name }}" in p.text for p in docx.Document(files[0]).paragraphs):
        from scripts.make_templates import build_templates
        build_templates()
    return sorted(TEMPLATE_DIR.glob(f"{kind}_*.docx"))


def _bookmark(paragraph, name: str, index: int) -> None:
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(index))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(index))
    paragraph._p.insert(0, start)
    paragraph._p.append(end)


def _internal_link(paragraph, label: str, anchor: str) -> None:
    link = OxmlElement("w:hyperlink")
    link.set(qn("w:anchor"), anchor)
    run = OxmlElement("w:r")
    props = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0F766E")
    props.append(color)
    run.append(props)
    value = OxmlElement("w:t")
    value.text = label
    run.append(value)
    link.append(run)
    paragraph._p.append(link)


def _link_sources(out: Path, refs: dict[str, str]) -> None:
    d = docx.Document(out)
    anchors = {ref: f"evidence_{ref}" for ref in refs.values()}
    for p in d.paragraphs:
        content = p.text
        for ref, anchor in anchors.items():
            token = f"[{ref}]"
            if token not in content:
                continue
            if content.startswith(token):  # appendix entry
                _bookmark(p, anchor, int(ref[1:]))
            else:
                before, after = content.split(token, 1)
                p.text = before
                _internal_link(p, token, anchor)
                if after:
                    p.add_run(after)
            break
    d.save(out)


def render_resume(r: ResumeJSON, template: str | Path, out_path: str | Path,
                  sources: dict[str, Chunk] | None = None) -> Path:
    source_ids = list(dict.fromkeys(b.source_id for job in r.experience for b in job.bullets))
    refs = {source_id: f"S{i}" for i, source_id in enumerate(source_ids, 1)}
    evidence = sources or {}
    jobs = [
        {"role": e.role, "org": e.org, "dates": e.dates,
         "bullets": [{"text": b.text, "ref": refs[b.source_id]} for b in e.bullets]}
        for e in r.experience
    ]
    source_rows = [
        {"ref": ref, "source_doc": evidence[id_].source_doc if id_ in evidence else id_,
         "role": evidence[id_].role if id_ in evidence else "",
         "date": evidence[id_].date if id_ in evidence else "",
         "text": evidence[id_].text if id_ in evidence else "Source text unavailable"}
        for id_, ref in refs.items()
    ]
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = DocxTemplate(str(template))
    doc.render({"name": r.name or "Your Name", "contact": r.contact,
                "summary": r.summary, "experience": jobs, "skills": ", ".join(r.skills),
                "education": r.education, "sources": source_rows})
    doc.save(str(out))
    _link_sources(out, refs)
    return out


def render_cover_letter(c: CoverLetterJSON, template: str | Path, out_path: str | Path) -> Path:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = DocxTemplate(str(template))
    doc.render({"name": c.name or "Your Name", "contact": c.contact,
                "recipient": c.recipient or "Hiring Manager", "paragraphs": c.paragraphs,
                "closing": c.closing or "Sincerely,"})
    doc.save(str(out))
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
    pdf = src.with_suffix(".pdf")
    if not pdf.is_file():
        raise RuntimeError("LibreOffice exited without creating a PDF")
    return pdf
