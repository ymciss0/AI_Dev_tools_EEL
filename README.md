# Job Application Assistant

Upload your CV and other documents. Paste a job posting. Get a tailored resume and cover letter as Word or PDF.

Every bullet in the output comes from your own documents. The app shows which requirements you cover and which ones you don't.

## How it works

1. **Ingest.** We read PDF, DOCX, TXT and MD files. We split them into small pieces, one bullet or project each.
2. **Index.** We embed each piece and store it in Chroma.
3. **Extract.** The LLM reads the job posting and lists the requirements and tools.
4. **Match.** For each requirement, we search for the best pieces of evidence. Tools like "SQL" are also checked by exact word match.
5. **Gap analysis.** Requirements with no good evidence are shown as gaps.
6. **Generate.** The LLM rewrites the evidence into a resume. Each bullet must point to its source. We remove any bullet or skill we can't trace back.
7. **Render.** We fill a Word template and convert it to PDF with LibreOffice.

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
  render.py      Word template -> .docx -> .pdf           (Person C)
  pipeline.py    the full flow, used by UI and tests
ui/streamlit_app.py                                       (Person C)
templates/       default resume and cover letter templates
scripts/make_templates.py   builds the templates
sample_data/     a fake CV and two job postings for testing
tests/           end-to-end test (no API key needed)
terraform/       optional: deploy on one AWS VM
```

## Run it

### Option 1: Docker (recommended)

```bash
cp .env.example .env        # add your API key
docker compose up --build
```

Open http://localhost:8501.

### Option 2: Local Python

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # add your API key
export $(grep -v '^#' .env | xargs)
streamlit run ui/streamlit_app.py
```

LibreOffice is needed for PDF export. Without it you still get the .docx.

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

Three resume templates (classic, modern, compact) and two cover letter templates are built in. To change them, edit `scripts/make_templates.py` and run it again.

Users can also upload their own .docx. We keep its page setup, fonts and styles, and write the content with the styles Title, Subtitle, Heading 1, Heading 2, List Bullet and Normal.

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
