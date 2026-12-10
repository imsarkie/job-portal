# Job Portal: career intelligence assistant

Add up to five job postings, upload your resume and press **Search jobs**. Job Portal ranks the
jobs by how well you fit, shows every requirement as **strong / partial / missing** with a quote
from your resume that is checked in code, and answers questions in a chat on the same page
("What am I missing for Job #2?") with numbered sources you can verify.

The project has two repositories:

| Repository | Contents |
|---|---|
| `job-portal` (this one) | API, database, guardrails, tests, evaluation |
| `job-portal_fe` | React user interface |

## Install and run

### What you need

- Docker with Docker Compose
- Node.js 22 or newer
- An API key from [OpenRouter](https://openrouter.ai) or [Groq](https://console.groq.com)
  (both have free tiers)

### 1. Start the API and database

In this repository:

```bash
cp .env.example .env
```

Open `.env` and set the key and model. For Groq:

```ini
OPENROUTER_API_KEY=your-groq-key
OPENROUTER_BASE_URL=https://api.groq.com/openai/v1
EXTRACT_MODEL=openai/gpt-oss-120b
FALLBACK_MODELS=openai/gpt-oss-20b
```

For OpenRouter, leave out `OPENROUTER_BASE_URL` and set `EXTRACT_MODEL` to a model slug such
as `vendor/name:free`.

Then:

```bash
make up
```

The first build downloads the embedding model and takes a few minutes. The API is ready when
<http://localhost:8000/health/ready> returns `{"status":"ready"}`. API docs are at
<http://localhost:8000/docs>.

### 2. Start the user interface

In a second terminal, in the `job-portal_fe` repository:

```bash
npm install
```

```bash
npm run dev
```

Open <http://localhost:5173>.

## Using the app

1. **Job list → Create job.** Type the title and requirements, or choose *Fill from a posting*
   to paste or upload one and check the fields the model filled in.
2. **Resume → Upload resume.** PDF, DOCX or plain text, up to 5 MB. Scanned PDFs are not supported.
3. **Search jobs.** Each job is scored and the list is ranked by fit. Open *Why this score* to
   see each requirement with its evidence.
4. **Ask questions** in the chat on the same page.

Your resume text is sent to the model provider you configure. Email addresses, phone numbers
and links are removed first; names and employers are not.

Without an API key the app still indexes and searches documents. Extraction, fit analysis and
chat need a model.

## Commands

| Command | What it does |
|---|---|
| `make up` | Build and start the API and database |
| `make down` | Stop them (data is kept) |
| `docker compose down -v` | Stop them and **delete all data** |
| `make test` | Unit and integration tests (needs the database; the model is faked) |
| `make lint` | ruff |
| `make typecheck` | mypy, strict |
| `docker compose run --rm api python -m app.evals.run_eval` | Evaluation on a small labelled set, with real models |

## Troubleshooting

| Problem | What to check |
|---|---|
| Chat or analysis returns 503 | The key or `EXTRACT_MODEL` is missing or malformed in `.env`; restart after editing |
| "All models failed" with 429 | Free-tier rate limit: wait, or add `FALLBACK_MODELS` |
| Port already in use | Ports 5432, 8000 and 5173 must be free |
| The UI cannot reach the API | `VITE_API_URL` in the UI repository, default `http://localhost:8000` |

## Architecture

```mermaid
flowchart LR
  UI["React UI<br/>Resume · Job list"] -->|HTTP + X-Request-ID| API
  subgraph API["FastAPI (one container)"]
    direction TB
    ING["ingestion + guardrails<br/>parse · clean · sanitise"] --> IDX["indexing<br/>structure-aware chunks"]
    IDX --> EMB["fastembed<br/>BGE-small, local"]
    RET["retrieval<br/>vector + keyword → RRF"]
    ANA["analysis<br/>judge → verify → score in code"]
    CHAT["chat<br/>guard → route → retrieve → answer → verify"]
  end
  API <-->|SQL| PG[("Postgres 16 + pgvector<br/>HNSW · tsvector · app data")]
  API -->|"extract · judge · route · answer"| LLM["LLM provider<br/>OpenRouter or Groq"]
```

| Flow | Steps |
|---|---|
| **Create job** | form fields → composed text → sanitise → requirements taken from what you typed (no LLM), or an LLM pre-fills the form from a posting and you check it |
| **Upload** | parse → clean → sanitise → store → in the background: sections → chunks (one per role or requirement) → embeddings → extract profile or requirements (contact details redacted first; quotes verified) |
| **Search** | vector search (similarity ≥ 0.55) + keyword search → Reciprocal Rank Fusion → top 6 |
| **Fit analysis** | 3 resume excerpts per requirement → judge model (batches of 6) → quote must be in the evidence or the verdict is demoted → weighted score computed in code |
| **Chat turn** | input guard → router model → retrieve + stored fit results → answer model with citations → quotes verified → output guard → stored with a trace |

**Stack:** Python 3.12, FastAPI, psycopg 3, Pydantic v2, pgvector, fastembed, httpx (no LLM
framework), React 19, TypeScript, Vite, Tailwind v4, Docker Compose, GitHub Actions.

## Project layout

```
api/app/
├── core/         settings, database, logging, request ids, health
├── ingestion/    parse, clean, limits, sections
├── documents/    upload and job endpoints, background processing
├── extraction/   structured resume profile and job requirements
├── indexing/     chunking and embeddings
├── retrieval/    hybrid search and rank fusion
├── analysis/     evidence, judge, scoring
├── chat/         routing, context, answer, citations
├── guardrails/   injection, personal data, grounding, output checks
├── llm/          model client, structured output, versioned prompts
└── evals/        labelled set and evaluation runner
api/migrations/   SQL, applied at startup
api/tests/        unit and integration tests
```
