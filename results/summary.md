# Evaluation results

Mode: **mock (rule-based, no AI)**. CV: `sample_cv.txt`. Answer key: `sample_data/eval_labels.json`.

| Posting | Must-haves covered | Keyword coverage (CV → tailored) | Must-haves in top 5 bullets (CV → tailored) | Agreement with hand labels | Bullets reverted / removed | Unsupported terms in output |
|---|---|---|---|---|---|---|
| Machine Learning Engineer | 100% | 79% → 79% | 67% → 67% | 100% | 0 / 0 | 0 |
| Associate Product Manager, Data Products | 83% | 82% → 82% | 67% → 67% | 100% | 0 / 0 | 0 |

**Guard stress test:** caught 5 of 5 planted made-up claims.

- ✅ invented number (12%)
- ✅ invented tool (Kubernetes)
- ✅ unknown source
- ✅ invented skill (Figma)
- ✅ invented summary claim

## Details

### Machine Learning Engineer
- Gaps shown to the user: kubernetes; terraform; MLflow or similar experiment tracking; Terraform
- Keywords still missing in tailored resume: kubernetes; terraform; mlflow
- Disagreements with hand labels: none
- Partly covered (not scored): Experience with Docker and Kubernetes -> app says covered
- Unsupported terms found in output: none

### Associate Product Manager, Data Products
- Gaps shown to the user: Experience writing product requirements and user stories; figma; mixpanel; amplitude; Experience with Mixpanel or Amplitude; Experience with Figma
- Keywords still missing in tailored resume: mixpanel or amplitude; figma
- Disagreements with hand labels: none
- Partly covered (not scored): Experience running A/B tests and making decisions from the results -> app says covered
- Unsupported terms found in output: none

## How to read this

- **Keyword coverage** counts "or" alternatives once and must-have keywords double. The tailored resume can only reuse what is in the CV, so it cannot score higher than the CV; the goal is to keep coverage while cutting to the most relevant bullets.
- **Top 5 bullets** is what a recruiter sees first. Tailoring should move must-have evidence to the top.
- **Agreement with hand labels** compares the app's covered/gap call per requirement with the answer key. "Partial" requirements are not scored.
- **Guard stress test** plants made-up claims and checks the guard removes them.
