# Search Service Runbook

**Owner:** discovery squad · **Updated:** 2026-09-30 · **Target:** p95 latency < 400 ms

## Symptom → first check

| Symptom | First check | Usual cause |
|---|---|---|
| Search results slow (>1s) | `kibana` latency dashboard | shard rebalance in progress |
| Search returns 503 | `kubectl get deploy search-api` | upstream query timeout |
| Results missing recent docs | `search-indexer` lag metric | indexer consumer behind |
| Empty results for known term | try the term in quotes | analyzer tokenizes differently |

## Error codes

### SEARCH-503 — upstream query timeout

The query planner exceeded its 2s budget. Usually a wildcard query
(`*term*`) or a `sort` on an unindexed field. Do not restart pods for this;
find the query instead.

### NOINDEX-042 — index rebuild in progress

Index is being rebuilt after a mapping change. Search is degraded but writes
are safe. Rebuild typically takes 8–15 minutes; check progress with the SQL
under "Rebuild progress" below.

### RANK-011 — script score failure

A custom ranking script referenced a field that no longer exists in the
mapping. Rolling back the mapping fixes it; the ranking script must be
redeployed by #search-oncall.

## Diagnosis

### Find slow queries

```sql
SELECT query_text, duration_ms, hits_returned, started_at
FROM search_queries
WHERE duration_ms > 1000
  AND started_at > now() - interval '15 minutes'
ORDER BY duration_ms DESC
LIMIT 20;
```

### Rebuild progress

```sql
SELECT index_name, phase, percent_done, started_at
FROM index_rebuilds
WHERE status = 'running'
ORDER BY started_at;
```

## Request lifecycle

```mermaid
sequenceDiagram
    participant U as User
    participant A as search-api
    participant P as query-planner
    participant I as search-index (read replica)
    U->>A: GET /search?q=payment
    A->>P: plan query (2s budget)
    P->>I: scroll + fetch top 50
    I-->>P: hits
    P-->>A: ranked results
    A-->>U: JSON + facets
    Note over A,P: timeout here → SEARCH-503
```

## Fix

1. Confirm the symptom on the latency dashboard, note the timestamp.
2. Pull the slow queries (SQL above) — identify the offending `query_text`.
3. If it is a wildcard/sort issue: rewrite the query, or add the missing field
   to the mapping and trigger a rebuild (expect NOINDEX-042 for ~10 minutes).
4. If latency persists after the query is fixed, check whether a shard
   rebalance is running (`search-indexer` logs) and let it finish — restarting
   `search-api` during rebalance makes it worse.
5. Record the query and fix in the incident channel so it becomes a note.

## Escalation

- Mapping / rebuild issues → #search-oncall
- Data correctness (missing docs) → #data-pipeline with the document id
- Never delete an index manually — write a deletion request in #search-oncall
