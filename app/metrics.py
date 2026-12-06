"""Person B: simple evaluation. Compare the original CV with the tailored one."""
from app.extract import find_terms
from app.match import _mentions
from app.schemas import Requirements, ResumeJSON


def keywords(reqs: Requirements) -> list[str]:
    """Terms an ATS would look for: tools plus known terms inside the requirements."""
    inside = find_terms(" ".join(reqs.must_have + reqs.nice_to_have))
    return list(dict.fromkeys(t.lower() for t in reqs.tools + inside))


def keyword_coverage(reqs: Requirements, text: str) -> dict:
    terms = keywords(reqs)
    found = [t for t in terms if _mentions(t, text)]
    return {"score": len(found) / len(terms) if terms else 0.0,
            "found": found, "missing": [t for t in terms if t not in found]}


def resume_text(r: ResumeJSON) -> str:
    parts = [r.summary, " ".join(r.skills), " ".join(r.education)]
    for e in r.experience:
        parts += [e.role, e.org] + [b.text for b in e.bullets]
    return "\n".join(parts)
