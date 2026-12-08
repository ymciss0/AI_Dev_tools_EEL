# Job Application Assistant

Upload your CV and other documents. Paste a job posting. Get a tailored resume and cover letter as Word or PDF.

Every resume bullet links to an item in your own documents. The app shows which
requirements have evidence and which ones do not. Review each generated claim
against its source before using it in an application.

## How it works

1. **Ingest.** We read PDF, DOCX, TXT and MD files. We split them into small pieces, one bullet or project each.
2. **Index.** We embed each piece and store it in Chroma.
3. **Extract.** The LLM reads the job posting and lists the requirements and tools.
4. **Match.** For each requirement, we search for the best pieces of evidence. Tools like "SQL" are also checked by exact word match.
5. **Gap analysis.** Requirements with no good evidence are shown as gaps.
6. **Generate.** The LLM rewrites the evidence into a resume. Each bullet must
   point to a source ID. The current validator rejects unknown IDs and skills
   absent from the documents; it cannot fully verify every rewritten sentence.
7. **Render.** We fill a built-in Jinja DOCX template with `docxtpl`; the exported
   resume links each bullet to its original claim in an evidence appendix.
   LibreOffice converts the DOCX to PDF.

## Project layout

```
app/
  schemas.py     data contracts (agree on these first)
  config.py      settings from .env
  llm.py         LLM + embedding calls (only file that talks to the API)
  ingest.py      read files, split into chunks          (Person A)
  store.py       Chroma or in-memory vector store         (Person A)
  match.py       evidence search + gap analysis           (Person A)
  extract.py     job posting -> requirements              (Person B)
  generate.py    resume + cover letter, grounding check   (Person B)
  metrics.py     keyword coverage before vs. after        (Person B)
  render.py      docxtpl -> sourced .docx -> .pdf          (Person C)
  pipeline.py    the full flow, used by UI and tests
ui/streamlit_app.py                                       (Person C)
templates/       default resume and cover letter templates
scripts/make_templates.py   builds the templates
sample_data/     a fake CV and two job postings for testing
tests/           end-to-end test (no API key needed)
terraform/       optional: deploy on one AWS VM (requires AWS credentials)
```

## Run it

### Option 1: Docker (recommended)

```bash
cp .env.example .env        # mock mode works without a key
docker compose up --build
```

Open http://localhost:8501.
Docker Compose waits for the Chroma health check before starting the app.
The build includes only application files; local `.env` credentials and Chroma
data are excluded from the image.

### Option 2: Local Python

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
LLM_PROVIDER=mock streamlit run ui/streamlit_app.py
```

For real model calls, set `LLM_PROVIDER=openai` and configure a compatible
provider in the local `.env` file. Do not commit credentials. LibreOffice is
needed for PDF export; without it you still get the DOCX.

### Mock mode (no API key)

Set `LLM_PROVIDER=mock`. Extraction uses simple rules and embeddings are hashed words. The output is rougher, but the whole app runs. Use it to build the UI and test without spending credits.

```bash
LLM_PROVIDER=mock pytest -q
```

## Data contracts

These live in `app/schemas.py`. Everyone codes against them.

| Object | Made by | Fields |
|---|---|---|
| `Chunk` | ingest | id, text, source_doc, section, role, date |
| `Requirements` | extract | title, company, seniority, must_have, nice_to_have, tools |
| `Match` | match | requirement, kind, chunks, scores, score, covered |
| `ResumeJSON` | generate | name, contact, summary, experience[role, org, dates, bullets[text, source_id]], skills, education |
| `CoverLetterJSON` | generate | name, contact, recipient, company, paragraphs, closing |

## Templates

Three resume templates (classic, modern, compact) and two cover letter templates
are built in. They contain Jinja placeholders. To edit their content or styles,
update `scripts/make_templates.py`, then run it again. User-uploaded templates
are out of scope for this MVP.

The exported resume includes an evidence appendix. Each bullet's `[S#]` link
points to its source document name, role, date, and original text. The UI also
shows the same source under each bullet. Review generated summaries and cover
letters manually; source-linked resume bullets alone are not a complete factual
verification of those sections.

## Optional AWS demo deployment

Terraform creates a single EC2 instance, an app-only security group, and an
instance role. Supply `allowed_cidr` explicitly to limit who can open the
unauthenticated app. An optional `openai_secret_arn` points to an *existing*
AWS Secrets Manager secret containing the API key as plain secret text; the
key itself must not be passed as a Terraform variable. With no secret ARN,
the deployment runs in offline mock mode, which is useful for infrastructure
checks but is not a live LLM demonstration.

```bash
cd terraform
terraform init
terraform apply -var='allowed_cidr=YOUR_PUBLIC_IP/32' -var='openai_secret_arn=YOUR_SECRET_ARN'
# terraform destroy -var='allowed_cidr=YOUR_PUBLIC_IP/32' -var='openai_secret_arn=YOUR_SECRET_ARN'
```

Until PR #3 is merged, add `-var='repo_ref=oscar/part-c-ui-templates-deploy'`
to deploy this Part C version. After the merge, the default `main` ref works.

The app has no user authentication. Use synthetic sample documents for a public
demo and tear down the VM and its Chroma volume after use. This single-VM HTTP
setup is a classroom demo, not a public production service; it has no TLS or
user sign-in.

## Evaluation

- **Requirement coverage:** share of must-haves with evidence.
- **Keyword match:** share of the posting's keywords found in the original documents vs. the tailored resume.
- **Grounding:** every bullet has a valid source id. Ungrounded content is removed and reported.
- **Human check:** a few people compare the original and tailored resumes without knowing which is which.

## Tuning

- `MATCH_THRESHOLD`: similarity needed to count a requirement as covered. Try a few values on the sample postings.
- `TOP_K`: how many pieces of evidence to keep per requirement.
- Prompts are at the top of `extract.py` and `generate.py`.

## Privacy

CVs hold personal data. Each browser session gets its own Chroma collection. The "Delete my documents" button clears it. Text is sent to the LLM provider for extraction, embedding and generation.

## Future work

- Fine-tuned model for posting parsing
- Skills taxonomy (O*NET / ESCO) as a second knowledge base
- Smarter parsing of user templates (placeholders, columns)
- Login and saved profiles
