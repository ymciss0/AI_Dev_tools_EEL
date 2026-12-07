"""Person B: turn a raw job posting into Requirements."""
import re

from app import llm
from app.schemas import Requirements

SYSTEM = """You read job postings and extract what the employer asks for.
Return a JSON object with these keys:
- title: job title
- company: company name, or "" if not stated
- seniority: e.g. "intern", "junior", "mid", "senior", or ""
- must_have: required skills or experiences, as short phrases (3 to 10 words each), max 10
- nice_to_have: preferred or bonus items, as short phrases, max 6
- tools: named tools, languages, frameworks or platforms (one or two words each), max 15
Only include what the posting actually says. Do not add anything."""

# Small vocabulary for the offline fallback. Add terms as you test.
TOOL_VOCAB = [
    "python", "r", "sql", "java", "javascript", "typescript", "c++", "go", "scala", "spark",
    "pyspark", "hadoop", "airflow", "dbt", "snowflake", "bigquery", "redshift", "databricks",
    "aws", "gcp", "azure", "docker", "kubernetes", "terraform", "git", "github", "jira",
    "tableau", "power bi", "looker", "excel", "pandas", "numpy", "scikit-learn", "pytorch",
    "tensorflow", "keras", "xgboost", "llm", "rag", "langchain", "hugging face", "nlp",
    "react", "node.js", "html", "css", "figma", "mixpanel", "amplitude", "a/b testing",
    "machine learning", "deep learning", "statistics", "agile", "scrum", "rest", "graphql",
    "mlflow", "user research", "fastapi", "flask", "streamlit", "mongodb", "postgresql", "kafka",
]
_REQ_HEAD = re.compile(r"(requirement|qualification|what you.?ll need|must have|you have|about you|skills)", re.I)
_NICE_HEAD = re.compile(r"(preferred|nice to have|bonus|plus|desired)", re.I)
_BULLET = re.compile(r"^\s*([-•*▪●◦–]|\d+[.)])\s+")


# Other ways postings and CVs write the same term. Key = vocabulary term,
# value = regex alternatives (lowercase). Add more as you find misses.
ALIASES = {
    "a/b testing": [r"a/?b[ -]?test(?:s|ing|ed)?", r"split[ -]test(?:s|ing)?"],
    "scikit-learn": [r"scikit-learn", r"sklearn"],
    "node.js": [r"node\.?js"],
    "power bi": [r"power ?bi"],
    "hugging face": [r"hugging ?face"],
    "postgresql": [r"postgres(?:ql)?"],
    "r": [r"r(?!&)"],   # the language R, not "R&D"
}


def _pattern(term: str) -> str:
    alts = ALIASES.get(term.lower(), [re.escape(term.lower())])
    return r"(?<![a-z0-9])(?:" + "|".join(alts) + r")(?![a-z0-9])"


def mentions(term: str, text: str) -> bool:
    """True if text contains term as a whole word, including known aliases
    ("A/B tests" counts as "a/b testing"). Case-insensitive."""
    return re.search(_pattern(term), text.lower()) is not None


def find_terms(text: str, vocab: list[str] = TOOL_VOCAB) -> list[str]:
    """Vocabulary terms that appear in text as whole words."""
    return [term for term in vocab if mentions(term, text)]


def or_groups(reqs: Requirements) -> list[list[str]]:
    """Tools that are alternatives to each other ("PyTorch or TensorFlow").

    Having any one tool in a group satisfies the requirement, so scoring
    should count each group once. Groups come from requirement lines that
    contain "or" and name two or more tools.
    """
    groups = []
    for item in reqs.must_have + reqs.nice_to_have:
        if re.search(r"\bor\b", item.lower()):
            terms = find_terms(item)
            if len(terms) >= 2:
                groups.append(terms)
    return groups


_HEADING = re.compile(r"^(about|requirements?|qualifications?|responsibilities|preferred|nice to have|"
                      r"what you|who you|the role|benefits|bonus)", re.I)
_LEVELS = [
    ("intern", r"\bintern(ship)?\b"),
    ("junior", r"\b(junior|jr\.?|associate|entry[- ]level|graduate|new grad)\b"),
    ("senior", r"\b(senior|sr\.?|staff|principal|lead|head of)\b"),
]


def _company(lines: list[str]) -> str:
    """Company name: a "Company: X" line, "Title at X" / "Title | X", or a short second line."""
    for line in lines[:8]:
        m = re.match(r"^(company|employer|organization)\s*:\s*(.+)$", line, re.I)
        if m:
            return m.group(2).strip()[:80]
    if lines:
        m = re.search(r"\s(?:at|@|\|)\s+(.+)$", lines[0])
        if m:
            return m.group(1).strip()[:80]
    if len(lines) > 1:
        line = lines[1]
        if (len(line) < 60 and not _BULLET.match(line) and not _HEADING.match(line)
                and not line.endswith((".", ":"))):
            return line
    return ""


def _seniority(title: str, posting: str) -> str:
    """Level from the title words, else from "N+ years" in the posting."""
    for level, pat in _LEVELS:
        if re.search(pat, title, re.I):
            return level
    years = [int(y) for y in re.findall(r"(\d+)\+?\s*(?:-\s*\d+\s*)?years", posting.lower())]
    if years:
        y = min(years)
        return "junior" if y <= 2 else "mid" if y <= 5 else "senior"
    return ""


def _rule_based(posting: str) -> Requirements:
    lines = [l.strip() for l in posting.splitlines() if l.strip()]
    title = lines[0][:80] if lines else ""
    must, nice, mode = [], [], None
    for line in lines[1:]:
        is_bullet = bool(_BULLET.match(line))
        if not is_bullet and len(line) < 60:
            if _NICE_HEAD.search(line):
                mode = "nice"
            elif _REQ_HEAD.search(line):
                mode = "must"
            else:
                mode = None
            continue
        if is_bullet and mode:
            item = _BULLET.sub("", line)[:120]
            (must if mode == "must" else nice).append(item)
    company = _company(lines)
    if company and lines and lines[0].endswith(company):
        title = re.sub(r"\s+(?:at|@|\|)\s+" + re.escape(company) + "$", "", lines[0])[:80]
    return Requirements(title=title, company=company, seniority=_seniority(title, posting),
                        must_have=must[:10], nice_to_have=nice[:6], tools=find_terms(posting)[:15])


def extract_requirements(posting: str) -> Requirements:
    """Job posting -> Requirements.

    Uses the LLM when available. The rule-based parse always runs too and
    fills anything the model left out (company, seniority, tools it missed),
    so a weak model reply never loses information.
    """
    rules = _rule_based(posting)
    if llm.is_mock():
        return rules
    try:
        reqs = Requirements(**llm.chat_json(SYSTEM, posting))
    except Exception:  # API down, bad key, or malformed JSON
        return rules
    reqs.title = reqs.title or rules.title
    reqs.company = reqs.company or rules.company
    reqs.seniority = reqs.seniority or rules.seniority
    if not reqs.must_have:
        reqs.must_have, reqs.nice_to_have = rules.must_have, rules.nice_to_have
    have = {t.lower() for t in reqs.tools}
    reqs.tools = (reqs.tools + [t for t in rules.tools if t not in have])[:20]
    return reqs
