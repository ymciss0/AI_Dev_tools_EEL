"""Person B: write the tailored resume and cover letter.

Rule: the model may only reword the evidence chunks. Every bullet must
point to a chunk id. validate_resume() removes anything that does not.
"""
import json
from collections import OrderedDict

from app import llm
from app.extract import find_terms
from app.match import _mentions
from app.schemas import Bullet, Chunk, CoverLetterJSON, Experience, Match, Requirements, ResumeJSON

RESUME_SYSTEM = """You tailor resumes to a job posting.
You get the job requirements and a list of EVIDENCE items from the candidate's own documents.
Each evidence item has an id.

Rules:
- Use ONLY facts found in the evidence. Never invent employers, dates, numbers, tools or results.
- You may reword, shorten, and reorder bullets to match the job's language.
- Every bullet must have "source_id" set to the id of the evidence item it comes from.
- Put the most relevant roles and bullets first. 3 to 5 bullets per role. Skip irrelevant items.
- Skills: only skills that appear in the evidence.
- Summary: 2 sentences, based only on the evidence.

Return JSON with keys: summary, experience (list of {role, org, dates, bullets: [{text, source_id}]}),
skills (list), education (list of strings)."""

COVER_SYSTEM = """You write short, specific cover letters.
Use ONLY facts from the EVIDENCE items. Never invent experience, numbers or tools.
3 or 4 paragraphs, under 300 words total. Plain, confident tone. No cliches.
Return JSON with keys: recipient, company, paragraphs (list of strings), closing."""


def _evidence_block(chunks: list[Chunk]) -> str:
    return json.dumps([c.model_dump() for c in chunks], indent=1)


def _req_block(reqs: Requirements, matches: list[Match]) -> str:
    gaps = [m.requirement for m in matches if not m.covered]
    return (f"JOB: {reqs.title} at {reqs.company}\n"
            f"MUST HAVE: {reqs.must_have}\nNICE TO HAVE: {reqs.nice_to_have}\nTOOLS: {reqs.tools}\n"
            f"NOT COVERED BY EVIDENCE (do not claim these): {gaps}")


def _split_role(role: str, date: str = "") -> tuple[str, str]:
    if date:
        role = role.replace(date, "")
    role = role.strip(" —-|,")
    for sep in (" — ", " - ", ", ", " | ", " at "):
        if sep in role:
            a, b = role.split(sep, 1)
            return a.strip(), b.strip()
    return role.strip(), ""


def _rule_based_resume(reqs: Requirements, evidence: list[Chunk]) -> ResumeJSON:
    groups: "OrderedDict[str, list[Chunk]]" = OrderedDict()
    for c in evidence:
        if c.section in ("experience", "projects", "leadership", "volunteer") and c.text != c.role:
            groups.setdefault(c.role or c.section.title(), []).append(c)
    exp = []
    for role, cs in groups.items():
        title, org = _split_role(role, cs[0].date)
        exp.append(Experience(role=title, org=org, dates=cs[0].date,
                              bullets=[Bullet(text=c.text, source_id=c.id) for c in cs[:5]]))
    text = " ".join(c.text for c in evidence)
    return ResumeJSON(
        summary=f"Candidate for {reqs.title or 'this role'} with experience in "
                f"{', '.join(find_terms(text)[:5]) or 'the areas below'}.",
        experience=exp,
        skills=find_terms(text),
        education=[c.text for c in evidence if c.section == "education"],
    )


def validate_resume(resume: ResumeJSON, evidence: list[Chunk], all_chunks: list[Chunk],
                    reqs: Requirements) -> tuple[ResumeJSON, list[str]]:
    """Remove ungrounded content. Returns the clean resume and warnings."""
    by_id = {c.id: c for c in evidence}
    corpus = " ".join(c.text for c in all_chunks)
    warnings = []
    for e in resume.experience:
        kept = []
        for b in e.bullets:
            src = by_id.get(b.source_id)
            if not src:
                warnings.append(f"Removed bullet with unknown source: '{b.text[:60]}...'")
                continue
            new_tools = [t for t in reqs.tools if _mentions(t, b.text) and not _mentions(t, src.text)]
            if new_tools:
                warnings.append(f"Bullet mentions {new_tools} but its source does not: '{b.text[:60]}...'")
            kept.append(b)
        e.bullets = kept
    resume.experience = [e for e in resume.experience if e.bullets]
    dropped = [s for s in resume.skills if not _mentions(s, corpus)]
    if dropped:
        warnings.append(f"Removed skills not found in your documents: {dropped}")
    resume.skills = [s for s in resume.skills if s not in dropped]
    return resume, warnings


def generate_resume(reqs: Requirements, matches: list[Match], evidence: list[Chunk],
                    all_chunks: list[Chunk], name: str = "", contact: str = "") -> tuple[ResumeJSON, list[str]]:
    if llm.is_mock():
        resume = _rule_based_resume(reqs, evidence)
    else:
        data = llm.chat_json(RESUME_SYSTEM, _req_block(reqs, matches) + "\n\nEVIDENCE:\n" + _evidence_block(evidence))
        try:
            resume = ResumeJSON(**data)
        except Exception:
            resume = _rule_based_resume(reqs, evidence)
    resume.name, resume.contact = name, contact
    return validate_resume(resume, evidence, all_chunks, reqs)


def generate_cover_letter(reqs: Requirements, matches: list[Match], evidence: list[Chunk],
                          name: str = "", contact: str = "") -> CoverLetterJSON:
    if llm.is_mock():
        covered = [m.requirement for m in matches if m.covered][:3]
        top = [c.text.rstrip(".") for c in evidence[:2]]
        letter = CoverLetterJSON(company=reqs.company, paragraphs=[
            f"I am applying for the {reqs.title or 'open'} position{' at ' + reqs.company if reqs.company else ''}.",
            f"The role asks for {', '.join(covered) or 'skills I have built'}. "
            + " ".join(f"For example, I {t[0].lower() + t[1:]}." for t in top if t),
            "I would welcome the chance to discuss how I can contribute to your team.",
        ])
    else:
        data = llm.chat_json(COVER_SYSTEM, _req_block(reqs, matches) + "\n\nEVIDENCE:\n" + _evidence_block(evidence),
                             temperature=0.4)
        letter = CoverLetterJSON(**{k: v for k, v in data.items() if k in CoverLetterJSON.model_fields})
    letter.name, letter.contact = name, contact
    letter.company = letter.company or reqs.company
    return letter
