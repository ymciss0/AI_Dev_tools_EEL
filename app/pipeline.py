"""The whole flow in one place. The UI and the tests both call this."""
from app.extract import extract_requirements
from app.generate import generate_cover_letter, generate_resume
from app.ingest import ingest
from app.match import coverage, evidence_chunks, match_requirements
from app.metrics import keyword_coverage, resume_text


def add_documents(store, files: list[tuple[bytes, str]]) -> int:
    """files = [(bytes, filename), ...]. Returns number of new chunks."""
    return sum(store.add(ingest(data, name)) for data, name in files)


def analyze(store, posting: str):
    reqs = extract_requirements(posting)
    matches = match_requirements(reqs, store)
    return reqs, matches, coverage(matches)


def build_resume(store, reqs, matches, name="", contact=""):
    evidence = evidence_chunks(matches, store)
    all_chunks = store.all_chunks()
    resume, warnings = generate_resume(reqs, matches, evidence, all_chunks, name, contact)
    before = keyword_coverage(reqs, " ".join(c.text for c in all_chunks))
    after = keyword_coverage(reqs, resume_text(resume))
    return resume, warnings, {"before": before, "after": after}


def build_cover_letter(store, reqs, matches, name="", contact=""):
    return generate_cover_letter(reqs, matches, evidence_chunks(matches, store), name, contact,
                                 all_chunks=store.all_chunks())
