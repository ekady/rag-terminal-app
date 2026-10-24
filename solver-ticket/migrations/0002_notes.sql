-- 0002: learned notes (atomic, human-confirmed, supersedeable)
CREATE TABLE IF NOT EXISTS notes (
    id bigserial PRIMARY KEY,
    content text NOT NULL,                    -- ONE atomic, self-contained fact
    tags text[] DEFAULT '{}',
    status text NOT NULL DEFAULT 'active',    -- active | superseded | rejected
    supersedes_id bigint REFERENCES notes(id),
    source_message_id text,                   -- which chat message created it
    created_at timestamptz DEFAULT now(),
    review_by date,                           -- optional staleness check
    embedding vector({{DIM}}),
    tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED
);

CREATE INDEX IF NOT EXISTS notes_embedding_idx
    ON notes USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS notes_tsv_idx
    ON notes USING gin (tsv);

CREATE INDEX IF NOT EXISTS notes_status_idx
    ON notes (status);
