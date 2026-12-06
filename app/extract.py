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
    "mlflow", "fastapi", "flask", "streamlit", "mongodb", "postgresql", "kafka",
]
_REQ_HEAD = re.compile(r"(requirement|qualification|what you.?ll need|must have|you have|about you|skills)", re.I)
_NICE_HEAD = re.compile(r"(preferred|nice to have|bonus|plus|desired)", re.I)
_BULLET = re.compile(r"^\s*([-•*▪●◦–]|\d+[.)])\s+")


def find_terms(text: str, vocab: list[str] = TOOL_VOCAB) -> list[str]:
    """Vocabulary terms that appear in text as whole words."""
    low = text.lower()
    found = []
    for term in vocab:
        if re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", low):
            found.append(term)
    return found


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
    return Requirements(title=title, must_have=must[:10], nice_to_have=nice[:6],
                        tools=find_terms(posting)[:15])


def extract_requirements(posting: str) -> Requirements:
    if llm.is_mock():
        return _rule_based(posting)
    data = llm.chat_json(SYSTEM, posting)
    try:
        return Requirements(**data)
    except Exception:
        return _rule_based(posting)  # never break the demo on a bad model reply
