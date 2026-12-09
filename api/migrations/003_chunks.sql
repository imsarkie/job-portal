-- Retrieval units. One row per chunk; vector + keyword index side by side for hybrid search.
CREATE TABLE chunks (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id  uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    position     int  NOT NULL,
    section      text NOT NULL,
    heading      text,
    text         text NOT NULL,   -- shown and cited (PII-redacted)
    embed_text   text NOT NULL,   -- context prefix + text: what gets embedded and keyword-indexed
    start_offset int  NOT NULL,   -- span in documents.text, for source highlighting
    end_offset   int  NOT NULL,
    embedding    vector(384) NOT NULL,   -- BAAI/bge-small-en-v1.5
    embed_model  text NOT NULL,          -- detect stale vectors after a model change
    tsv          tsvector GENERATED ALWAYS AS (to_tsvector('english', embed_text)) STORED,
    UNIQUE (document_id, position)
);

CREATE INDEX chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX chunks_tsv_gin ON chunks USING gin (tsv);
CREATE INDEX chunks_document_idx ON chunks (document_id);
