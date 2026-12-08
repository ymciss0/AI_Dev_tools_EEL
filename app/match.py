"""Person A: find evidence for each requirement and spot the gaps."""
import re

from app import rerank
from app import config
from app.extract import find_terms, mentions, or_groups
from app.schemas import Chunk, Match, Requirements


def _mentions(term: str, text: str) -> bool:
    return mentions(term, text)   # alias-aware: "A/B tests" counts as "a/b testing"


def match_requirements(reqs: Requirements, store, k: int | None = None,
                       threshold: float | None = None) -> list[Match]:
    """For each requirement: top-k evidence chunks and covered or not.

    - A tool ("sql", "kubernetes") is covered only if a chunk names it
      (exact word). Similarity is not enough: a PyTorch chunk is not TensorFlow.
    - A sentence is covered if a tool named in it is found, or if the best
      cosine score is >= threshold (MATCH_THRESHOLD).
    - Evidence order comes from the reranker (sentences only; tools are decided
      by exact match, so they skip it). Scores stay cosine.
    Scores between WEAK_THRESHOLD and MATCH_THRESHOLD are "weak": see strength().
    """
    k = k or config.TOP_K
    threshold = config.MATCH_THRESHOLD if threshold is None else threshold
    all_chunks = store.all_chunks()
    results = []
    for text, kind in reqs.items():
        hits = rerank.search(store, text, k) if kind != "tool" else store.query(text, k)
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
                             score=best, covered=bool(literal) or (kind != "tool" and best >= threshold)))
    # A tool is not a gap if the posting lists it as an alternative to one you have
    # ("AWS, GCP, or Azure": having AWS means GCP and Azure are not gaps).
    # It is not covered either: the person does not have GCP, so never claim it.
    covered_tools = [m.requirement.lower() for m in results if m.kind == "tool" and m.covered]
    for group in or_groups(reqs):
        have = [t for t in covered_tools if t in group]
        if have:
            for m in results:
                if m.kind == "tool" and not m.covered and m.requirement.lower() in group:
                    m.alternative_to = have[0]
    return results


def strength(m: Match) -> str:
    """'covered', 'alternative', 'weak' (some related evidence, check it) or 'gap'.

    Alternative = a tool the posting lists as an option next to one the
    person has (m.alternative_to): not needed, not claimed.
    Weak = a sentence whose best score is between WEAK_THRESHOLD and
    MATCH_THRESHOLD. With bge: non-tech CVs stayed below 0.62;
    0.68+ is where real matches start.
    """
    if m.covered:
        return "covered"
    if m.alternative_to:
        return "alternative"
    if m.kind != "tool" and m.score >= config.WEAK_THRESHOLD:
        return "weak"
    return "gap"


def coverage(matches: list[Match]) -> dict:
    """Share of covered requirements, overall and for must-haves only.

    "gaps" lists every requirement not covered (weak ones included,
    alternatives left out); "weak" lists the ones with weak evidence, so the
    UI can mark them; "alternatives" maps each alternative tool to the tool
    the person has. "overall" counts alternatives as met.
    """
    must = [m for m in matches if m.kind == "must_have"]
    return {
        "overall": sum(m.covered or bool(m.alternative_to) for m in matches) / len(matches) if matches else 0.0,
        "must_have": sum(m.covered for m in must) / len(must) if must else 0.0,
        "gaps": [m.requirement for m in matches if not m.covered and not m.alternative_to],
        "weak": [m.requirement for m in matches if strength(m) == "weak"],
        "alternatives": {m.requirement: m.alternative_to for m in matches if m.alternative_to},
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
