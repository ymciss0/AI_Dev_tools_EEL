"""Person B: write the tailored resume and cover letter.

Rule: the model may only reword the evidence chunks. Every bullet must
point to a chunk id. validate_resume() removes anything that does not.
"""
import json
import re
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


def _latest_year(text: str) -> int:
    """Most recent year in a date range ("2021 - 2024" -> 2024, "2021 - Present" -> 9999)."""
    if re.search(r"present|current|now", text, re.I):
        return 9999
    years = [int(y) for y in re.findall(r"(?:19|20)\d\d", text)]
    return max(years) if years else 0


def _rule_based_resume(reqs: Requirements, evidence: list[Chunk]) -> ResumeJSON:
    """Offline resume: the user's own bullets, most relevant first within each role.

    Roles are listed newest first (experience before projects), as recruiters expect.
    """
    groups: "OrderedDict[str, list[Chunk]]" = OrderedDict()
    for c in evidence:
        if c.section in ("experience", "projects", "leadership", "volunteer") and c.text != c.role:
            groups.setdefault(c.role or c.section.title(), []).append(c)
    exp = []
    for role, cs in groups.items():
        title, org = _split_role(role, cs[0].date)
        exp.append((cs[0].section != "experience", -_latest_year(cs[0].date or role),
                    Experience(role=title, org=org, dates=cs[0].date,
                               bullets=[Bullet(text=c.text, source_id=c.id) for c in cs[:5]])))
    exp.sort(key=lambda x: (x[0], x[1]))   # stable: ties keep relevance order
    text = " ".join(c.text for c in evidence)
    education = sorted((c.text for c in evidence if c.section == "education"), key=lambda t: -_latest_year(t))
    return ResumeJSON(
        summary=f"Candidate for {reqs.title or 'this role'} with experience in "
                f"{', '.join(find_terms(text)[:5]) or 'the areas below'}.",
        experience=[e for _, _, e in exp],
        skills=find_terms(text),
        education=education,
    )


# ---------- grounding checks ("no made-up content") ----------

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers(text: str) -> set[str]:
    """Numbers in text, normalized: "40,000+" -> "40000", "91%" -> "91"."""
    return {n.replace(",", "") for n in _NUM.findall(text)}


def _unsupported(text: str, source: str) -> tuple[list[str], list[str]]:
    """Numbers and named tools in text that the source text does not contain."""
    nums = sorted(_numbers(text) - _numbers(source))
    tools = [t for t in find_terms(text) if not _mentions(t, source)]
    return nums, tools


def _describe(nums: list[str], tools: list[str]) -> str:
    parts = []
    if nums:
        parts.append(f"numbers {nums}")
    if tools:
        parts.append(f"tools {tools}")
    return " and ".join(parts)


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def validate_resume(resume: ResumeJSON, evidence: list[Chunk], all_chunks: list[Chunk],
                    reqs: Requirements) -> tuple[ResumeJSON, list[str]]:
    """Make every line traceable to the user's own documents.

    - Bullet with an unknown source_id      -> removed
    - Bullet adding a number or tool that
      its source chunk does not contain    -> reverted to the source text
    - Role dates not in the source chunk    -> replaced with the source date
    - Skill not in any of the user's docs   -> removed
    - Summary sentence with an unsupported
      number or tool                        -> removed
    Warnings start with "Removed" or "Reverted" so metrics.py can count them.
    """
    resume = resume.model_copy(deep=True)   # never change the caller's object
    by_id = {c.id: c for c in all_chunks}
    by_id.update({c.id: c for c in evidence})
    corpus = " ".join(f"{c.text} {c.role} {c.date}" for c in all_chunks)
    warnings: list[str] = []

    for e in resume.experience:
        kept = []
        for b in e.bullets:
            src = by_id.get(b.source_id)
            if not src:
                warnings.append(f"Removed bullet with unknown source: '{b.text[:70]}'")
                continue
            nums, tools = _unsupported(b.text, f"{src.text} {src.date}")
            if nums or tools:
                warnings.append(f"Reverted bullet to your original wording "
                                f"({_describe(nums, tools)} not in source {src.id}): '{b.text[:70]}'")
                b = Bullet(text=src.text, source_id=src.id)
            kept.append(b)
        e.bullets = kept
        if e.bullets and e.dates:
            src = by_id[e.bullets[0].source_id]
            if _numbers(e.dates) - _numbers(f"{src.date} {src.role}"):
                warnings.append(f"Reverted dates for '{e.role}' from '{e.dates}' to '{src.date}'")
                e.dates = src.date
    resume.experience = [e for e in resume.experience if e.bullets]

    dropped = [s for s in resume.skills if not _mentions(s, corpus)]
    if dropped:
        warnings.append(f"Removed skills not found in your documents: {dropped}")
    resume.skills = [s for s in resume.skills if s not in dropped]

    kept_sents = []
    for sent in _sentences(resume.summary):
        nums, tools = _unsupported(sent, corpus)
        if nums or tools:
            warnings.append(f"Removed summary sentence ({_describe(nums, tools)} "
                            f"not in your documents): '{sent[:70]}'")
        else:
            kept_sents.append(sent)
    resume.summary = " ".join(kept_sents)
    return resume, warnings


def validate_cover_letter(letter: CoverLetterJSON, all_chunks: list[Chunk]) -> tuple[CoverLetterJSON, list[str]]:
    """Drop cover-letter sentences with numbers or tools not in the user's documents."""
    letter = letter.model_copy(deep=True)
    corpus = " ".join(f"{c.text} {c.role} {c.date}" for c in all_chunks)
    warnings: list[str] = []
    paragraphs = []
    for para in letter.paragraphs:
        kept = []
        for sent in _sentences(para):
            nums, tools = _unsupported(sent, corpus)
            if nums or tools:
                warnings.append(f"Removed cover letter sentence ({_describe(nums, tools)} "
                                f"not in your documents): '{sent[:70]}'")
            else:
                kept.append(sent)
        if kept:
            paragraphs.append(" ".join(kept))
    letter.paragraphs = paragraphs
    words = sum(len(p.split()) for p in paragraphs)
    if words > 300:
        warnings.append(f"Cover letter is {words} words; the target is under 300.")
    return letter, warnings


def generate_resume(reqs: Requirements, matches: list[Match], evidence: list[Chunk],
                    all_chunks: list[Chunk], name: str = "", contact: str = "") -> tuple[ResumeJSON, list[str]]:
    notes: list[str] = []
    if llm.is_mock():
        resume = _rule_based_resume(reqs, evidence)
    else:
        try:
            data = llm.chat_json(RESUME_SYSTEM, _req_block(reqs, matches) + "\n\nEVIDENCE:\n" + _evidence_block(evidence))
            resume = ResumeJSON(**data)
        except Exception as err:  # API down, bad key, or malformed JSON
            notes.append(f"AI writer failed ({type(err).__name__}); used your original bullets instead.")
            resume = _rule_based_resume(reqs, evidence)
    resume.name, resume.contact = name, contact
    resume, warnings = validate_resume(resume, evidence, all_chunks, reqs)
    return resume, notes + warnings


def _template_letter(reqs: Requirements, matches: list[Match], evidence: list[Chunk]) -> CoverLetterJSON:
    """Offline cover letter built only from the user's own bullets."""
    covered = [m.requirement for m in matches if m.covered][:3]
    top = [c.text.rstrip(".") for c in evidence[:2]]
    return CoverLetterJSON(company=reqs.company, paragraphs=[
        f"I am applying for the {reqs.title or 'open'} position{' at ' + reqs.company if reqs.company else ''}.",
        f"The role asks for {', '.join(covered) or 'skills I have built'}. "
        + " ".join(f"For example, I {t[0].lower() + t[1:]}." for t in top if t),
        "I would welcome the chance to discuss how I can contribute to your team.",
    ])


def generate_cover_letter(reqs: Requirements, matches: list[Match], evidence: list[Chunk],
                          name: str = "", contact: str = "",
                          all_chunks: list[Chunk] | None = None) -> CoverLetterJSON:
    if llm.is_mock():
        letter = _template_letter(reqs, matches, evidence)
    else:
        try:
            data = llm.chat_json(COVER_SYSTEM, _req_block(reqs, matches) + "\n\nEVIDENCE:\n" + _evidence_block(evidence),
                                 temperature=0.4)
            letter = CoverLetterJSON(**{k: v for k, v in data.items() if k in CoverLetterJSON.model_fields})
        except Exception:  # API down, bad key, or malformed JSON
            letter = _template_letter(reqs, matches, evidence)
        letter, _ = validate_cover_letter(letter, all_chunks if all_chunks is not None else evidence)
    letter.name, letter.contact = name, contact
    letter.company = letter.company or reqs.company
    return letter
