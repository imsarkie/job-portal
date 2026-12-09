# Job Portal: career intelligence assistant

Upload one resume and up to five job postings. Job Portal scores how well you fit each job,
shows every requirement as **strong / partial / missing** with a quote from your resume that
is checked in code, and answers questions in chat ("What am I missing for Job #2?", "Prepare me
for the Fabrikam interview") with numbered sources you can verify.

Assignment option 4 (Career Intelligence Assistant). Free OpenRouter models only.

<!-- TODO(author): add screenshots (docs/screenshots/): Documents list, a job with the
guardrail notice, Fit analysis report, Chat answer with sources + trace. -->

**Repositories:** this one (API, docs, evals) and
[`job-portal_fe`](../job-portal_fe) (React UI). <!-- TODO(author): GitHub links -->

---

## a. Quick start

Needs Docker and Node 22+.

```bash
# 1. API + Postgres/pgvector (first build downloads the embedding model, ~2 min)
cp .env.example .env        # set OPENROUTER_API_KEY and EXTRACT_MODEL (a free model slug)
make up                     # http://localhost:8000/health  ·  API docs: /docs

# 2. UI (second terminal, in the job-portal_fe repo)
npm install && npm run dev  # http://localhost:5173
```

Then upload the synthetic documents in [`samples/`](samples/): the resume, then the jobs.
`job_3_with_prompt_injection.txt` shows the guardrails at work.

| Command | What it does |
|---|---|
| `make test` | 251 tests: 172 unit, 79 integration against a real Postgres (separate test DB) |
| `make lint` / `make typecheck` | ruff, mypy `--strict` |
| `docker compose run --rm -v ./docs:/srv/docs api python -m app.evals.run_eval --out /srv/docs/eval-results.md` | Evaluation on the labelled set, with real models |

Without an API key the app still indexes and searches documents. Extraction, fit analysis
and chat need an LLM.

---

## b. Architecture

```mermaid
flowchart LR
  UI["React UI<br/>Documents · Search · Fit · Chat"] -->|HTTP + X-Request-ID| API
  subgraph API["FastAPI (one container)"]
    direction TB
    ING["ingestion + guardrails<br/>parse · clean · sanitise"] --> IDX["indexing<br/>structure-aware chunks"]
    IDX --> EMB["fastembed<br/>BGE-small, local"]
    RET["retrieval<br/>vector + keyword → RRF"]
    ANA["analysis<br/>judge → verify → score in code"]
    CHAT["chat<br/>guard → route → retrieve → answer → verify"]
  end
  API <-->|SQL| PG[("Postgres 16 + pgvector<br/>HNSW · tsvector · app data")]
  API -->|"extract · judge · route · answer"| OR["OpenRouter<br/>free models, one per task"]
```

| Flow | Steps |
|---|---|
| **Upload** | parse (PDF/DOCX/text) → clean → **sanitise** (instruction-like text and invisible characters removed) → store → in the background: sections → chunks (one per role / requirement) → embeddings → **extract** profile or requirements (contact details redacted first; quotes verified) |
| **Search** | query → vector search (similarity ≥ 0.55) + keyword search → Reciprocal Rank Fusion → top 6, with the reason each hit matched |
| **Fit analysis** | per requirement: retrieve 3 resume excerpts → judge LLM (batches of 6) → **quote must be in the evidence or the verdict is demoted** → score = weighted credit, computed in code |
| **Chat turn** | input guard → router LLM (intent, job scope, standalone query) → retrieve + stored fit results → answer LLM with `[E#]` citations → **every quote verified** → output guard → stored with a trace |

The flows in more detail, and where the line between "the LLM proposes" and "code decides"
sits: [docs/walkthrough.md](docs/walkthrough.md). Every file's purpose:
[docs/code-map.md](docs/code-map.md).

**Stack:** Python 3.12, FastAPI, psycopg 3, Pydantic v2, pgvector, fastembed, httpx (no LLM
framework) · React 19, TypeScript, Vite, Tailwind v4 · Docker Compose, GitHub Actions.

### Evidence

| What | Result | Source |
|---|---|---|
| Similarity floor | related 0.600–0.698, unrelated 0.433–0.509 → floor 0.55 (12 queries) | [retrieval-calibration.md](docs/retrieval-calibration.md) |
| Evidence found / judge agreement | 7/7 · 10/10 (labelled set, free models) | [eval-results.md](docs/eval-results.md) |
| Chat citations verified | 15/15; 3/3 answerable questions sourced; 1/1 unanswerable not invented | [eval-results.md](docs/eval-results.md) |
| Guardrails | threat → defence → test table; live probe against free models | [guardrails.md](docs/guardrails.md) |

---

## c. Productionising and scaling

<!-- TODO(author): your plan. Facts about the current state to build on:
- Single user, no authentication. Resumes are personal data (contact details are redacted
  before indexing and before LLM calls, but stored text is not encrypted beyond the disk).
- Background work (indexing, extraction, analysis) runs in-process (FastAPI BackgroundTasks):
  lost if the API restarts, not shared across replicas.
- Chat is synchronous: 10–30 s per answer on free models; one request = up to 2 LLM calls.
- Embedding model runs inside the API container (~1 s load, CPU).
- One Postgres holds vectors, keywords and app data. Forward-only SQL migrations at startup.
- Free OpenRouter tier: 429s and 400s observed (see logs); fallbacks configurable.
- Logs: JSON to stdout with request ids; per-answer traces in the DB. No metrics/alerts.
- UI is a static Vite build.
Questions worth answering: what changes with 2+ API replicas? Where do background jobs go?
Which managed Postgres offers pgvector? How do you handle PII (encryption, retention,
deletion)? What would you monitor and alert on? Paid model tier vs self-hosted? -->

_TODO(author)._

---

## d. RAG / LLM approach and decisions

<!-- TODO(author): choices considered and final choice, in your words. Facts per topic:

Chunking: structure-aware. One chunk per resume role/project, one per job requirement bullet,
other sections packed to 1200 chars. Each chunk gets a context prefix for embedding/keyword
search ("Resume › Experience › <role>", "Job #2: <title> › Requirements") and keeps exact
offsets into the cleaned text. Code: app/indexing/chunking.py.

Embeddings: BAAI/bge-small-en-v1.5, 384 dims, local via fastembed (no API cost, no PII sent),
asymmetric query/passage embedding. Observed limit: "related" scores bunch at 0.57–0.67,
so ranking within the related band is weak (a reranker would help).

Vector DB: Postgres + pgvector, HNSW (cosine) + a generated tsvector column with GIN, same
table as app data; metadata filters in SQL; hnsw.iterative_scan for filtered queries.

Retrieval: hybrid (vector + keyword), Reciprocal Rank Fusion k=60, 30 candidates per method,
top 6; floor 0.55 on vector hits only (exact keyword hits always count). Example measured:
"continuous integration CI/CD": vector alone ranked the skills line first; keyword search
found the CI/CD bullet; fusion put it first.

Orchestration: none (no LangChain/LlamaIndex): small typed functions per stage.

LLMs: free OpenRouter models, one per task (extract, judge, router, answer), fallbacks.
Last run: extract meta/muse-ember-1.1:free, judge nvidia/nemotron-3.5-super-vl:free,
answer particle-ai/particle-1:free, router = extract model. Observed: the Gemma router was
rate-limited (429); the extract model rejects strict JSON mode (400 → prompt-only fallback,
two requests per extraction) and spends ~1.9k output tokens on hidden reasoning; the same
verdicts but different wording between runs.

Prompts: versioned files in app/llm/prompts (resume_profile.v1, job_requirements.v1,
judge_fit.v2, route_query.v1, answer.v1). Documents always inside <document> tags as data.
JSON schema output validated by Pydantic, with a repair loop (the error is shown to the model).

Context management (chat): numbered excerpts, job and resume interleaved, 6000-char budget
(excerpts skipped, never cut), stored fit results always included, last 6 messages
(each ≤ 600 chars). Router rewrites follow-ups into standalone queries.

Guardrails: docs/guardrails.md. Quality: tests + eval (above). Observability: JSON logs,
request ids across background work, per-LLM-call lines (model, latency, tokens), per-answer
traces shown in the UI ("How this answer was made"). -->

_TODO(author)._

---

## e. Key technical decisions

<!-- TODO(author): the 4–6 decisions you'd defend first, and what each costs.
docs/walkthrough.md has a decisions/costs table as a study aid; write yours in your words.
The fit-score weights (must 3, nice 1; strong 1, partial 0.5) are yours to justify:
app/analysis/scoring.py. -->

_TODO(author)._

---

## f. Engineering standards

<!-- TODO(author). Facts:
Followed: 251 automated tests (unit + integration against real Postgres; LLM mocked, plus a
few real-embedding-model tests); test-first for pure logic (chunking, fusion, scoring,
citations, guardrail patterns); an adversarial suite where the fake LLM obeys attackers;
mypy --strict; ruff; CI on every push (lint, types, tests with a pgvector service);
Docker Compose; typed settings from env; layering (routers thin, SQL only in repository.py,
LLM calls only via app/llm); no new dependency without a written reason (pyproject comments);
JSON logs that never contain document text (tested); small commits.
Skipped: authentication; frontend tests; end-to-end browser tests; durable job queue;
migration rollbacks; API rate limiting; load testing; PDF layout edge cases (columns,
tables); detecting white text in PDFs. -->

_TODO(author)._

---

## g. How I used AI tools

<!-- TODO(author): your process, do's and don'ts. Facts from this repo:
- Built with Claude Code, one step at a time; each step reviewed before the next.
- CLAUDE.md holds the rules the assistant must follow (no frameworks, no new deps without
  asking, LLM output untrusted, tests first for pure logic, logging rules, and that README
  reasoning is written by you). docs/code-map.md keeps the layout readable for humans and AI.
- Gates on AI-written code: tests, mypy --strict, ruff, CI, and live checks with real models.
- Examples where AI output was corrected: you stopped feature creep mid-build and trimmed the
  remaining steps; live runs exposed a router failure that made chat claim a job was
  "not analysed"; an eval metric that marked a correct refusal as a failure; guardrail
  patterns that a paraphrased attack slipped past.
- Eval labels were drafted by the AI and need your review (app/evals/golden.json).
- Commits are marked Co-Authored-By. -->

_TODO(author)._

---

## h. With more time

<!-- TODO(author): your priorities. Known gaps found while building:
reranker for the narrow embedding score band · remember per model that strict JSON mode is
unsupported (halves requests) · streaming chat answers · bigger labelled set + run-to-run
variance of verdicts · white-text / keyword-stuffing detection in PDFs · auth and PII
encryption/retention · durable background jobs · frontend tests · single repo with the UI in
Docker Compose. -->

_TODO(author)._
