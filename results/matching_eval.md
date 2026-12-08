# Matching evaluation

Embeddings `BAAI/bge-small-en-v1.5`, reranker `Xenova/ms-marco-MiniLM-L-6-v2`, covered >= 0.68, weak >= 0.62, top 3.

| Profile | Posting | Decisions right | False covered | Missed | Weak on a match | Weak on a gap | Evidence hit@3 | Time |
|---|---|---|---|---|---|---|---|---|
| data_scientist | pm | 14/15 | 0 | 0 | 0 | 1 | 6/6 | 1.8s |
| data_scientist | mle | 21/24 | 0 | 0 | 2 | 1 | 7/7 | 2.0s |
| backend_engineer | pm | 12/15 | 0 | 1 | 1 | 1 | 2/2 | 0.9s |
| backend_engineer | mle | 24/24 | 0 | 0 | 0 | 0 | 4/5 | 0.9s |
| store_manager | pm | 15/15 | 0 | 0 | 0 | 0 | — | 0.7s |
| store_manager | mle | 24/24 | 0 | 0 | 0 | 0 | — | 0.8s |
| **all** | | **110/117 (94%)** | **0** | **1** | **3** | **3** | **19/20** | |

Right = covered→covered, partial→covered or weak, gap→gap. Weak = shown to the user as 'related experience, check it'. False covered = the app claims experience the person doesn't have (the worst error).

## Missed

- backend_engineer / job_posting_pm.txt: agile [gap, score 0.63]

## Weak on a real match

- data_scientist / job_posting_mle.txt: Experience with a cloud platform (AWS, GCP, or Azure) [weak, score 0.64]
- data_scientist / job_posting_mle.txt: NLP or LLM experience [weak, score 0.64]
- backend_engineer / job_posting_pm.txt: Experience working in Agile teams [weak, score 0.65]

## Weak on a gap

- data_scientist / job_posting_pm.txt: Experience writing product requirements and user stories [weak, score 0.67]
- data_scientist / job_posting_mle.txt: MLflow or similar experiment tracking [weak, score 0.62]
- backend_engineer / job_posting_pm.txt: 2+ years working with data, analytics, or machine learning teams [weak, score 0.65]

## Labeled evidence not in the top 3

- backend_engineer / job_posting_mle.txt: Experience building data pipelines with Airflow or similar -> shown: ['Backend engineer with 5 years of experie', 'Set up CI/CD pipelines with GitHub Actio', 'Containerized services with Docker and d']

