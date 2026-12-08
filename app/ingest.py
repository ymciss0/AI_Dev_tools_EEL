"""Person A: read uploaded files, clean the text, and send it to the right chunker.

The chunkers themselves are in app/chunkers.py (one per document type).
"""
import io
import re
import unicodedata
from pathlib import Path

# BULLET_RE is also imported from here by scripts/check_extraction.py.
from app.chunkers import (BULLET_RE, CV_SECTIONS, DATE_RE, REPORT_SECTIONS, chunk_cv,
                          chunk_generic, chunk_readme, chunk_report, detect_heading, section_for)
from app.schemas import Chunk

# Bullet symbols found in PDF and Word exports. All become "-".
# \uf0b7, \uf0a7, \uf076, \uf0d8, \uf0fc are Symbol/Wingdings private-use bullets.
BULLET_CHARS = "•●◦▪▫■□‣⁃∙·○➢➤►▶✓✔\uf0b7\uf0a7\uf076\uf0d8\uf0fc"
GLYPH_BULLET_RE = re.compile(rf"^[{re.escape(BULLET_CHARS)}]\s*|^o\s+(?=\S)")
INVISIBLE_RE = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad]")


def normalize_text(text: str) -> str:
    """Clean extracted text so PDF, DOCX and TXT look the same to the chunker."""
    text = unicodedata.normalize("NFKC", text)        # ligatures, odd spaces
    text = INVISIBLE_RE.sub("", text)
    text = re.sub(r"(\w)-\n([a-z])", r"\1\2", text)   # develop-\nment -> development
    lines = []
    for raw in text.splitlines():
        line = re.sub(r"[ \t]+", " ", raw).strip()
        line = GLYPH_BULLET_RE.sub("- ", line)
        lines.append(line)
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def read_file(data: bytes, filename: str) -> str:
    """Return clean plain text from a PDF, DOCX, TXT or MD file."""
    return normalize_text(_read_raw(data, filename))


def _read_raw(data: bytes, filename: str) -> str:
    """Return the raw extracted text, before cleaning."""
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


# One chunker per document type. To add a type: write its chunker, add it here
# and teach classify_document() to recognize it.
CHUNKERS = {"cv": chunk_cv, "report": chunk_report, "readme": chunk_readme,
            "generic": chunk_generic}


def classify_document(text: str, filename: str) -> str:
    """Guess the document type from the file name and the headings found.

    - .md files or files named README -> "readme"
    - Otherwise count distinct CV sections (experience, skills...) and report
      sections (data, methods, results...) among heading-shaped lines.
      2+ and more than the other type wins. "summary" counts for neither.
    - No clear winner: many bullets and dates -> "cv" (a CV without headings),
      else "generic".
    """
    name = filename.lower()
    if name.endswith((".md", ".markdown")) or "readme" in name:
        return "readme"
    cv, report = set(), set()
    for line in text.splitlines():
        h = detect_heading(line)
        if h:
            cv.add(section_for(h.title, CV_SECTIONS))
            report.add(section_for(h.title, REPORT_SECTIONS))
    cv -= {None, "skip", "summary"}
    report -= {None, "skip", "summary"}
    if len(cv) >= 2 and len(cv) > len(report):
        return "cv"
    if len(report) >= 2 and len(report) > len(cv):
        return "report"
    lines = text.splitlines()
    bullets = sum(1 for l in lines if BULLET_RE.match(l))
    dates = sum(1 for l in lines if DATE_RE.search(l))
    return "cv" if bullets >= 5 and dates >= 2 else "generic"


def chunk_text(text: str, source_doc: str) -> list[Chunk]:
    """Pick the chunker for this document type and run it."""
    return CHUNKERS[classify_document(text, source_doc)](text, source_doc)


class IngestError(ValueError):
    """A file we can't use. The message is written for the user, so the UI can show it as is."""


SUPPORTED = (".pdf", ".docx", ".txt", ".md", ".markdown")


def ingest(data: bytes, filename: str) -> list[Chunk]:
    """Read one file and return its chunks. Raises IngestError with a clear message."""
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED:
        raise IngestError(f"{filename}: {ext or 'this'} files are not supported. Use PDF, DOCX, TXT or MD.")
    try:
        text = read_file(data, filename)
    except Exception as e:
        raise IngestError(f"{filename}: could not read the file. Is it damaged or password-protected?") from e
    if not text.strip():
        raise IngestError(f"{filename}: no text found. If it is a scanned PDF (an image), "
                          "it isn't supported yet.")
    chunks = chunk_text(text, filename)
    if not chunks:
        raise IngestError(f"{filename}: text found, but nothing long enough to use.")
    return chunks
