CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS omni_chunks (
    corpus text NOT NULL,
    pos integer NOT NULL,
    source text NOT NULL,
    body text NOT NULL,
    start_s double precision,
    end_s double precision,
    embedding vector(512) NOT NULL,
    PRIMARY KEY(corpus,pos)
);
CREATE TABLE IF NOT EXISTS omni_runs (
    id text PRIMARY KEY, events jsonb NOT NULL
);
