# Data Pipeline — FAQ

**Owner:** data-platform · **Last reviewed:** 2026-10-06

## Q: Why is my dashboard showing yesterday's data?

The hourly dbt run for `mart_*` tables starts at 00:10 UTC and takes ~35 min.
If the dashboard is stale before 00:45 UTC, check the `pipeline_runs` table —
a `failed` row means the job died; a missing row means the scheduler did not
fire. Re-run from Airflow (`dag: mart_refresh`), not by hand.

## Q: How do I backfill a date range?

Use the backfill flag, never a manual INSERT:

```sql
SELECT dag_id, state, run_id
FROM pipeline_runs
WHERE dag_id = 'events_daily'
  AND logical_date::date BETWEEN '2026-10-01' AND '2026-10-07'
ORDER BY logical_date;
```

Then trigger `events_daily` with `{"backfill_from": "2026-10-01", "backfill_to": "2026-10-07"}`
in the Airflow REST API. Backfills are idempotent — the table is partitioned by
day and rows are replaced.

## Q: Where does event data come from?

Kafka topic `events.raw` → `ingest-worker` (Debezium for DB sources) →
`lake.raw_events` (Parquet, S3) → dbt models in `analytics`. Retention:
raw 90 days, `mart_*` tables forever.

## Q: A column I need is missing from the marts

Column promotion takes one PR: add it to the staging model in
`analytics/models/staging/`, add a test, merge. The mart rebuilds hourly.
Do NOT query `lake.raw_events` directly from a dashboard — it has no SLA and
no contract tests.

## Q: What does error PIPE-217 mean?

`PIPE-217 schema drift rejected` — the producer sent a field the schema registry
version does not allow. The event lands in the `dlq_schema` topic. Fix = register
a new schema version (backward compatible), then replay from `dlq_schema`.
Contact #data-platform before replaying more than 1000 events.

## Q: Who can I ping?

- Airflow / dbt failures → #data-platform on-call (rotation in PagerDuty)
- Kafka lag → #streaming-eng
- Wrong numbers in a dashboard → open a ticket with the dashboard URL and the
  query you expected; do not edit marts directly.
