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

# CVs drop much less: "Licenses & Certifications" must not match "licen".
CV_SKIP_WORDS = ["reference", "contact"]

CV_SECTIONS = [
    ("skip",           CV_SKIP_WORDS),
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


ROLE_SECTIONS = ("experience", "projects", "leadership", "volunteer")
ROLE_SEP_RE = re.compile(r" [—–|] |, | at | @ ")   # "Data Scientist, Acme — 2021", "Analyst at Acme"
MAX_HEADER_LINES = 3                               # company / title / dates on separate lines


def _is_date_only(line: str) -> bool:
    """'Jan 2021 - Present', '2020': the line is (almost) only a date."""
    m = DATE_RE.search(line)
    return bool(m) and len(line) - len(m.group(0)) <= 3


def _role_headers(lines: list[str]) -> set[int]:
    """Indexes of lines that form an entry header just before a bullet list.

    A header = 1 to 3 short lines (not a bullet, a heading or a sentence), directly
    followed by a bullet (no blank line between). Example:
        Northwind Insurance            <- header
        Data Scientist | 2021 - 2024   <- header
        - Built pricing models...
    """
    out = set()
    for i, line in enumerate(lines):
        if not BULLET_RE.match(line):
            continue
        j = i - 1
        while (j >= 0 and i - j <= MAX_HEADER_LINES and lines[j] and len(lines[j]) < 120
               and not lines[j].endswith(".")   # a sentence, not a title line
               and not BULLET_RE.match(lines[j]) and not accept_heading(detect_heading(lines[j]), "cv")):
            out.add(j)
            j -= 1
    return out


def chunk_cv(text: str, source_doc: str) -> list[Chunk]:
    """CV: one chunk per bullet, with section, role and date.

    Rules (simple on purpose, improve as needed):
    - A heading (see accept_heading) starts a new section.
    - A bullet line starts a new chunk. Wrapped lines are joined to it.
    - Role = the 1-3 lines just before a bullet list (joined with " | "), when
      we are in an experience/projects-like section, OR the lines contain a
      date or a separator ("—", "|", ",", " at "), OR it is a short title.
      So roles are found even when headings are missing or unknown.
    - In experience-like sections a line with a date is also a role
      (an entry described by a paragraph instead of bullets).
    - Outside those sections, a plain text line ends the current role.
    - Other long lines become their own chunk.
    """
    lines = [raw.strip() for raw in text.splitlines()]
    headers = _role_headers(lines)
    chunks: list[Chunk] = []
    section, role, date = "", "", ""
    current: list[str] = []
    header: list[str] = []

    def flush():
        nonlocal current
        body = " ".join(current).strip()
        if len(body) > 15 and section != "skip":
            chunks.append(Chunk(id=_chunk_id(source_doc, body), text=body, source_doc=source_doc,
                                section=section, role=role, date=date))
        current = []

    def set_role(text: str):
        nonlocal role, date
        role = text
        m = DATE_RE.search(text)
        date = m.group(0) if m else ""

    for i, line in enumerate(lines):
        if not line:
            flush()
            continue
        sec = accept_heading(detect_heading(line), "cv")
        if sec:
            flush()
            section, role, date = sec, "", ""
            header = []
            continue
        if BULLET_RE.match(line):
            flush()
            current = [BULLET_RE.sub("", line)]
            continue
        if current and (line[0].islower() or current[-1].endswith((",", "and", "&"))):
            current.append(line)  # wrapped bullet line
            continue
        flush()
        if i in headers:
            header.append(line)
            if i + 1 < len(lines) and BULLET_RE.match(lines[i + 1]):   # last header line
                block = " | ".join(header)
                if (section in ROLE_SECTIONS or DATE_RE.search(block) or ROLE_SEP_RE.search(block)
                        or (len(header) == 1 and _looks_like_title(block))):
                    set_role(block)
                    if section == "projects":   # a project title line is useful evidence too
                        current = [block]
                    header = []
                    continue
                current, header = [" ".join(header)], []   # not a role: keep as text
                flush()
            continue
        if section in ROLE_SECTIONS and len(line) < 120 and DATE_RE.search(line):
            set_role(line)
            continue
        if section not in ROLE_SECTIONS:
            role, date = "", ""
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
