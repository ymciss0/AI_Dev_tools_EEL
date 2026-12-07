"""Person A: find evidence for each requirement and spot the gaps."""
import re

from app import config
from app.extract import find_terms, mentions, or_groups
from app.schemas import Chunk, Match, Requirements


def _mentions(term: str, text: str) -> bool:
    return mentions(term, text)   # alias-aware: "A/B tests" counts as "a/b testing"


def match_requirements(reqs: Requirements, store, k: int | None = None,
                       threshold: float | None = None) -> list[Match]:
    """For each requirement: top-k chunks by similarity.

    Named tools (e.g. "SQL") are also checked by exact word match, because
    embeddings are weak on short names. A requirement is "covered" if the
    best score passes the threshold or a tool is named in a chunk.
    """
    k = k or config.TOP_K
    threshold = config.MATCH_THRESHOLD if threshold is None else threshold
    all_chunks = store.all_chunks()
    results = []
    for text, kind in reqs.items():
        hits = store.query(text, k)
        chunks = [c for c, _ in hits]
        scores = [round(s, 3) for _, s in hits]
        # Named tools inside the requirement ("Strong SQL skills" -> ["sql"]).
        terms = [text] if kind == "tool" else find_terms(text)
        literal = []
        if terms:
            # "PyTorch or TensorFlow" needs any one tool; "Docker and Kubernetes" needs all.
            need = any if (kind != "tool" and re.search(r"\bor\b", text.lower())) else all
            literal = [c for c in all_chunks if need(_mentions(t, c.text) for t in terms)]
        if literal:
            # Put exact mentions first, then the similarity hits.
            ids = {c.id for c in literal}
            chunks = literal[:k] + [c for c in chunks if c.id not in ids]
            scores = [1.0] * len(literal[:k]) + [s for c, s in hits if c.id not in ids]
            chunks, scores = chunks[:k], scores[:k]
        best = max(scores) if scores else 0.0
        results.append(Match(requirement=text, kind=kind, chunks=chunks, scores=scores,
                             score=best, covered=bool(literal) or best >= threshold))
    # A tool is not a gap if the posting lists it as an alternative to one you have
    # ("AWS, GCP, or Azure": having AWS means GCP and Azure are not gaps).
    covered_tools = {m.requirement.lower() for m in results if m.kind == "tool" and m.covered}
    for group in or_groups(reqs):
        if covered_tools & set(group):
            for m in results:
                if m.kind == "tool" and not m.covered and m.requirement.lower() in group:
                    m.covered = True
    return results


def coverage(matches: list[Match]) -> dict:
    """Share of covered requirements, overall and for must-haves only."""
    must = [m for m in matches if m.kind == "must_have"]
    return {
        "overall": sum(m.covered for m in matches) / len(matches) if matches else 0.0,
        "must_have": sum(m.covered for m in must) / len(must) if must else 0.0,
        "gaps": [m.requirement for m in matches if not m.covered],
    }


def evidence_chunks(matches: list[Match], store, max_chunks: int = 30) -> list[Chunk]:
    """Chunks to give the writer: covered evidence first, then education."""
    ranked: dict[str, tuple[float, Chunk]] = {}
    for m in matches:
        for c, s in zip(m.chunks, m.scores):
            if m.covered or s >= 0.8 * (config.MATCH_THRESHOLD):
                if c.id not in ranked or s > ranked[c.id][0]:
                    ranked[c.id] = (s, c)
    picked = [c for _, c in sorted(ranked.values(), key=lambda x: -x[0])][:max_chunks]
    ids = {c.id for c in picked}
    picked += [c for c in store.all_chunks() if c.section == "education" and c.id not in ids]
    return picked
