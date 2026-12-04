-- ===========================================================================
-- Azure Database for PostgreSQL - tables for Study Buddy (AZURE MODE ONLY).
-- Run once:  psql "$POSTGRES_DSN" -f infra/postgres-schema.sql
--
-- LangGraph creates its own checkpoint tables automatically at startup
-- (AsyncPostgresSaver.setup()), so they are not listed here.
-- ===========================================================================

-- pgvector: lets Postgres store and search embeddings. Allow it first in the
-- Azure portal: Server parameters -> azure.extensions -> VECTOR.
CREATE EXTENSION IF NOT EXISTS vector;

-- Uploaded documents. Status is updated by the ingest_document Azure Function.
CREATE TABLE IF NOT EXISTS documents (
    id           TEXT PRIMARY KEY,
    owner_id     TEXT NOT NULL,             -- Entra ID object ID of the user
    filename     TEXT NOT NULL,
    blob_name    TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'queued',
    chunk_count  INTEGER NOT NULL DEFAULT 0,
    error        TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS documents_owner_idx ON documents (owner_id);

-- Thumbs up / down from users.
CREATE TABLE IF NOT EXISTS feedback (
    id               TEXT PRIMARY KEY,
    owner_id         TEXT NOT NULL,
    conversation_id  TEXT NOT NULL,
    answer_id        TEXT,                  -- Matches answer_evaluations.answer_id
    question         TEXT NOT NULL,
    answer           TEXT NOT NULL,
    rating           TEXT NOT NULL CHECK (rating IN ('up', 'down')),
    comment          TEXT,
    -- Optional: store an embedding of the question to find similar bad answers later.
    question_vector  vector(1536),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Automatic quality scores, written by the evaluate_answer Azure Function.
-- answer_id is the primary key, so a re-delivered event can't create a duplicate.
CREATE TABLE IF NOT EXISTS answer_evaluations (
    answer_id        TEXT PRIMARY KEY,
    owner_id         TEXT NOT NULL,
    conversation_id  TEXT NOT NULL,
    question         TEXT NOT NULL,
    answer           TEXT NOT NULL,
    source_count     INTEGER NOT NULL,
    groundedness     NUMERIC(4, 3),         -- 0.000 .. 1.000, NULL when there were no sources
    evaluator        TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Quiz scores.
CREATE TABLE IF NOT EXISTS quiz_scores (
    id          TEXT PRIMARY KEY,
    owner_id    TEXT NOT NULL,
    topic       TEXT NOT NULL,
    score       NUMERIC(5, 2) NOT NULL CHECK (score BETWEEN 0 AND 100),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS quiz_scores_owner_idx ON quiz_scores (owner_id);
