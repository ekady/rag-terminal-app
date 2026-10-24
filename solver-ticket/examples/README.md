# Example docs — formats solver-ticket understands

Drop files shaped like these into your own `docs/` folder and run:

```bash
python3 -m solver-ticket.ingest path/to/your/docs
```

Only **UTF-8 text** is read: `.md .markdown .txt .sql .mermaid .mmd` plus source
files (`.py .js .ts .go .java .sh .yaml .json …`). PDFs/Word exports must be
converted to text first.

## How your files get chunked (what to lean on)

| You write | solver-ticket does |
|---|---|
| `#` / `##` / `###` ATX headers | Section path → citation `file.md § Runbook > Error codes > E-4102` |
| ```` ```mermaid ```` fence | **Atomic** — never split, stored as `kind=mermaid` |
| ```` ```sql ```` (or unlabeled SQL) fence | **Atomic** — stored as `kind=sql` |
| `.sql` file | Split on `;` statement boundaries, each statement atomic |
| Everything else | Recursive split at `SOLVER_CHUNK_SIZE` (1200 chars), 150 overlap |
| Each chunk | Keeps its section path + first 2000 chars of the section as parent context |

## Formatting rules that make retrieval good

1. **Short, specific headers.** The header is the citation. `### E-4102 — expired
   payment token` beats `### Errors`.
2. **One topic per section.** Aim for sections under ~1200 chars; a huge section
   gets split mid-thought (parent context is appended, but self-contained is better).
3. **Write exact terms verbatim** — error codes (`E-4102`), service names
   (`payments-svc`), table names (`orders`), endpoints (`POST /checkout`).
   Hybrid search matches these literally; embeddings alone would smear them.
4. **Fences for anything structured** — diagrams, queries, configs, JSON payloads.
   Never let the chunker split them.
5. **Lead with the answer.** First sentence of a section is what the model sees
   first in a retrieved chunk.
6. **Metadata as a bold line under the title** (owner/date/version). There is no
   YAML front-matter parsing — it would be indexed as text.
7. **Q&A files**: one `## Q: …` section per question — each becomes its own chunk.
8. Re-ingest after editing — it's idempotent (`content_hash` dedup):
   `python3 -m solver-ticket.ingest <path>`.

## The examples

| File | Demonstrates |
|---|---|
| [`md/runbook-search-latency.md`](md/runbook-search-latency.md) | Troubleshooting runbook: symptom table, error-code sections, mermaid sequence, SQL |
| [`md/business-flow-purchase-order.md`](md/business-flow-purchase-order.md) | **Business process flow**: lane-style flowchart, threshold/gate rules, states table |
| [`md/architecture-order-service.md`](md/architecture-order-service.md) | Architecture doc: flowchart + sequence + ER diagram, component table |
| [`md/faq-data-pipeline.md`](md/faq-data-pipeline.md) | Q&A format — one `## Q:` section per question |
| [`md/postmortem-2026-09-14-outage.md`](md/postmortem-2026-09-14-outage.md) | Incident write-up: timeline, root cause, action items |
| [`md/reference-error-codes.md`](md/reference-error-codes.md) | Error-code catalog (tables are keyword-search magnets) |
| [`md/adr-0008-message-queue.md`](md/adr-0008-message-queue.md) | Decision record: context / decision / consequences |
| [`md/changelog.md`](md/changelog.md) | Release notes, one `## <version>` section each |
| [`sql/schema-billing.sql`](sql/schema-billing.sql) | DDL: one statement per `;`, `-- comment` above each object |
| [`sql/queries-support-cookbook.sql`](sql/queries-support-cookbook.sql) | Named support queries with a `-- Q:` header comment |

Try them: `python3 -m solver-ticket.ingest solver-ticket/examples`
(delete afterwards with `DELETE FROM doc_chunks WHERE source_path LIKE '%examples%';`
if you don't want sample content in your answers).
