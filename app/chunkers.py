"""Person A: one chunker per document type. Each returns a list of Chunks."""
import hashlib
import re
from typing import NamedTuple

from app.schemas import Chunk

BULLET_RE = re.compile(r"^\s*([-•*▪●◦–]|\d+[.)])\s+")
DATE_RE = re.compile(
    r"((jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+)?(19|20)\d{2}"
    r"(\s*[-–to]+\s*(((jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+)?(19|20)\d{2}|present|current))?",
    re.I,
)


# ---------- Section keywords, one table per document type ----------
# A heading belongs to the FIRST section whose keyword starts a word in it.
# Order = priority: "Project Experience" -> projects, "Leadership Experience" -> leadership.
# To support a new heading, add one keyword to one line.

# Sections we drop in every document type (install steps, license, references...).
SKIP_WORDS = ["reference", "bibliograph", "acknowledg", "appendix", "licen", "contribut",
              "install", "setup", "set up", "getting started", "quick start", "quickstart",
              "usage", "how to run", "run it", "running", "requirements", "structure",
              "table of contents", "contents", "citation", "cite", "contact"]

CV_SECTIONS = [
    ("skip",           SKIP_WORDS),
    ("projects",       ["project"]),
    ("leadership",     ["leadership"]),
    ("volunteer",      ["volunteer"]),
    ("summary",        ["summary", "profile", "objective", "about"]),
    ("experience",     ["experience", "work", "employment", "history", "career", "internship"]),
    ("skills",         ["skill", "tool", "technolog", "competenc", "stack", "expertise"]),
    ("education",      ["education", "degree", "academic", "qualification"]),
    ("coursework",     ["coursework", "courses"]),
    ("certifications", ["certific", "license"]),
    ("publications",   ["publication"]),
    ("awards",         ["award", "honor", "achievement"]),
]

REPORT_SECTIONS = [   # also used for READMEs
    ("skip",       SKIP_WORDS),
    ("methods",    ["method", "approach", "pipeline", "implementation", "architecture",
                    "design", "system"]),
    ("data",       ["data", "dataset"]),
    ("results",    ["result", "evaluation", "experiment", "finding", "performance",
                    "analys", "benchmark"]),
    ("discussion", ["discussion", "limitation", "lesson", "future work"]),
    ("conclusion", ["conclusion"]),
    ("summary",    ["abstract", "overview", "summary", "introduction", "about",
                    "background", "motivation", "goal", "objective"]),
]


def section_for(title: str, table: list[tuple[str, list[str]]]) -> str | None:
    """Section name for a heading title, or None if no keyword matches."""
    t = title.lower()
    for section, words in table:
        if any(re.search(r"\b" + re.escape(w), t) for w in words):
            return section
    return None


# ---------- Heading shape (shared by all document types) ----------

MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")                    # "## Results"
NUM_HEADING_RE = re.compile(r"^(\d{1,2}(?:\.\d{1,2})*)\.?\s+([A-Za-z].*)$")  # "2.1 Pose estimation"
FENCE_RE = re.compile(r"^(```|~~~)")                                       # markdown code block


class Heading(NamedTuple):
    title: str   # text without "#", number, "**" or ending ":"
    level: int   # 1 = top level. "## x" -> 2, "2.1 x" -> 2
    kind: str    # "markdown", "numbered" or "plain"


def _clean_title(text: str) -> str:
    return re.sub(r"[*_`]+", "", text).strip().rstrip(":").strip()


def detect_heading(line: str) -> Heading | None:
    """Return a Heading if the line LOOKS like one. Shape only: meaning comes from the tables."""
    line = line.strip()
    m = MD_HEADING_RE.match(line)
    if m:
        return Heading(_clean_title(m.group(2)), len(m.group(1)), "markdown")
    if not line or len(line) > 60 or line.endswith((".", ",", ";", "!", "?")):
        return None
    m = NUM_HEADING_RE.match(line)
    if m and len(m.group(2).split()) <= 6:
        return Heading(_clean_title(m.group(2)), m.group(1).count(".") + 1, "numbered")
    if BULLET_RE.match(line) or not line[0].isalpha() or len(line.split()) > 6:
        return None
    return Heading(_clean_title(line), 1, "plain")


def _looks_like_title(title: str) -> bool:
    """ALL CAPS, Title Case, or 3 words or fewer. Rejects "Tools for the team"."""
    words = title.split()
    return (title.isupper() or len(words) <= 3
            or all(w[0].isupper() for w in words if len(w) > 3))


def accept_heading(h: Heading | None, doc_type: str) -> str | None:
    """Decide if a heading counts for this document type.

    Returns its section ("other" if unknown, "skip" to drop it), or None if
    the line is not a heading for this document type.
    """
    if h is None:
        return None
    if doc_type == "cv":
        sec = section_for(h.title, CV_SECTIONS)
        if h.kind == "markdown" or (h.kind == "plain" and h.title.isupper()):
            return sec or "other"
        if h.kind == "plain" and sec and _looks_like_title(h.title):
            return sec
        return None   # CVs don't number their headings: "1. Built tools" is a bullet
    if doc_type == "readme":
        return (section_for(h.title, REPORT_SECTIONS) or "other") if h.kind == "markdown" else None
    # report and generic
    sec = section_for(h.title, REPORT_SECTIONS)
    if doc_type == "generic":
        sec = sec or section_for(h.title, CV_SECTIONS)
    if h.kind in ("markdown", "numbered"):
        return sec or "other"
    if sec and _looks_like_title(h.title):
        return sec
    return None


def find_headings(text: str, doc_type: str) -> list[tuple[str, str]]:
    """All accepted headings as (title, section). Used by tests and the classifier."""
    out, in_code = [], False
    for line in text.splitlines():
        if FENCE_RE.match(line.strip()):
            in_code = not in_code
            continue
        if in_code:
            continue
        h = detect_heading(line)
        sec = accept_heading(h, doc_type)
        if sec:
            out.append((h.title, sec))
    return out


# ---------- Chunkers ----------

def _chunk_id(source: str, text: str) -> str:
    return hashlib.sha1(f"{source}::{text}".encode()).hexdigest()[:10]


def dedupe(chunks: list[Chunk]) -> list[Chunk]:
    """Drop exact duplicates (same doc uploaded twice, repeated lines)."""
    seen, unique = set(), []
    for c in chunks:
        if c.id not in seen:
            seen.add(c.id)
            unique.append(c)
    return unique


def chunk_cv(text: str, source_doc: str) -> list[Chunk]:
    """CV: one chunk per bullet, with section, role and date.

    Rules (simple on purpose, improve as needed):
    - A heading (see accept_heading) starts a new section.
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
        if len(body) > 15 and section != "skip":
            chunks.append(Chunk(id=_chunk_id(source_doc, body), text=body, source_doc=source_doc,
                                section=section, role=role, date=date))
        current = []

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            flush()
            continue
        sec = accept_heading(detect_heading(line), "cv")
        if sec:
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

    return dedupe(chunks)


def chunk_sections(text: str, source_doc: str, doc_type: str) -> list[Chunk]:
    """Report, README or generic text: paragraphs under headings.

    - Headings set the section. An unknown sub-heading ("2.1 Pose estimation")
      keeps its parent's section ("methods").
    - Skipped sections (install, license, references...) and code blocks are dropped.
    - A README's first "# Title" becomes the role of every chunk; the text
      under it, before the first section, is the summary.
    - Lines are joined into one chunk until a blank line, a bullet, or a
      sentence end once the chunk has 40+ words (PDFs have no blank lines).
    Step 2 will improve: size cap, markdown cleanup, tables, report title.
    """
    chunks: list[Chunk] = []
    section, role = "", ""
    parent_level = None            # level of the last real section heading
    current: list[str] = []
    in_code = False

    def flush():
        nonlocal current
        body = " ".join(current).strip()
        if len(body) > 15 and section != "skip":
            chunks.append(Chunk(id=_chunk_id(source_doc, body), text=body, source_doc=source_doc,
                                section=section, role=role))
        current = []

    for raw in text.splitlines():
        line = raw.strip()
        if FENCE_RE.match(line):
            flush()
            in_code = not in_code
            continue
        if in_code:
            continue
        if not line:
            flush()
            continue
        h = detect_heading(line)
        sec = accept_heading(h, doc_type)
        if sec:
            flush()
            if doc_type == "readme" and h.level == 1 and not role and not chunks:
                role, section = h.title, "summary"      # README title
            elif sec == "other" and parent_level is not None and h.level > parent_level:
                pass                                     # sub-heading: keep parent section
            else:
                section, parent_level = sec, h.level
            continue
        if BULLET_RE.match(line):
            flush()
            current = [BULLET_RE.sub("", line)]
            continue
        current.append(line)
        if line.endswith((".", "!", "?")) and len(" ".join(current).split()) >= 40:
            flush()
    flush()
    return dedupe(chunks)


def chunk_report(text: str, source_doc: str) -> list[Chunk]:
    return chunk_sections(text, source_doc, "report")


def chunk_readme(text: str, source_doc: str) -> list[Chunk]:
    return chunk_sections(text, source_doc, "readme")


def chunk_generic(text: str, source_doc: str) -> list[Chunk]:
    return chunk_sections(text, source_doc, "generic")
