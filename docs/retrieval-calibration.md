# Similarity floor calibration

Model: `BAAI/bge-small-en-v1.5`, cosine similarity, against the sample resume + one job
(9 chunks). Top-2 hits per query. Measured 2026-12-10 before writing the retrieval code.

| Query (relevant)              | Top-1 | Top-1 chunk                          |
|-------------------------------|-------|--------------------------------------|
| container orchestration       | 0.655 | Skills line (Kubernetes chunk 0.645) |
| streaming data pipelines      | 0.657 | "Experience with Kafka"              |
| python experience             | 0.689 | Skills line                          |
| infrastructure as code        | 0.649 | Skills line (no Terraform hit)       |
| continuous integration        | 0.600 | Skills line (CI/CD bullet missed)    |
| university degree             | 0.698 | Education                            |
| how many years of experience  | 0.628 | "5+ years of Python"                 |

| Query (unrelated)             | Top-1 |
|-------------------------------|-------|
| sourdough bread recipe        | 0.481 |
| football world cup results    | 0.491 |
| best hiking trails            | 0.433 |
| how to knit a scarf           | 0.496 |
| stock market prediction       | 0.509 |

**Decision:** `RETRIEVAL_MIN_SIMILARITY=0.55`, between the best unrelated (0.51) and the worst
relevant (0.60) top hit. Vector-only hits below it are dropped; keyword hits are kept (an exact
term match is evidence on its own).

**Caveats:** 12 queries on 9 chunks is a smoke test, not a benchmark. BGE-small compresses
scores into a narrow band (0.40-0.70), so the margin is small. Revisit with the golden set.

**What this showed about vector-only search:** "continuous integration" missed the CI/CD
bullet and "infrastructure as code" found nothing about Terraform. The first is what keyword
search is for; the second needs skill knowledge (extraction), not retrieval.
