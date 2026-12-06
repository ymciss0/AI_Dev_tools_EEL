"""Person A: read uploaded files and split them into Chunks.

One chunk = one bullet or one short paragraph, with its section and role.
"""
import hashlib
import io
import re
from pathlib import Path

from app.schemas import Chunk

SECTION_WORDS = {
    "experience": "experience", "work experience": "experience",
    "professional experience": "experience", "employment": "experience",
    "projects": "projects", "personal projects": "projects", "academic projects": "projects",
    "education": "education", "coursework": "coursework", "relevant coursework": "coursework",
    "skills": "skills", "technical skills": "skills", "certifications": "certifications",
    "summary": "summary", "profile": "summary", "publications": "publications",
    "leadership": "leadership", "volunteer": "volunteer", "awards": "awards",
}
BULLET_RE = re.compile(r"^\s*([-•*▪●◦–]|\d+[.)])\s+")
DATE_RE = re.compile(
    r"((jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+)?(19|20)\d{2}"
    r"(\s*[-–to]+\s*(((jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+)?(19|20)\d{2}|present|current))?",
    re.I,
)


def read_file(data: bytes, filename: str) -> str:
    """Return plain text from a PDF, DOCX, TXT or MD file."""
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if ext == ".docx":
        import docx
        d = docx.Document(io.BytesIO(data))
        lines = []
        for p in d.paragraphs:
            text = p.text.strip()
            if not text:
                continue
            # Word list items often have no bullet character in the text.
            if "List" in (p.style.name or "") and not BULLET_RE.match(text):
                text = "- " + text
            lines.append(text)
        for table in d.tables:
            for row in table.rows:
                lines.append(" | ".join(c.text.strip() for c in row.cells if c.text.strip()))
        return "\n".join(lines)
    return data.decode("utf-8", errors="ignore")


def _section_of(line: str) -> str | None:
    key = re.sub(r"[^a-z ]", "", line.lower()).strip()
    return SECTION_WORDS.get(key)


def _chunk_id(source: str, text: str) -> str:
    return hashlib.sha1(f"{source}::{text}".encode()).hexdigest()[:10]


def chunk_text(text: str, source_doc: str) -> list[Chunk]:
    """Split text into bullet-level chunks.

    Rules (simple on purpose, improve as needed):
    - A line matching a known heading starts a new section.
    - A bullet line starts a new chunk. Wrapped lines are joined to it.
    - A non-bullet line in experience/projects is treated as the role line.
    - Other long lines become their own chunk.
    """
    chunks: list[Chunk] = []
    section, role, date = "", "", ""
    current: list[str] = []

    def flush():
        nonlocal current
        body = " ".join(current).strip()
        if len(body) > 15:
            chunks.append(Chunk(id=_chunk_id(source_doc, body), text=body, source_doc=source_doc,
                                section=section, role=role, date=date))
        current = []

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            flush()
            continue
        sec = _section_of(line)
        if sec and len(line) < 40:
            flush()
            section, role, date = sec, "", ""
            continue
        if BULLET_RE.match(line):
            flush()
            current = [BULLET_RE.sub("", line)]
            continue
        if current and (line[0].islower() or current[-1].endswith((",", "and", "&"))):
            current.append(line)  # wrapped bullet line
            continue
        flush()
        if section in ("experience", "projects", "leadership", "volunteer") and len(line) < 120:
            role = line
            m = DATE_RE.search(line)
            date = m.group(0) if m else ""
            if section == "projects":   # a project title line is useful evidence too
                current = [line]
            continue
        current = [line]
    flush()

    # Drop exact duplicates (same doc uploaded twice, repeated lines).
    seen, unique = set(), []
    for c in chunks:
        if c.id not in seen:
            seen.add(c.id)
            unique.append(c)
    return unique


def ingest(data: bytes, filename: str) -> list[Chunk]:
    return chunk_text(read_file(data, filename), source_doc=filename)
