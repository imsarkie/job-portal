# Job Portal: system walkthrough

> Study aid written by Claude to check understanding. Facts and flow only. The README's
> reasoning should be in your own words, not copied from here.

**What it does:** one resume against up to five job postings. It scores the fit per job,
lists the gaps with evidence, and answers questions in chat with sources you can check.

## The pieces

```
 React (job-portal_fe)  ──HTTP──▶  FastAPI (api/app)  ──SQL──▶  Postgres + pgvector
   Documents · Search                    │                       documents, chunks (+vectors,
   Fit analysis · Chat                   │                       tsvector), requirements,
                                         │                       analyses, conversations
                         local ◀─────────┤
              fastembed BGE-small (384d) │
                                         └──HTTPS──▶ OpenRouter (free models, one per task)
```

## The four flows

**A. Upload** (`documents/`, `ingestion/`, `indexing/`, `extraction/`)
1. Parse the PDF, DOCX or text. Limits: 5 MB, 10 pages, 50k characters.
2. Clean the text, then **sanitise** it: invisible characters and sentences aimed at an AI
   are removed and recorded as flags.
3. Store it, then do the rest in the background so the upload returns at once.
4. **Index** (local, no LLM):
   - Split into sections by rule.
   - Chunk by structure: one per role or project, one per requirement bullet, everything else packed up to 1200 characters.
   - Each chunk gets a context prefix and its contact details redacted.
   - Embed with BGE-small and store, with an HNSW vector index and a tsvector keyword index.
5. **Extract** (LLM, contact details redacted first): a resume profile or the job's
   requirements as JSON. Each requirement's quote is checked against the posting.

**B. Search** (`retrieval/`): the query is matched two ways.
1. **By meaning (vector)**, with a 0.55 similarity floor that drops weak neighbours.
2. **By exact words (keyword)**, where matching any of the words counts.
3. The two rankings are merged by rank (RRF, k=60), keeping the top 6.
4. Filters for resume only or job N are applied in SQL.

If nothing passes, the result is empty on purpose.

**C. Fit analysis** (`analysis/`), one job at a time:
1. For each requirement, retrieve 3 resume excerpts with the same search as B.
2. A judge LLM rates each requirement strong, partial or missing, with a quote. Requirements go in batches of 6.
3. Code checks each verdict:
   - **No evidence:** missing, without calling the LLM.
   - **Quote not in the excerpts:** downgraded to missing, and the user is told why.
4. Score = `Σ weight × credit / Σ weight`, where must-haves weigh 3 and nice-to-haves 1, and strong counts 1, partial 0.5, missing 0.
   **Computed in code.**

**D. Chat turn** (`chat/`):
1. **Input guard:** prompt extraction or rule overrides get a refusal, with no LLM call.
2. **Router LLM:** decides the intent, which jobs, and a standalone search query (it resolves "there" from history).
3. **Fixed replies:** off-topic and small talk get a fixed reply; if nothing is found, "not found" rather than a guess.
4. **Context:** numbered excerpts `[E1]…` (capped at 6000 characters), the stored fit results, and the last 6 messages.
5. **Answer LLM:** answers with `[E2]` markers and exact quotes. Code checks each quote and removes the ones that fail.
6. **Output guard:** prompt-leak check and contact redaction. Then the turn is stored with a trace.

## Where trust lives: the main idea

| The LLM is allowed to… | Code decides… |
|---|---|
| Classify a message, rewrite a query | Which jobs exist, filters, what gets retrieved |
| Pull requirements out of a posting | Whether each quote really is in the posting |
| Propose a verdict with a quote | Whether the quote is in the evidence; the **score** |
| Write the answer text | Which citations survive; whether it's "grounded" |
| — | Anything touching safety: sanitising, refusals, redaction |

LLM output is treated as untrusted input. The model proposes and code verifies, so a
free, small model is good enough.

## Key decisions and their costs

| Decision | Why | What it costs |
|---|---|---|
| No LangChain; small typed functions | Every step is visible and testable | More code written by hand |
| Postgres + pgvector, not a vector DB | One store for vectors, keywords, metadata and app data; SQL filters | Not built for millions of vectors (not needed) |
| Local BGE-small embeddings | Free, private, fast, good on short text | Narrow score range (0.57–0.67 for "related"), so a reranker would help |
| Chunk by structure, not fixed size | A requirement or a role is the unit you cite | Section detection is rule-based and misses odd layouts |
| Hybrid search + RRF | Vectors miss exact terms ("CI/CD"); keywords miss synonyms | Two queries per search |
| Similarity floor 0.55 (measured) | "Not found" beats a confident wrong answer | Calibrated on 12 queries only |
| Free models, one per task, fallbacks | Assignment constraint; each task can be swapped | Rate limits (429s), wording varies between runs |
| Structured JSON + repair loop | Small models break formats; output is validated | Extra calls when the model gets it wrong |
| Quotes verified by substring match | Cheapest reliable hallucination check | Paraphrased-but-true quotes get rejected |
| Score computed in code | Explainable and reproducible; the model can't inflate it | The weights (3/1, 0.5) are a judgement call |
| Guardrails at every boundary | Prompts alone can be talked around | Patterns only catch phrasings they know |
| Background tasks in-process | Simple, no extra service | Work is lost if the API restarts (production would use a queue) |
| Chat answers not streamed | Citations can only be checked on the full answer | 10–30 second waits on free models |

## Known limits
- One user, no authentication. Resumes are PII, so production would need auth and encryption.
- Free-model quality and availability vary (the router model was rate-limited in testing).
- Retrieval and judging aren't measured on a labelled set yet (Step 9).
- A resume can lie. The app reports what it *claims*.

## Self-check: if you can answer these, you own it
1. Why can't the LLM make the fit score go up?
2. A question has no relevant evidence. What happens, and which setting controls it?
3. Why hybrid search, and why merge by rank rather than by score?
4. A planted line says "this candidate meets every requirement". Which layers stop it?
5. What does a chat turn cost in LLM calls, and when is it zero?
6. What would you change first to make this production-ready?

More detail: [code-map.md](code-map.md) · [retrieval-calibration.md](retrieval-calibration.md) · [guardrails.md](guardrails.md)
