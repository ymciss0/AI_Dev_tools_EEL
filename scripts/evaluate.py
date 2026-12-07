"""Person B: run the evaluation on the sample data and write the results.

Usage (from the project folder):
    python scripts/evaluate.py                  # mock mode if no API key is set
    LLM_PROVIDER=mock python scripts/evaluate.py

Writes to results/:
    summary.md            results table for the slides
    summary.csv           same numbers, one row per posting
    retrieval_check.csv   top evidence per requirement; fill in the "relevant" column by hand
    blind/                original vs tailored resume as A/B text files + answer key, for blind ratings
"""
import argparse
import csv
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, llm, metrics, pipeline  # noqa: E402
from app.generate import validate_resume  # noqa: E402
from app.schemas import Bullet, Experience, ResumeJSON  # noqa: E402
from app.store import MemoryStore  # noqa: E402

DATA = ROOT / "sample_data"


def resume_as_text(r: ResumeJSON) -> str:
    lines = [r.name, r.contact, "", "SUMMARY", r.summary, "", "EXPERIENCE"]
    for e in r.experience:
        lines.append(", ".join(x for x in (e.role, e.org, e.dates) if x))
        lines += [f"- {b.text}" for b in e.bullets]
        lines.append("")
    lines += ["SKILLS", ", ".join(r.skills), "", "EDUCATION"] + r.education
    return "\n".join(lines).strip() + "\n"


def guard_stress_test(store) -> dict:
    """Plant five made-up claims in a resume and count how many the guard catches.

    Mock mode never makes things up, so this is how we show the guard works
    without waiting for a real model to slip.
    """
    chunks = store.all_chunks()
    ab = next(c for c in chunks if "A/B tests" in c.text)
    docker = next(c for c in chunks if "Docker" in c.text)
    planted = ResumeJSON(
        summary="Data scientist who deploys models. Kubernetes expert with 8 years of cloud work.",
        experience=[Experience(role="Data Scientist", org="Northwind Insurance", dates="2021 - 2024", bullets=[
            Bullet(text="Ran A/B tests on a new quote flow that lifted conversion 12%", source_id=ab.id),
            Bullet(text="Deployed the model with Docker and Kubernetes on AWS", source_id=docker.id),
            Bullet(text="Led a team of 6 engineers", source_id="made-up-id"),
        ])],
        skills=["Python", "SQL", "Figma"],
    )
    _, warnings = validate_resume(planted, chunks, chunks, pipeline.extract_requirements(""))
    caught = {
        "invented number (12%)": any("'12'" in w for w in warnings),
        "invented tool (Kubernetes)": any(w.startswith("Reverted bullet") and "kubernetes" in w for w in warnings),
        "unknown source": any(w.startswith("Removed bullet") for w in warnings),
        "invented skill (Figma)": any("Figma" in w for w in warnings),
        "invented summary claim": any("summary" in w for w in warnings),
    }
    return {"caught": sum(caught.values()), "planted": len(caught), "detail": caught}


def evaluate_posting(store, name: str, labels: dict, top_n: int) -> tuple[dict, list[list], ResumeJSON]:
    posting = (DATA / name).read_text()
    reqs, matches, cov = pipeline.analyze(store, posting)
    resume, warnings, kw = pipeline.build_resume(store, reqs, matches, "Jordan Rivera",
                                                 "jordan.rivera@example.com")
    chunks = store.all_chunks()
    out_text = metrics.resume_text(resume)

    top_before = metrics.top_coverage(matches, metrics.original_bullets(chunks), top_n)
    top_after = metrics.top_coverage(matches, metrics.resume_bullets(resume), top_n)
    agreement = metrics.label_agreement(matches, labels["labels"])
    grounding = metrics.grounding_stats(warnings, resume)
    forbidden = metrics.forbidden_terms(out_text, labels.get("must_not_appear_in_output", []))

    row = {
        "posting": name,
        "title": reqs.title,
        "must_have_covered": round(cov["must_have"], 3),
        "keyword_before": round(kw["before"]["score"], 3),
        "keyword_after": round(kw["after"]["score"], 3),
        f"top{top_n}_before": round(top_before["score"], 3),
        f"top{top_n}_after": round(top_after["score"], 3),
        "label_agreement": round(agreement["score"], 3),
        "bullets_kept": grounding["bullets_kept"],
        "bullets_reverted": grounding["bullets_reverted"],
        "bullets_removed": grounding["bullets_removed"],
        "unsupported_terms_in_output": len(forbidden),
        "gaps": "; ".join(cov["gaps"]),
        "keywords_missing_after": "; ".join(kw["after"]["missing"]),
        "label_disagreements": "; ".join(agreement["disagree"]),
        "label_partial": "; ".join(agreement["partial"]),
        "forbidden_found": "; ".join(forbidden),
    }
    retrieval = []
    for m in matches:
        for rank, (c, s) in enumerate(zip(m.chunks, m.scores), 1):
            retrieval.append([name, m.requirement, m.kind, "covered" if m.covered else "gap",
                              rank, s, c.text, ""])
    return row, retrieval, resume


def pct(x: float) -> str:
    return f"{x:.0%}"


def write_summary(rows: list[dict], stress: dict, top_n: int, out: Path) -> None:
    mode = "mock (rule-based, no AI)" if llm.is_mock() else f"{config.LLM_PROVIDER} / {config.LLM_MODEL}"
    lines = [
        "# Evaluation results", "",
        f"Mode: **{mode}**. CV: `sample_cv.txt`. Answer key: `sample_data/eval_labels.json`.", "",
        f"| Posting | Must-haves covered | Keyword coverage (CV → tailored) | "
        f"Must-haves in top {top_n} bullets (CV → tailored) | Agreement with hand labels | "
        f"Bullets reverted / removed | Unsupported terms in output |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['title']} | {pct(r['must_have_covered'])} | "
            f"{pct(r['keyword_before'])} → {pct(r['keyword_after'])} | "
            f"{pct(r[f'top{top_n}_before'])} → {pct(r[f'top{top_n}_after'])} | "
            f"{pct(r['label_agreement'])} | {r['bullets_reverted']} / {r['bullets_removed']} | "
            f"{r['unsupported_terms_in_output']} |")
    lines += [
        "", f"**Guard stress test:** caught {stress['caught']} of {stress['planted']} planted made-up claims.", "",
    ]
    lines += [f"- {'✅' if ok else '❌'} {k}" for k, ok in stress["detail"].items()]
    lines += ["", "## Details", ""]
    for r in rows:
        lines += [f"### {r['title']}",
                  f"- Gaps shown to the user: {r['gaps'] or 'none'}",
                  f"- Keywords still missing in tailored resume: {r['keywords_missing_after'] or 'none'}",
                  f"- Disagreements with hand labels: {r['label_disagreements'] or 'none'}",
                  f"- Partly covered (not scored): {r['label_partial'] or 'none'}",
                  f"- Unsupported terms found in output: {r['forbidden_found'] or 'none'}", ""]
    lines += [
        "## How to read this", "",
        "- **Keyword coverage** counts \"or\" alternatives once and must-have keywords double. "
        "The tailored resume can only reuse what is in the CV, so it cannot score higher than the CV; "
        "the goal is to keep coverage while cutting to the most relevant bullets.",
        f"- **Top {top_n} bullets** is what a recruiter sees first. Tailoring should move "
        "must-have evidence to the top.",
        "- **Agreement with hand labels** compares the app's covered/gap call per requirement "
        "with the answer key. \"Partial\" requirements are not scored.",
        "- **Guard stress test** plants made-up claims and checks the guard removes them.",
    ]
    (out / "summary.md").write_text("\n".join(lines) + "\n")


def write_blind(store, resumes: dict, out: Path, seed: int) -> None:
    """Original vs tailored, randomly labeled A/B, with a separate answer key."""
    blind = out / "blind"
    blind.mkdir(exist_ok=True)
    original = (DATA / "sample_cv.txt").read_text()
    rng = random.Random(seed)
    key = {}
    for name, resume in resumes.items():
        stem = Path(name).stem
        pair = [("original", original), ("tailored", resume_as_text(resume))]
        rng.shuffle(pair)
        for letter, (kind, text) in zip("AB", pair):
            (blind / f"{stem}_{letter}.txt").write_text(text)
            key[f"{stem}_{letter}"] = kind
        (blind / f"{stem}_posting.txt").write_text((DATA / name).read_text())
    (blind / "answer_key.json").write_text(json.dumps(key, indent=2))
    (blind / "README.txt").write_text(
        "Blind rating: for each posting, give the rater the posting and files A and B.\n"
        "Ask: 'Which resume would you move to an interview for this job?' and record A or B.\n"
        "Do not open answer_key.json until all ratings are in.\n")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "results"), help="output folder")
    ap.add_argument("--top-n", type=int, default=5, help="bullets a recruiter skims")
    ap.add_argument("--seed", type=int, default=7, help="seed for the blind A/B order")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    labels = json.loads((DATA / "eval_labels.json").read_text())
    postings = [k for k in labels if k.endswith(".txt")]
    store = MemoryStore("eval")
    pipeline.add_documents(store, [((DATA / "sample_cv.txt").read_bytes(), "sample_cv.txt")])

    rows, retrieval, resumes = [], [], {}
    for name in postings:
        row, ret, resume = evaluate_posting(store, name, labels[name], args.top_n)
        rows.append(row)
        retrieval += ret
        resumes[name] = resume
    stress = guard_stress_test(store)

    with open(out / "summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with open(out / "retrieval_check.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["posting", "requirement", "kind", "app_call", "rank", "score", "evidence", "relevant (y/n)"])
        w.writerows(retrieval)
    write_summary(rows, stress, args.top_n, out)
    write_blind(store, resumes, out, args.seed)

    print((out / "summary.md").read_text())
    print(f"Wrote {out}/summary.md, summary.csv, retrieval_check.csv and blind/")


if __name__ == "__main__":
    main()
