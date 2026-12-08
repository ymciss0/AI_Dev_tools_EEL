"""Compare ways of embedding and ranking chunks, using hand-labeled requirements.

Indexes the sample CV, README and report, then for each job requirement checks
where the first relevant chunk ranks. Prints hit@3, hit@5, recall@5 and MRR per
variant, plus the best score of covered requirements vs real gaps. The last row
adds the reranker (FAISS top RERANK_CANDIDATES -> cross-encoder), as the app does.

Uses the local models (bge-small, ms-marco reranker); downloaded on first run.
Run from the repo root:  python scripts/compare_embeddings.py

The labels are a small first set. Step 7 (evaluation) grows them.
"""
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EMBED_PROVIDER"] = "local"   # before app.config is imported
os.environ["RERANKER"] = "local"

from app import config, embeddings, rerank  # noqa: E402
from app.ingest import ingest  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "sample_data"
DOCS = ["sample_cv.pdf", "README_ecommerce_growth_analytics.md", "report_formcheck_cv.pdf"]

# requirement -> text found in each relevant chunk. [] = a real gap (nothing should match).
LABELS = {
    # job_posting_pm.txt
    "2+ years working with data, analytics, or machine learning teams":
        ["GLM pricing", "A/B tests with the product", "Built dashboards in Tableau", "Agile team",
         "Automated external data", "Mentored a junior"],
    "Experience running A/B tests and making decisions from the results":
        ["Designed A/B tests", "Free shipping A/B test"],
    "Strong SQL skills": ["GLM pricing", "Wrote SQL queries", "Python, SQL, R", "Marts (pipeline/marts.sql)"],
    "Experience writing product requirements and user stories": [],
    "Ability to present findings to non-technical stakeholders":
        ["presented findings to the marketing", "business stakeholders", "Findings were presented"],
    "Experience working in Agile teams": ["Agile team"],
    "Experience with Mixpanel or Amplitude": [],
    "Experience with Figma": [],
    "User research experience": ["Ran a survey of 300", "short user study"],
    # job_posting_mle.txt
    "3+ years building and deploying machine learning models in production":
        ["GLM pricing", "Deployed the model as a Streamlit", "Fine-tuned a BERT"],
    "Strong Python and SQL": ["GLM pricing", "Python, SQL, R"],
    "Experience with PyTorch or TensorFlow": ["Fine-tuned a BERT", "HRNet keypoint", "Python, SQL, R"],
    "Experience with Docker and Kubernetes": ["Streamlit app in Docker", "Python, SQL, R"],
    "Experience with a cloud platform (AWS, GCP, or Azure)": ["Streamlit app in Docker", "Python, SQL, R"],
    "Experience building data pipelines with Airflow or similar":
        ["Automated external data", "orchestrated with Airflow", "Ingest and clean"],
    "NLP or LLM experience": ["NLP project", "Fine-tuned a BERT"],
    "MLflow or similar experiment tracking": [],
    "Terraform": [],
}


def main():
    chunks = [c for f in DOCS for c in ingest((DATA / f).read_bytes(), f)]
    relevant = {}
    for q, subs in LABELS.items():
        for s in subs:
            assert any(s in c.text for c in chunks), f"label not found in any chunk: {s!r}"
        relevant[q] = {i for i, c in enumerate(chunks) if any(s in c.text for s in subs)}

    def role_first(c):
        return " | ".join(p for p in (c.role, c.section, c.text) if p)

    doc_variants = {
        "plain text": [c.text for c in chunks],
        "role | section | text": [role_first(c) for c in chunks],
        "text (role)  [used]": [embeddings.embedding_text(c) for c in chunks],
    }
    queries = list(LABELS)
    q_plain = embeddings.embed_documents(queries)                          # no prefix
    q_prefix = np.array([embeddings.embed_query(q) for q in queries])     # bge prefix

    n_cov = sum(1 for r in relevant.values() if r)
    print(f"{len(chunks)} chunks from {len(DOCS)} documents; {len(queries)} requirements "
          f"({n_cov} with evidence, {len(queries) - n_cov} real gaps)\n")
    print(f"{'documents':24} {'query':10} {'hit@3':>6} {'hit@5':>6} {'recall@5':>9} {'MRR':>5}"
          f"   {'covered best':>12}   {'gaps best':>9}")

    def report(name, qname, orders, bests):
        """orders[qi] = chunk indexes best first; bests[qi] = best score."""
        hit3 = hit5 = rec5 = mrr = 0.0
        cov_best, gap_best = [], []
        for qi, req in enumerate(queries):
            order, rel = orders[qi], relevant[req]
            if not rel:
                gap_best.append(bests[qi])
                continue
            cov_best.append(bests[qi])
            rank = 1 + next((r for r, i in enumerate(order) if i in rel), 98)
            hit3 += rank <= 3
            hit5 += rank <= 5
            rec5 += len(set(order[:5]) & rel) / min(len(rel), 5)
            mrr += 1 / rank
        print(f"{name:24} {qname:10} {hit3 / n_cov:6.0%} {hit5 / n_cov:6.0%} {rec5 / n_cov:9.0%} "
              f"{mrr / n_cov:5.2f}   {min(cov_best):5.2f}–{max(cov_best):<5.2f}  "
              f"{min(gap_best):5.2f}–{max(gap_best):.2f}")

    for name, docs in doc_variants.items():
        d = embeddings.embed_documents(docs)
        for qname, q in (("no prefix", q_plain), ("prefix", q_prefix)):
            scores = q @ d.T
            orders = [list(np.argsort(-row)) for row in scores]
            report(name, qname, orders, [float(row.max()) for row in scores])

    # As the app does: FAISS top candidates -> reranker. Scores here are raw reranker scores.
    d = embeddings.embed_documents(doc_variants["text (role)  [used]"])
    orders, bests = [], []
    for qi in range(len(queries)):
        cand = list(np.argsort(-(q_prefix[qi] @ d.T))[:config.RERANK_CANDIDATES])
        r = rerank.rerank_scores(queries[qi], [chunks[i] for i in cand])
        orders.append([cand[j] for j in np.argsort(-r)])
        bests.append(float(r.max()))
    report(f"+ reranker (top {config.RERANK_CANDIDATES})", "prefix", orders, bests)
    print("\n(covered best / gaps best: cosine for the embedding rows, raw reranker score for the last row)")


if __name__ == "__main__":
    main()
