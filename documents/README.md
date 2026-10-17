# documents/

The **corpus folder** — the raw material for the RAG pipeline. Everything indexed by `indexer.py` comes from here.

## Purpose

Hold plain-text source documents that the RAG system will chunk, embed, and make searchable. This folder is the " Stage 0" of the architecture:

```
documents/  →  indexer.py  →  PostgreSQL (pgvector)  →  similarity search  →  LLM answer
```

## Contents

| File | Description |
|------|-------------|
| `story.md` | Sample corpus — a public-domain-style novel excerpt ("The Misfortunes of Miss Eleanor Vane"). Long prose is ideal for testing chunking: it has chapters, paragraphs, dialogue, and narrative flow. |

## Theory

### Why a folder, not a database dump

RAG starts with *files on disk* because that's where real knowledge lives — docs, wikis, code, transcripts. The indexer walks this directory recursively (`os.walk`), filters by supported extensions (`.md`, `.txt`, `.py`, …), and treats each file as a unit of ingestion.

### Why prose is a good test corpus

`story.md` is deliberately literary:

- **Long-range coherence** — facts about a character introduced in Chapter I still matter in Chapter III, testing whether retrieval surfaces the *right* chunk.
- **Paragraph structure** — good chunks should respect `\n\n` boundaries (which is why `recursive` is the default strategy in `chunking.py`).
- **Repeated entities** — "Eleanor", "Whitmore Cottage", "Hatherswick Park" appear in many chunks, which stresses similarity search (many near-matches; the challenge is ranking the *most relevant* one).

### What gets stored

For each chunk, the pipeline stores: `filename`, `chunk_index`, `content`, and the embedding vector. The `UNIQUE(filename, chunk_index)` constraint makes re-indexing idempotent — re-running the indexer upserts rather than duplicates.

## What was learned

- **Corpus choice shapes everything**: a RAG system tuned on short FAQ snippets behaves differently than one tuned on novels. Chunk size, overlap, and top-k all interact with document structure.
- **Idempotent ingestion matters**: the upsert pattern (`ON CONFLICT ... DO UPDATE`) means you can re-index after editing a file without manual cleanup.
- **Directory walking needs filters**: the `SUPPORTED_EXTENSIONS` set keeps binaries, caches, and hidden files out of the index — without it, `os.walk` happily ingests `.pyc` and `.DS_Store`.
- **Source attribution starts here**: storing `filename` + `chunk_index` is what later lets `rag.py` cite "answer based on story.md (chunk 42)".

## Usage

Drop any supported text file into this folder, then:

```bash
python indexer.py documents/
python indexer.py documents/ --chunking recursive --reset   # wipe & re-index
```

Then query it:

```bash
python app.py
```
