# Job Application Assistant

Upload your CV and other documents. Paste a job posting. Get a tailored resume and cover letter as Word or PDF.

Every resume bullet links to an item in your own documents. The app shows which
requirements have evidence and which ones do not. Review generated claims
against their sources before using them.

## How it works

1. **Ingest.** We read PDF, DOCX, TXT and MD files. We find the document type (CV, project report, README) and split it into small pieces: one bullet or one paragraph each, with its section and role.
2. **Index.** We embed each piece on the server with a small local model (BAAI/bge-small-en-v1.5) and store it in FAISS, in a folder for your session.
3. **Extract.** The LLM reads the job posting and lists the requirements and tools.
4. **Match.** For each requirement, we search for the best pieces of evidence. Tools like "SQL" are also checked by exact word match.
5. **Gap analysis.** Requirements with no good evidence are shown as gaps.
6. **Generate.** The LLM rewrites the evidence into a resume. Each bullet must point to its source. The source ID validator does not prove every reworded sentence is true.
7. **Render.** We fill a built-in Jinja DOCX template with `docxtpl`; the exported
   resume links each bullet to its original claim in an evidence appendix.
   LibreOffice converts the DOCX to PDF.

## Project layout

```
app/
  schemas.py     data contracts (agree on these first)
  config.py      settings from .env
  llm.py         LLM calls (only file that talks to the LLM API)
  ingest.py      read files, clean text, find document type  (Person A)
  chunkers.py    one chunker per document type             (Person A)
  embeddings.py  text -> vectors, local model              (Person A)
  store.py       FAISS vector store, one folder per session (Person A)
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
cp .env.example .env        # local AI retrieval works without a paid API key
docker compose up --build
```

Open http://localhost:8501.
Compose runs one application container with FAISS files and local model weights
on a persistent `app-data` volume. The first upload downloads the embedding
and reranker models; an internet connection is needed once. No Chroma service
or `CHROMA_HOST` setting is used. Docker builds exclude `.env`, real CVs and
local vector data from the image.

### Option 2: Local Python

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
LLM_PROVIDER=mock streamlit run ui/streamlit_app.py
```

Docker uses a local embedding model and reranker by default; the model weights
download on first use. With `LLM_PROVIDER=mock`, job parsing and writing use
offline rules. For a real writing model, set `LLM_PROVIDER=openai` and
configure a compatible provider in the local `.env` file. Do not commit
credentials. LibreOffice is needed for PDF export; without it you still get
the DOCX.

### Mock mode (no API key)

For fast offline tests, `LLM_PROVIDER=mock EMBED_PROVIDER=mock RERANKER=none`
uses rule-based extraction and hashed-word embeddings. It does not measure
the quality of the local AI retrieval model.

```bash
LLM_PROVIDER=mock EMBED_PROVIDER=mock RERANKER=none pytest -q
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
the deployment uses local AI retrieval, but offline rules for writing; it is
not a live LLM writing demonstration.

```bash
cd terraform
terraform init
terraform apply -var='allowed_cidr=YOUR_PUBLIC_IP/32' -var='openai_secret_arn=YOUR_SECRET_ARN'
# terraform destroy -var='allowed_cidr=YOUR_PUBLIC_IP/32' -var='openai_secret_arn=YOUR_SECRET_ARN'
```

The app has no user authentication. Use synthetic sample documents for a public
demo and tear down the VM and its persistent app data volume after use. This
single-VM HTTP setup is a classroom demo, not a public production service.
Until this C-on-FAISS branch is merged, deploy with
`-var='repo_ref=oscar/part-c-faiss'` so Terraform checks out the intended code.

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

CVs hold personal data. Your documents are read, embedded and stored on the server that runs the app. They are not sent to any API for this. Each browser session has its own folder. "Delete my documents" deletes it, and folders unused for 24 hours are deleted automatically. Only the job posting and the pieces of your experience that match it (up to 30, plus education) are sent to the LLM to write the resume and cover letter.

## Future work

- Fine-tuned model for posting parsing
- Skills taxonomy (O*NET / ESCO) as a second knowledge base
- Smarter parsing of user templates (placeholders, columns)
- Login and saved profiles
