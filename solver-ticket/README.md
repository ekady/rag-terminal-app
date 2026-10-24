# 🎫 solver-ticket — ticket analysis assistant

Paste a ticket → get a structured, cited triage. Ask a question → get an answer
grounded in your docs, notes, and past tickets. Teach it facts with
`/remember` (never saved without your confirmation). Explain a mermaid diagram
or SQL query with `/explain`.

Implements `reference.md` Phases 0–1 on the repo's existing stack:
**Python, LangGraph, Postgres + pgvector, OpenAI, rich terminal UI.**

## Run

```bash
# 1. Postgres + pgvector must be reachable (see root README / .env)
#    docker start postgres-vector     # if you use the container

# 2. Index your documentation (keeps ```mermaid / ```sql blocks intact)
python3 -m solver-ticket.ingest solver-ticket/docs

#    sample docs in other formats (runbooks, ADRs, postmortems, SQL cookbooks):
python3 -m solver-ticket.ingest solver-ticket/examples

# 3. Chat
python3 -m solver-ticket.app
```

## Schema migrations

Tables live in versioned SQL files — `solver-ticket/migrations/0001_*.sql` …
applied in filename order and journaled in `schema_migrations`.

```bash
python3 -m solver-ticket.migrate            # apply pending
python3 -m solver-ticket.migrate --status   # show applied / pending
python3 -m solver-ticket.ingest <path> --reset   # drop solver-ticket tables + re-migrate
```

The app and ingester also auto-apply pending migrations at startup, so a fresh
database is created on first run (Postgres + pgvector + `createdb rag_db` is the
only manual step).

**Adding a migration:** drop a new `0004_your_change.sql` into `migrations/`.
Rules: must be idempotent (`IF NOT EXISTS`) so existing databases can baseline,
`{{DIM}}` is substituted with `EMBEDDING_DIMENSIONS`, each file runs in one
transaction (a failure rolls back and is not journaled). Only solver-ticket's
own tables (`doc_chunks`, `notes`, `tickets`, `schema_migrations`) are touched
by `--reset`.

## Commands

| Command | What it does |
|---|---|
| `/ticket` | Paste a ticket (end with `/send`) → structured analysis |
| `/ask <question>` | Question → cited answer |
| `/remember <fact>` | Propose a note → confirm / replace / edit / cancel |
| `/explain` | Paste a mermaid/SQL block (end with `/send`) → explanation |
| `/ingest <path>` | Index files/dirs (idempotent: content-hash dedup) |
| `/notes` · `/notes --all` | List notes (`--all` includes superseded) |
| `/tickets` | Recent analyses |
| `/feedback good\|partial\|wrong` | Grade the last analysis |
| `/sources` | Toggle evidence + trace (queries, scores) display |

Free text is routed automatically: a message containing a ` ```mermaid ` /
` ```sql ` fence is explained; anything else is classified as **analyze**
(it's a ticket) or **ask** (it's a question).

## Architecture

```
paste ticket ──┐                                  ┌── search_docs     (hybrid)
               ▼                                  │── search_notes    (hybrid, active only)
 chat ───► intent router ──► extract facts ──► retrieve ──► ├── search_past_tickets (hybrid)
               │                                │
               │ "remember…" (slash cmd only)   ▼            ┌── TicketAnalysis (pydantic)
               ▼                                analyze ─────►│    + evidence + missing_info
        propose atomic note ──► dedupe/conflict ──► CONFIRM (you) ──► save / supersede
```

One LangGraph (`solver-ticket/graph.py`) with four paths: **analyze**, **ask**,
**remember**, **explain**. Note saving pauses on a LangGraph `interrupt()`;
the REPL resumes it with `Command(resume=...)` (in-memory checkpointer).

### Two knowledge stores, not one

| | `doc_chunks` | `notes` |
|---|---|---|
| Source | files you ingest | facts you type in chat |
| Shape | long, structured (chunks + parent section) | one atomic fact = one embedding |
| Mutability | re-ingest the file | edit / supersede individually |
| Trust | high | medium, dated, human-confirmed |

`tickets` stores every analysis (`extracted`, `analysis`, `retrieved_ids`,
`user_feedback`) and feeds similar-past-ticket retrieval.

### Hybrid search from day one

`score = 0.6 · cosine + 0.4 · ts_rank_cd + 0.15 exact-term bonus`, computed in
SQL over `embedding <=>` and a generated `tsvector` column — because tickets are
full of exact terms ("E-4102", "payments-svc") that embeddings smear.
Retrieval runs 2–3 queries built from **extracted facts**, never the raw ticket.

### Mermaid / SQL handling

- Fenced blocks are atomic chunks — never split by the chunker.
- `.sql` files are split on statement boundaries, stored as `kind='sql'`.
- Every chunk keeps its header path (`§ Error codes > E-4102`) and a truncated
  parent section for context.
- `/explain` retrieves matching docs/schema first, then explains the block with
  citations (and flags SQL syntax/perf risks).

### Memory safety rules (reference §5)

1. **Only your own chat messages can create notes.** The router's `RouteChoice`
   is a `Literal["analyze", "ask"]` — model output cannot reach the write path;
   `remember` is only set by the `/remember` command. Ticket text is untrusted
   input and never flows into a note.
2. **Confirm before saving** — the exact note is shown; nothing is written until
   you answer `save` / `replace:<id>` / `edit <text>` / `cancel`.
3. **Atomic + self-contained** — the LLM rewrites your message with names spelled
   out and `(Confirmed <date>)`.
4. **Dedupe/conflict at write time** — cosine similarity ≥ 0.82 *or* the same
   error code (`E-4107`) as an existing note; contradicting docs are surfaced too.
5. **Supersede, never delete** — old note gets `status='superseded'`, linked by
   `supersedes_id`.
6. **Provenance in every answer** — `[Doc: …]` vs `[Note #12, date]`.
7. Citations are validated: an evidence ref that wasn't actually retrieved is
   dropped from the analysis.

## Analysis output (fixed shape)

```python
TicketAnalysis(summary, category, suggested_priority, probable_cause,
               confidence, suggested_steps, evidence[], missing_info[], draft_reply)
```

Prompt rule that matters most: *use only the provided evidence; if the knowledge
base doesn't cover it, say so — don't guess a root cause.* `missing_info`
turns "I don't know" into questions for the reporter.

## Settings (all optional, `.env`)

| Variable | Default | |
|---|---|---|
| `SOLVER_CHUNK_SIZE` / `SOLVER_CHUNK_OVERLAP` | `1200` / `150` | chunker |
| `SOLVER_W_VECTOR` / `SOLVER_W_KEYWORD` | `0.6` / `0.4` | hybrid weights |
| `SOLVER_EXACT_BONUS` | `0.15` | exact-term bonus |
| `SOLVER_TOP_K` | `5` | hits per store |
| `SOLVER_QUERIES_MAX` | `3` | fact queries per ticket |
| `SOLVER_NOTE_CONFLICT_THRESHOLD` | `0.82` | note dedupe cosine |
| `SOLVER_ROUTER_MODEL` / `SOLVER_ANALYSIS_MODEL` | `LLM_MODEL` | per-job models |

## Build order (from reference.md)

- [x] **Phase 0** — ingest docs, paste ticket, structured analysis with citations
- [x] **Phase 1** — notes with confirm, dedupe, supersede
- [x] hybrid search + fact-based query extraction + past tickets (partial Phase 2)
- [x] mermaid/SQL explain
- [ ] Phase 3 — golden set (30–50 resolved tickets), retrieval hit rate, RAGAS faithfulness, feedback stats
- [ ] Phase 4 — ticket-system integration (which system do you use? Jira/Zendesk/ServiceNow/Freshdesk)
- [ ] Phase 5 — re-ranker, only if Phase 3 numbers show noisy top-5
