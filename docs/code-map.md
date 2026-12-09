# Code map

The backend is organised by **pipeline stage**, so the folders read in the same order as the
architecture: a document is ingested, extracted, indexed, then retrieved and analysed.

```
api/
├── app/
│   ├── main.py            App factory: routers, CORS, error handlers, migrations on startup
│   │
│   ├── core/              Cross-cutting plumbing, no business logic
│   │   ├── config.py      All settings, from environment variables
│   │   ├── db.py          Connections + tiny forward-only migration runner
│   │   ├── errors.py      ConfigError, DocumentRejected, PreconditionFailed
│   │   ├── logging.py     JSON log lines stamped with the request id
│   │   ├── request_context.py  ASGI middleware: X-Request-ID + one "request" line each
│   │   └── health.py      /health (liveness), /health/ready (DB + pgvector)
│   │
│   ├── documents/         The "documents" feature, end to end
│   │   ├── router.py      HTTP only: parse request, call service, shape response
│   │   ├── service.py     Upload use-case: validate -> parse -> clean -> store
│   │   ├── processing.py  Background work after upload: index, then extract; sets status
│   │   ├── repository.py  SQL for the documents table
│   │   └── schemas.py     Pydantic request/response models
│   │
│   ├── ingestion/         Stage 1: file -> clean text -> sections (deterministic, no LLM)
│   │   ├── parse.py       PDF / DOCX / TXT -> page texts
│   │   ├── clean.py       Bullets, whitespace, hyphenation, repeated headers/footers
│   │   ├── sections.py    Heading detection: Experience, Skills, Requirements, ...
│   │   └── limits.py      Size / page / length limits
│   │
│   ├── extraction/        Stage 2: LLM -> structured resume profile / job requirements
│   │   ├── extractors.py  Prompts + code-side checks (quote verification, skill grounding)
│   │   ├── schemas.py     The shapes the LLM must return
│   │   └── repository.py  SQL for profiles and requirements
│   │
│   ├── indexing/          Stage 3: sections -> chunks -> embeddings -> pgvector
│   │   ├── chunking.py    Structure-aware chunks + context prefix + exact source offsets
│   │   ├── embeddings.py  Local BGE-small via fastembed (query vs passage embedding)
│   │   ├── service.py     index_document(): chunk -> embed -> replace rows
│   │   ├── repository.py  SQL for chunks (vector + generated full-text column)
│   │   └── schemas.py     Chunk API model
│   │
│   ├── retrieval/         Stage 4: query -> hybrid search -> ranked evidence
│   │   ├── fusion.py      Reciprocal Rank Fusion (pure function)
│   │   ├── repository.py  Vector search (HNSW, filtered) + keyword search (tsvector, OR)
│   │   ├── service.py     hybrid_search(): embed, both searches, floor, fuse, explain
│   │   ├── router.py      POST /search
│   │   └── schemas.py     Filters, request, hits (with ranks + similarity)
│   │
│   ├── analysis/          Stage 5: fit/gap per job (retrieve -> judge -> verify -> score)
│   │   ├── scoring.py     Fit score in code: must=3, nice=1; strong=1, partial=0.5
│   │   ├── evidence.py    Resume evidence per requirement (reuses hybrid search)
│   │   ├── judge.py       Batched LLM verdicts, quote check, demotion of unsupported claims
│   │   ├── service.py     Preconditions (409/503) + background run
│   │   ├── repository.py  analyses + matches tables
│   │   ├── router.py      POST/GET /jobs/{id}/analysis, GET /analyses
│   │   └── schemas.py     Judge output, matches, API shapes
│   │
│   ├── chat/              Stage 6: conversational Q&A over documents + fit results
│   │   ├── routing.py     Intent + job scope + standalone query (1 call; degrades if it fails)
│   │   ├── context.py     Numbered excerpts within a budget, fit results, history window
│   │   ├── answer.py      Answer with [E#] citations
│   │   ├── citations.py   Verify each cited quote; drop markers that don't check out
│   │   ├── service.py     One turn: route -> short-circuit -> retrieve -> answer -> store
│   │   ├── repository.py  conversations + messages (with citations and trace)
│   │   ├── router.py      /conversations CRUD, POST /conversations/{id}/messages
│   │   └── schemas.py     Router/answer LLM output, API shapes
│   │
│   ├── guardrails/        Safety checks applied across stages
│   │   ├── injection.py   Upload sanitizer + chat input guard (no LLM; see docs/guardrails.md)
│   │   ├── output.py      Prompt-leak check and contact redaction on answers
│   │   ├── grounding.py   Is a model's quote really in the source? (handles "...")
│   │   └── pii.py         Redact emails, phones, links before indexing / LLM calls
│   │
│   ├── llm/               The only code that talks to an LLM
│   │   ├── client.py      OpenRouter HTTP client: retries, backoff, model fallback
│   │   ├── structured.py  JSON -> Pydantic validation with a repair loop
│   │   ├── factory.py     Builds the client from settings; FastAPI dependency
│   │   └── prompts/       Versioned prompt files (version stored with every result)
│   │
│   └── evals/             run_eval.py: 10 labelled cases -> evidence, judge, citation metrics;
│                             compare_models.py: try candidate models on one document
│
├── migrations/            Numbered SQL files, applied in order at startup
└── tests/
    ├── unit/              Pure logic, no DB, no network (fake LLM / embedder)
    ├── integration/       API + real Postgres (separate jobportal_test database)
    └── support/           Fakes and in-memory sample documents
```

## Dependency direction

`router -> service / processing -> stage modules (ingestion, extraction, indexing) -> repository`

- Only `*/router.py` and `core/health.py` import FastAPI.
- Only `llm/` talks to OpenRouter. Only `*/repository.py` and `core/db.py` contain SQL.
- Stage modules don't import each other's internals; `documents/processing.py` composes them.
