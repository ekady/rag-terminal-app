-- 0003: past tickets — analyses, retrieved evidence, feedback
CREATE TABLE IF NOT EXISTS tickets (
    id bigserial PRIMARY KEY,
    external_id text,
    raw_text text NOT NULL,
    extracted jsonb,                          -- facts pulled from the ticket
    analysis jsonb,                           -- TicketAnalysis
    retrieved_ids jsonb,                      -- exact evidence used (for debugging)
    user_feedback text,                       -- good | partial | wrong
    resolution text,                          -- filled on close => note candidate
    embedding vector({{DIM}}),
    tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', coalesce(raw_text,''))) STORED,
    created_at timestamptz DEFAULT now()
);

CREATE INDEX IF NOT EXISTS tickets_embedding_idx
    ON tickets USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS tickets_tsv_idx
    ON tickets USING gin (tsv);
