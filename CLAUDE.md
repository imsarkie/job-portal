# Job Portal: conventions for AI coding assistants

Job Portal compares one resume against several job postings (RAG + structured extraction).
Stack: FastAPI (Python 3.12), Postgres + pgvector, OpenRouter (free models) for all LLM calls,
local embeddings (fastembed, BGE-small). Frontend lives in ../job-portal_fe (React + Vite). Build is incremental: one step at a time, reviewed by the author.

## Layout
Folders follow the pipeline stages (see Project layout in `README.md`). New code goes in the stage it
belongs to. Routers stay thin, SQL lives only in `repository.py` files.

## Rules
- No orchestration frameworks (no LangChain/LlamaIndex). Pipeline stages are small typed functions.
- No new dependency without asking, and a one-line justification.
- Only `router.py` files import FastAPI. Domain logic never does.
- Every LLM call goes through `app/llm` (timeouts, retries, validation). No direct SDK calls elsewhere.
- LLM output is untrusted: validate with Pydantic, verify quotes/citations in code, compute scores in code.
- Unit tests mock the LLM. Write the test first for pure logic (chunking, fusion, scoring).
- Logs are JSON (`app/core/logging.py`): ids, counts, models, timings, outcomes. Never document
  text, chat messages, prompts, model output or secrets. Config comes from env via `app/core/config.py`.
- Types strict (mypy), `ruff` clean, small focused commits.

## Commands
- `make up` run stack, `make test`, `make lint`, `make typecheck` (all via Docker)

## Not mine to decide
README reasoning sections (decisions, trade-offs, AI usage) are written by the author, not generated.
