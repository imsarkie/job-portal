-- What the upload guardrails changed (removed instruction-like sentences, invisible
-- characters), kept so the user can see exactly what the AI was not shown.
ALTER TABLE documents ADD COLUMN guardrail_flags jsonb NOT NULL DEFAULT '[]';
