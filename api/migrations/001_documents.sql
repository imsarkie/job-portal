CREATE TABLE documents (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    kind         text NOT NULL CHECK (kind IN ('resume', 'job')),
    title        text NOT NULL,
    job_number   int  CHECK (job_number BETWEEN 1 AND 5),
    text         text NOT NULL,          -- cleaned text; offsets of sections refer to this
    content_hash text NOT NULL,
    status       text NOT NULL DEFAULT 'ready',
    created_at   timestamptz NOT NULL DEFAULT now(),
    CHECK ((kind = 'job') = (job_number IS NOT NULL))
);

-- One resume at a time; job slots 1..5 are unique, so "Job #2" is unambiguous.
CREATE UNIQUE INDEX documents_single_resume_uq ON documents (kind) WHERE kind = 'resume';
CREATE UNIQUE INDEX documents_job_number_uq ON documents (job_number) WHERE kind = 'job';
CREATE UNIQUE INDEX documents_hash_uq ON documents (kind, content_hash);
