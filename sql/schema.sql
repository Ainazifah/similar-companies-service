CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS companies (
    registration_no     TEXT PRIMARY KEY,
    company_name        TEXT,
    nature_of_business  TEXT,
    state               TEXT,
    industry            TEXT,
    status              TEXT NOT NULL DEFAULT 'active',
    data_updated_at     TIMESTAMPTZ,
    status_updated_at   TIMESTAMPTZ,
    embedding           vector(384),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS companies_embedding_idx
    ON companies USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS rejected_events (
    id           BIGSERIAL PRIMARY KEY,
    message_id   TEXT,
    reason       TEXT NOT NULL,
    raw_body     TEXT,
    received_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS rejected_events_message_id_key
    ON rejected_events (message_id) WHERE message_id IS NOT NULL;