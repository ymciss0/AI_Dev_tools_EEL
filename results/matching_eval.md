# Matching evaluation

Embeddings `BAAI/bge-small-en-v1.5`, reranker `Xenova/ms-marco-MiniLM-L-6-v2`, covered >= 0.68, weak >= 0.62, top 3.

| Profile | Posting | Decisions right | False covered | Missed | Weak on a match | Weak on a gap | Evidence hit@3 | Time |
|---|---|---|---|---|---|---|---|---|
| data_scientist | pm | 14/15 | 0 | 0 | 0 | 1 | 6/6 | 1.4s |
| data_scientist | mle | 23/24 | 0 | 0 | 0 | 1 | 7/7 | 1.5s |
| backend_engineer | pm | 12/15 | 0 | 1 | 1 | 1 | 2/2 | 0.7s |
| backend_engineer | mle | 24/24 | 0 | 0 | 0 | 0 | 4/5 | 0.9s |
| store_manager | pm | 17/17 | 0 | 0 | 0 | 0 | — | 0.8s |
| store_manager | mle | 24/24 | 0 | 0 | 0 | 0 | — | 0.7s |
| **all** | | **114/119 (96%)** | **0** | **1** | **1** | **3** | **19/20** | |

Right = covered→covered, partial→covered or weak, gap→gap or alternative. Weak = shown to the user as 'related experience, check it'. False covered = the app claims experience the person doesn't have (the worst error). Alternative = a tool the posting lists as an option next to one the person has ("AWS, GCP, or Azure"): not a gap, not claimed.

## Missed

- backend_engineer / job_posting_pm.txt: agile [gap, score 0.63]

## Weak on a real match

- backend_engineer / job_posting_pm.txt: Experience working in Agile teams [weak, score 0.65]

## Weak on a gap

- data_scientist / job_posting_pm.txt: Experience writing product requirements and user stories [weak, score 0.67]
- data_scientist / job_posting_mle.txt: MLflow or similar experiment tracking [weak, score 0.62]
- backend_engineer / job_posting_pm.txt: 2+ years working with data, analytics, or machine learning teams [weak, score 0.65]

## Alternatives (not a gap, not claimed)

- data_scientist / job_posting_mle.txt: gcp [alternative, score 0.55] -> has aws
- data_scientist / job_posting_mle.txt: azure [alternative, score 0.59] -> has aws
- data_scientist / job_posting_mle.txt: tensorflow [alternative, score 0.69] -> has pytorch
- data_scientist / job_posting_mle.txt: llm [alternative, score 0.53] -> has nlp
- backend_engineer / job_posting_mle.txt: gcp [alternative, score 0.55] -> has aws
- backend_engineer / job_posting_mle.txt: azure [alternative, score 0.60] -> has aws

## Labeled evidence not in the top 3

- backend_engineer / job_posting_mle.txt: Experience building data pipelines with Airflow or similar -> shown: ['Backend engineer with 5 years of experie', 'Set up CI/CD pipelines with GitHub Actio', 'Containerized services with Docker and d']

## Not in the answer key

- data_scientist / job_posting_pm.txt: a/b testing
- data_scientist / job_posting_pm.txt: user research
- backend_engineer / job_posting_pm.txt: a/b testing
- backend_engineer / job_posting_pm.txt: user research

