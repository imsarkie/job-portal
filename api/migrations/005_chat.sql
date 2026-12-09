-- Conversations are independent of documents: replacing a resume keeps the chat history,
-- but each assistant message stores a snapshot of what it cited (citations, trace).
CREATE TABLE conversations (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    title      text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE messages (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    seq             bigserial,  -- stable order; both messages of a turn share now()
    conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            text NOT NULL CHECK (role IN ('user', 'assistant')),
    content         text NOT NULL,
    citations       jsonb NOT NULL DEFAULT '[]',
    grounded        boolean,
    trace           jsonb,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX messages_conversation_seq ON messages (conversation_id, seq);
CREATE INDEX conversations_updated ON conversations (updated_at DESC);
