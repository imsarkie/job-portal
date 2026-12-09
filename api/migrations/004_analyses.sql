-- One fit analysis per job (re-running replaces it). Deleting the job or the resume deletes it.
CREATE TABLE analyses (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id         uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    resume_id      uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    status         text NOT NULL DEFAULT 'processing',
    error          text,
    score          int,      -- 0..100, computed in code; NULL until ready
    must_have_gaps int,
    breakdown      jsonb,
    model          text NOT NULL,
    prompt_version text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (job_id)
);

-- Requirement text is snapshotted (not a foreign key) so a match stays readable and stable
-- even if the job is re-extracted; re-processing a document deletes its analyses anyway.
CREATE TABLE matches (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    analysis_id      uuid NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    position         int  NOT NULL,
    requirement_text text NOT NULL,
    priority         text NOT NULL CHECK (priority IN ('must', 'nice')),
    category         text NOT NULL,
    skill            text,
    verdict          text NOT NULL CHECK (verdict IN ('strong', 'partial', 'missing')),
    quote            text NOT NULL,
    quote_verified   boolean NOT NULL,
    reason           text NOT NULL,
    demoted          boolean NOT NULL,
    evidence         jsonb NOT NULL,   -- snapshot of the excerpts the judge saw
    UNIQUE (analysis_id, position)
);
