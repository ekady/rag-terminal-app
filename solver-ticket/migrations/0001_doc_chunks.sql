-- 0001: documentation store
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS doc_chunks (
    id bigserial PRIMARY KEY,
    source_path text NOT NULL,
    doc_title text NOT NULL,
    section text,
    kind text NOT NULL DEFAULT 'text',        -- text | mermaid | sql | code
    content text NOT NULL,
    parent_content text,
    content_hash text NOT NULL,
    embedding vector({{DIM}}),
    tsv tsvector GENERATED ALWAYS AS (
        to_tsvector('english',
            coalesce(doc_title,'') || ' ' || coalesce(section,'') || ' ' || content)
    ) STORED,
    created_at timestamptz DEFAULT now(),
    UNIQUE (source_path, content_hash)
);

CREATE INDEX IF NOT EXISTS doc_chunks_embedding_idx
    ON doc_chunks USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS doc_chunks_tsv_idx
    ON doc_chunks USING gin (tsv);

CREATE INDEX IF NOT EXISTS doc_chunks_kind_idx
    ON doc_chunks (kind);
