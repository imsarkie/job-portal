ALTER TABLE documents ADD COLUMN error text;

CREATE TABLE profiles (
    document_id    uuid PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
    data           jsonb NOT NULL,
    model          text NOT NULL,
    prompt_version text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE requirements (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id    uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    position       int  NOT NULL,
    text           text NOT NULL,
    priority       text NOT NULL CHECK (priority IN ('must', 'nice')),
    category       text NOT NULL,
    skill          text,
    min_years      real,
    quote          text NOT NULL,
    quote_verified boolean NOT NULL,
    model          text NOT NULL,
    prompt_version text NOT NULL
);
CREATE INDEX requirements_document_idx ON requirements (document_id, position);
