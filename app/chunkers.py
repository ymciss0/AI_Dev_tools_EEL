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


WRAP_RATIO = 0.8                                    # a line this close to the widest line ran out of room
WRAP_MARKER_RE = re.compile(r"^\s*(–|\d+[.)])\s+")   # "– saving..." / "2. It..." can be the rest of a line
HEADER_SEP_RE = re.compile(r" [—–|] ")              # "Acme — Data Scientist", "Analyst | 2021"


def _wrap_width(lines: list[str]) -> int:
    """Widest line, ignoring rare very long ones (URLs, skill lists)."""
    lengths = sorted(len(l) for l in lines if l)
    return lengths[int(0.95 * (len(lengths) - 1))] if lengths else 0


def _is_wrap(lines: list[str], i: int, last: str, width: int, headers: set[int]) -> bool:
    """Is lines[i] the rest of a bullet whose last line was `last`?

    PDFs cut long bullets into lines of the page width. The rest can start
    with a capital, a number or a dash ("AWS SageMaker for 3 teams").
    Joined when the line above is nearly full width and lines[i] does not
    look like the start of a new entry (a date, "—" or "|", a heading, or
    a short title just before a bullet list, like a project name).
    """
    line = lines[i]
    if not width or len(last) < WRAP_RATIO * width or last.endswith((".", ":", "!", "?")):
        return False
    if DATE_RE.search(line) or HEADER_SEP_RE.search(line) or accept_heading(detect_heading(line), "cv"):
        return False
    if i in headers:
        # Lines up to the next bullet form an entry header if one has a date or a separator.
        block = []
        j = i
        while j < len(lines) and j in headers:
            block.append(lines[j])
            j += 1
        if any(DATE_RE.search(b) or HEADER_SEP_RE.search(b) for b in block):
            return False
        if line[0].isupper() and _looks_like_title(line):
            return False
    return True


def chunk_cv(text: str, source_doc: str) -> list[Chunk]:
    """CV: one chunk per bullet, with section, role and date.

    Rules (simple on purpose, improve as needed):
    - A heading (see accept_heading) starts a new section.
    - A bullet line starts a new chunk. Wrapped lines are joined to it: a line
      starting lowercase, after ",", "and", "&", or after a nearly full-width
      line (PDF wrap, see _is_wrap).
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
    width = _wrap_width(lines)
    chunks: list[Chunk] = []
    section, role, date = "", "", ""
    current: list[str] = []
    marker = ""                   # bullet kind of the current chunk: "-", "•", "number"...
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
        bullet = BULLET_RE.match(line)
        if bullet:
            kind = "number" if bullet.group(1)[0].isdigit() else bullet.group(1)
            # "– saving..." or "2. It..." under a full-width "- " bullet is the rest of
            # that line, not a new bullet (a list of the same kind is a real list).
            if (current and kind != marker and WRAP_MARKER_RE.match(line)
                    and _is_wrap(lines, i, lines[i - 1], width, headers)):
                current.append(line)
                continue
            flush()
            current, marker = [BULLET_RE.sub("", line)], kind
            continue
        if current and (line[0].islower() or current[-1].endswith((",", "and", "&"))
                        or _is_wrap(lines, i, lines[i - 1], width, headers)):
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


# ---------- Reports, READMEs, generic text ----------

MAX_WORDS = 120            # a longer paragraph is split on sentence ends
PARAGRAPH_MIN_WORDS = 40   # PDFs have no blank lines: a sentence end after 40+ words ends the chunk

MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")                    # ![badge](url) -> ""
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")                     # [text](url) -> text
MD_EMPHASIS_RE = re.compile(r"(\*\*|__|\*|`)(?=\S)(.+?)(?<=\S)\1")    # **x**, __x__, *x*, `x` -> x
HTML_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")                        # <img ...>, <br>
SEASON_DATE_RE = re.compile(r"\b(spring|summer|fall|autumn|winter)\s+(19|20)\d{2}\b", re.I)
SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\"])")
NUMBER_RE = re.compile(r"[-+(]?[\d.,]+%?\)?")


def clean_markdown(line: str) -> str:
    """Keep the words, drop the markdown: badges, link URLs, **, `, HTML tags."""
    line = MD_IMAGE_RE.sub("", line)
    line = MD_LINK_RE.sub(r"\1", line)
    line = HTML_TAG_RE.sub("", line)
    prev = None
    while prev != line:                      # nested, e.g. **`x`**
        prev, line = line, MD_EMPHASIS_RE.sub(r"\2", line)
    line = re.sub(r"^>\s?", "", line)        # > quote
    return re.sub(r"\s+", " ", line).strip()


def _table_rows(lines: list[str], doc_type: str) -> set[int]:
    """Indexes of table lines in PDF text, to drop.

    A PDF table comes out as short lines of labels and numbers
    ("Rule-based 0.91 0.74 0.83"). A table block = consecutive lines that are
    not sentences and have few lowercase words, with 2+ mostly-number lines.
    The caption ("Table 1. ...") ends with a period, so it is kept.
    """
    def tableish(line):
        if not line or line.endswith((".", "!", "?", ":")) or accept_heading(detect_heading(line), doc_type):
            return False
        words = [t for t in line.split() if any(ch.isalpha() for ch in t)]
        return sum(w[0].islower() for w in words) <= 0.3 * len(words)

    def numeric(line):
        toks = line.split()
        return sum(bool(NUMBER_RE.fullmatch(t)) for t in toks) >= max(2, len(toks) / 2)

    out, block = set(), []
    for i, line in enumerate(lines + [""]):
        if tableish(line):
            block.append(i)
            continue
        if sum(numeric(lines[j]) for j in block) >= 2:
            out.update(block)
        block = []
    return out


GENERIC_REPORT_WORDS = re.compile(r"\b(final|project|report|paper|thesis|assignment|homework|term)\b", re.I)


def _find_date(text: str) -> str:
    """"Fall 2025" if there is one, else the first year or date range."""
    m = SEASON_DATE_RE.search(text) or DATE_RE.search(text)
    return m.group(0) if m else ""


def _course(line: str) -> str:
    """'Applied Computer Vision — Final Project Report, Fall 2025' -> 'Applied Computer Vision'."""
    line = SEASON_DATE_RE.sub("", DATE_RE.sub("", line)) if _find_date(line) else line
    parts = [p.strip() for p in re.split(r"\s+[—–|-]\s+|,", line)]
    return next((p for p in parts if p and not GENERIC_REPORT_WORDS.search(p)), "")


def _front_matter(lines: list[str], doc_type: str) -> tuple[int, str, str]:
    """A report's lines before its first heading: title, authors, course, date.

    Returns (index of the first heading, role, date).
    - Title: the first line, plus the next lines while they look like its
      continuation (short, no comma, digit or @).
    - Course: the first later line with a date ("Applied Computer Vision —
      Final Project Report, Fall 2025"), without the date and generic words.
    - Role = "Title (Course)". Date = "Fall 2025" or any year found there.
    Authors are not kept.
    """
    first = next((i for i, l in enumerate(lines) if accept_heading(detect_heading(l), doc_type)), None)
    front = [l for l in lines[:first or 0] if l]
    if not front:
        return 0, "", ""
    title = [front[0]]
    for line in front[1:3]:
        if (title[-1].endswith((".", "!", "?")) or len(line.split()) > 8
                or re.search(r"[,@\d]", line)):
            break
        title.append(line)
    rest = front[len(title):]
    course = next((_course(l) for l in rest if _find_date(l)), "")
    role = " ".join(title) + (f" ({course})" if course else "")
    return first, role, _find_date(" ".join(front))


def _readme_date(lines: list[str]) -> str:
    """Date from a README's intro: the text before its first "## section"."""
    intro, in_code = [], False
    for line in lines:
        if FENCE_RE.match(line):
            in_code = not in_code
            continue
        h = detect_heading(line) if not in_code else None
        if h and h.kind == "markdown" and h.level > 1:
            break
        if not in_code:
            intro.append(line)
    return _find_date(" ".join(intro))


def _split_long(body: str) -> list[str]:
    """Split a paragraph over MAX_WORDS into pieces on sentence ends."""
    if len(body.split()) <= MAX_WORDS:
        return [body]
    parts, cur = [], []
    for sentence in SENTENCE_END_RE.split(body):
        if cur and len(" ".join(cur + [sentence]).split()) > MAX_WORDS:
            parts.append(" ".join(cur))
            cur = []
        cur.append(sentence)
    return parts + [" ".join(cur)]


def chunk_sections(text: str, source_doc: str, doc_type: str) -> list[Chunk]:
    """Report, README or generic text: paragraphs under headings.

    - Headings set the section. An unknown sub-heading ("2.1 Pose estimation")
      keeps its parent's section ("methods") and is added to the role
      ("FormCheck: ... › Pose estimation").
    - Skipped sections (install, license, references...), code blocks and
      PDF table rows are dropped. Markdown symbols and badges are removed.
    - Role = the document title: a README's first "# Title", or a report's
      first line(s) plus its course: "FormCheck: ... (Applied Computer Vision)".
      A report's front matter (title, authors, course) is not a chunk.
    - Date on every chunk: from a report's front matter or a README's intro
      ("Fall 2025", "Spring 2026", or a year).
    - A README's text before its first section is the summary.
    - Lines are joined until a blank line, a bullet, or a sentence end once
      the chunk has PARAGRAPH_MIN_WORDS words. Chunks over MAX_WORDS are split.
    """
    lines = [raw.strip() for raw in text.splitlines()]
    start, title, date = _front_matter(lines, doc_type) if doc_type == "report" else (0, "", "")
    if doc_type == "readme":
        date = _readme_date(lines)
    tables = _table_rows(lines, doc_type)
    chunks: list[Chunk] = []
    section, sub = "", ""
    parent_level = None            # level of the last real section heading
    current: list[str] = []
    in_code = False

    def flush():
        nonlocal current
        body = " ".join(current).strip()
        role = " › ".join(p for p in (title, sub) if p)
        if len(body) > 15 and section != "skip":
            for part in _split_long(body):
                chunks.append(Chunk(id=_chunk_id(source_doc, part), text=part, source_doc=source_doc,
                                    section=section, role=role, date=date))
        current = []

    for i, line in enumerate(lines[start:], start):
        if FENCE_RE.match(line):
            flush()
            in_code = not in_code
            continue
        if in_code or i in tables:
            continue
        if not line:
            flush()
            continue
        h = detect_heading(line)
        sec = accept_heading(h, doc_type)
        if sec:
            flush()
            if doc_type == "readme" and h.level == 1 and not title and not chunks:
                title, section = h.title, "summary"      # README title
            elif sec == "other" and parent_level is not None and h.level > parent_level:
                sub = h.title                            # sub-heading: keep parent section
            else:
                section, parent_level, sub = sec, h.level, ""
            continue
        bullet = BULLET_RE.match(line)
        line = clean_markdown(BULLET_RE.sub("", line) if bullet else line)
        if not line:
            continue                                     # a badge-only line
        if bullet:
            flush()
            current = [line]
            continue
        current.append(line)
        if line.endswith((".", "!", "?")) and len(" ".join(current).split()) >= PARAGRAPH_MIN_WORDS:
            flush()
    flush()
    return dedupe(chunks)


def chunk_report(text: str, source_doc: str) -> list[Chunk]:
    return chunk_sections(text, source_doc, "report")


def chunk_readme(text: str, source_doc: str) -> list[Chunk]:
    return chunk_sections(text, source_doc, "readme")


def chunk_generic(text: str, source_doc: str) -> list[Chunk]:
    return chunk_sections(text, source_doc, "generic")
