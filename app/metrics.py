"""Person B: evaluation. How well does the tailored resume fit the posting,
and can we trust it?

Metrics
-------
keyword_coverage   Share of the posting's keywords found in a text. "Or" groups
                   ("PyTorch or TensorFlow") count once; must-have keywords count double.
top_coverage       Share of must-have requirements supported by the first N bullets,
                   i.e. what a recruiter sees in a quick skim.
grounding_stats    How many lines the made-up-content guard removed or reverted.
label_agreement    Does the app's covered/gap call match the hand-labeled answer key?
forbidden_terms    Terms the CV does not support that must never appear in the output.
"""
from app.extract import find_terms, or_groups
from app.match import _mentions
from app.schemas import Chunk, Match, Requirements, ResumeJSON

MUST_WEIGHT = 2.0


# ---------- keyword coverage ----------

def keywords(reqs: Requirements) -> list[str]:
    """Terms an ATS would look for: tools plus known terms inside the requirements."""
    inside = find_terms(" ".join(reqs.must_have + reqs.nice_to_have))
    return list(dict.fromkeys(t.lower() for t in reqs.tools + inside))


def keyword_units(reqs: Requirements) -> list[dict]:
    """Keywords grouped into scoring units.

    Each unit is one keyword, or one "or" group of alternatives, with a weight:
    2 if it appears in a must-have requirement, else 1.
    """
    terms = keywords(reqs)
    must_text = " ".join(reqs.must_have)
    units, used = [], set()
    for group in or_groups(reqs):
        group = [t for t in group if t in terms]
        if len(group) >= 2:
            units.append({"label": " or ".join(group), "any_of": group})
            used.update(group)
    units += [{"label": t, "any_of": [t]} for t in terms if t not in used]
    for u in units:
        u["weight"] = MUST_WEIGHT if any(_mentions(t, must_text) for t in u["any_of"]) else 1.0
    return units


def keyword_coverage(reqs: Requirements, text: str) -> dict:
    """Weighted share of keyword units found in text.

    Keeps the keys the UI already uses ("score", "found", "missing").
    """
    units = keyword_units(reqs)
    hit = [any(_mentions(t, text) for t in u["any_of"]) for u in units]
    total = sum(u["weight"] for u in units)
    return {
        "score": sum(u["weight"] for u, h in zip(units, hit) if h) / total if total else 0.0,
        "unweighted": sum(hit) / len(units) if units else 0.0,
        "found": [u["label"] for u, h in zip(units, hit) if h],
        "missing": [u["label"] for u, h in zip(units, hit) if not h],
    }


# ---------- what a recruiter sees first ----------

def original_bullets(chunks: list[Chunk]) -> list[str]:
    """Bullets of the original CV in document order (experience and projects)."""
    return [c.text for c in chunks
            if c.section in ("experience", "projects", "leadership", "volunteer") and c.text != c.role]


def resume_bullets(r: ResumeJSON) -> list[str]:
    return [b.text for e in r.experience for b in e.bullets]


def top_coverage(matches: list[Match], bullets: list[str], n: int = 5) -> dict:
    """Share of must-have requirements supported by the first n bullets.

    A must-have counts as shown if one of the first n bullets is one of its
    matched evidence chunks, or names its tools ("any" of them for "or" lines).
    """
    top = bullets[:n]
    must = [m for m in matches if m.kind == "must_have"]
    shown = []
    for m in must:
        if not m.covered:
            continue
        evidence = {c.text for c in m.chunks}
        terms = find_terms(m.requirement)
        need = any if " or " in m.requirement.lower() else all
        by_tool = bool(terms) and any(need(_mentions(t, b) for t in terms) for b in top)
        if by_tool or any(b in evidence for b in top):
            shown.append(m.requirement)
    return {"score": len(shown) / len(must) if must else 0.0, "n": n, "shown": shown,
            "not_shown": [m.requirement for m in must if m.requirement not in shown]}


# ---------- trust ----------

def grounding_stats(warnings: list[str], resume: ResumeJSON) -> dict:
    """Counts from the guard's warnings (see generate.validate_resume)."""
    return {
        "bullets_kept": len(resume_bullets(resume)),
        "bullets_reverted": sum(w.startswith("Reverted bullet") for w in warnings),
        "bullets_removed": sum(w.startswith("Removed bullet") for w in warnings),
        "other_fixes": sum(w.startswith(("Removed skills", "Removed summary", "Reverted dates"))
                           for w in warnings),
    }


def forbidden_terms(text: str, terms: list[str]) -> list[str]:
    """Terms from the answer key's must_not_appear_in_output that do appear in text."""
    return [t for t in terms if _mentions(t.lower(), text)]


def label_agreement(matches: list[Match], labels: list[dict]) -> dict:
    """Compare the app's covered/gap call with hand labels, requirement by requirement.

    "partial" labels are reported but not scored: either call is defensible.
    """
    by_req = {m.requirement.strip().lower(): m for m in matches}
    agree, disagree, partial = [], [], []
    for lab in labels:
        m = by_req.get(lab["requirement"].strip().lower())
        if m is None:
            disagree.append(f"{lab['requirement']} (not extracted)")
        elif lab["status"] == "partial":
            partial.append(f"{lab['requirement']} -> app says {'covered' if m.covered else 'gap'}")
        elif m.covered == (lab["status"] == "covered"):
            agree.append(lab["requirement"])
        else:
            disagree.append(lab["requirement"])
    scored = len(agree) + len(disagree)
    return {"score": len(agree) / scored if scored else 0.0, "agree": agree,
            "disagree": disagree, "partial": partial}


# ---------- helpers ----------

def resume_text(r: ResumeJSON) -> str:
    parts = [r.summary, " ".join(r.skills), " ".join(r.education)]
    for e in r.experience:
        parts += [e.role, e.org] + [b.text for b in e.bullets]
    return "\n".join(parts)
