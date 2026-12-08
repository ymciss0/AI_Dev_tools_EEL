"""Person A: evaluate retrieval and gap detection against a hand-labeled answer key.

For each profile in sample_data/eval_matching.json (a person's documents) and each
job posting, runs the real app steps (extract -> match -> covered/weak/gap) with the
local models, and compares with the labels:

- evidence hit@3: for requirements the person meets, is a labeled evidence chunk
  in the top 3 the app shows?
- decisions: covered / weak / gap vs the label covered / partial / gap.
  "false covered" (the app claims experience the person doesn't have) is the
  worst error; "missed" = a real match shown as a gap.
- negative test: a non-tech CV vs tech postings must have nothing covered.

Prints the tables and writes them to results/matching_eval.md.
Run from the repo root:  python scripts/evaluate_matching.py
"""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# The app's real setup, whatever the shell says. Must be set before app.config loads.
os.environ.update(EMBED_PROVIDER="local", RERANKER="local", LLM_PROVIDER="mock")

from app import config  # noqa: E402
from app.extract import extract_requirements  # noqa: E402
from app.ingest import ingest  # noqa: E402
from app.match import match_requirements, strength  # noqa: E402
from app.store import MemoryStore  # noqa: E402

DATA = ROOT / "sample_data"
POSTINGS = ["job_posting_pm.txt", "job_posting_mle.txt"]
# App answers counted as right. "alternative" = a tool listed as an option next to one the person has:
# not claimed and not a gap, so it is right where the label says gap.
OK = {"covered": {"covered"}, "partial": {"covered", "weak"}, "gap": {"gap", "alternative"}}


def evaluate_profile(name: str, profile: dict) -> tuple[list[dict], list[str]]:
    store = MemoryStore()
    store.add([c for f in profile["files"] for c in ingest((DATA / f).read_bytes(), f)])
    rows, problems = [], []
    for posting in POSTINGS:
        labels = {} if profile.get("negative") else {l["requirement"]: l for l in profile["postings"][posting]}
        for quote in (q for l in labels.values() for q in l["evidence"]):
            if not any(quote in c.text for c in store.all_chunks()):
                problems.append(f"{name}: evidence quote not in any chunk: {quote!r}")
        reqs = extract_requirements((DATA / posting).read_text())
        t = time.time()
        matches = match_requirements(reqs, store)
        seconds = time.time() - t
        r = dict(profile=name, posting=posting, seconds=seconds, n=0, right=0, false_covered=[], missed=[],
                 weak_on_match=[], weak_on_gap=[], alternative=[], no_evidence=[], unlabeled=[], hit=0, hit_n=0)
        for m in matches:
            label = {"status": "gap", "evidence": []} if profile.get("negative") else labels.get(m.requirement)
            if label is None:
                r["unlabeled"].append(m.requirement)
                continue
            app, truth = strength(m), label["status"]
            r["n"] += 1
            r["right"] += app in OK[truth]
            tag = f"{m.requirement} [{app}, score {m.score:.2f}]"
            if app == "covered" and truth == "gap":
                r["false_covered"].append(tag)
            elif app == "gap" and truth != "gap":
                r["missed"].append(tag)
            elif app == "weak" and truth == "gap":
                r["weak_on_gap"].append(tag)
            elif app == "weak" and truth == "covered":
                r["weak_on_match"].append(tag)
            elif app == "alternative":
                r["alternative"].append(f"{tag} -> has {m.alternative_to}")
            if truth != "gap" and label["evidence"] and m.kind != "tool":
                r["hit_n"] += 1
                found = any(q in c.text for c in m.chunks[:3] for q in label["evidence"])
                r["hit"] += found
                if not found:
                    r["no_evidence"].append(f"{m.requirement} -> shown: {[c.text[:40] for c in m.chunks[:3]]}")
        rows.append(r)
    return rows, problems


def main():
    key = json.loads((DATA / "eval_matching.json").read_text())
    rows, problems = [], []
    for name, profile in key["profiles"].items():
        r, p = evaluate_profile(name, profile)
        rows += r
        problems += p

    out = [f"# Matching evaluation\n",
           f"Embeddings `{config.EMBED_MODEL}`, reranker `{config.RERANK_MODEL}`, "
           f"covered >= {config.MATCH_THRESHOLD}, weak >= {config.WEAK_THRESHOLD}, top {config.TOP_K}.\n",
           "| Profile | Posting | Decisions right | False covered | Missed | Weak on a match | Weak on a gap | Evidence hit@3 | Time |",
           "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        hit = f"{r['hit']}/{r['hit_n']}" if r["hit_n"] else "—"
        out.append(f"| {r['profile']} | {r['posting'].replace('job_posting_', '').replace('.txt', '')} | "
                   f"{r['right']}/{r['n']} | {len(r['false_covered'])} | {len(r['missed'])} | "
                   f"{len(r['weak_on_match'])} | {len(r['weak_on_gap'])} | {hit} | {r['seconds']:.1f}s |")
    tot = {k: sum(r[k] if isinstance(r[k], int) else len(r[k]) for r in rows)
           for k in ("right", "n", "false_covered", "missed", "weak_on_match", "weak_on_gap", "hit", "hit_n")}
    out.append(f"| **all** | | **{tot['right']}/{tot['n']} ({tot['right'] / tot['n']:.0%})** | "
               f"**{tot['false_covered']}** | **{tot['missed']}** | **{tot['weak_on_match']}** | "
               f"**{tot['weak_on_gap']}** | "
               f"**{tot['hit']}/{tot['hit_n']}** | |")
    out.append("\nRight = covered→covered, partial→covered or weak, gap→gap or alternative. Weak = shown to the user "
               "as 'related experience, check it'. False covered = the app claims experience the "
               "person doesn't have (the worst error). Alternative = a tool the posting lists as an option "
               "next to one the person has (\"AWS, GCP, or Azure\"): not a gap, not claimed.\n")
    details = [(k, title) for k, title in (("false_covered", "False covered"), ("missed", "Missed"),
                                           ("weak_on_match", "Weak on a real match"),
                                           ("weak_on_gap", "Weak on a gap"),
                                           ("alternative", "Alternatives (not a gap, not claimed)"),
                                           ("no_evidence", "Labeled evidence not in the top 3"),
                                           ("unlabeled", "Not in the answer key"))]
    for k, title in details:
        items = [f"- {r['profile']} / {r['posting']}: {x}" for r in rows for x in r[k]]
        if items:
            out += [f"## {title}\n"] + items + [""]
    if problems:
        out += ["## Answer key problems\n"] + [f"- {p}" for p in problems]
    text = "\n".join(out)
    print(text)
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "matching_eval.md").write_text(text + "\n")


if __name__ == "__main__":
    main()
