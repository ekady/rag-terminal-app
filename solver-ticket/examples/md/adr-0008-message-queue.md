# ADR-0008: Use Kafka for order events instead of Postgres LISTEN/NOTIFY

**Status:** Accepted · **Date:** 2026-04-18 · **Deciders:** orders-squad, platform
**Supersedes:** ADR-0003 (Postgres triggers for fan-out)

## Context

`orders-api` fans out side effects (email, ledger booking, analytics) from
Postgres triggers + `LISTEN/NOTIFY`. At ~40 orders/min this worked. At
3,000 orders/min during the 2026 spring sale we saw: notifications dropped on
connection resets, no replay capability, and trigger latency added to the
checkout write path.

Requirements:

1. Side effects must not run inside the order transaction.
2. Failed events must be replayable, not lost.
3. Consumers must be independently deployable and scalable.
4. Ops team already runs Kafka for clickstream.

## Decision

Emit `order.*` events to Kafka topic `orders.v1` via the transactional outbox
pattern (event row written in the same transaction as the order, relayed by
`outbox-relay` every 200 ms). `LISTEN/NOTIFY` and triggers are removed.

Topic key = `order_id` (preserves per-order ordering). Partitions = 12.
Retention 7 days; `order-dead-letter` for events failing 6×.

## Consequences

**Good**

- Checkout write path no longer waits on consumers; p99 write time dropped 38 ms → 11 ms.
- Replay tool (`/orders/replay`) and DLQ give us an audit path.
- Consumers scale on lag, not on the API.

**Bad / accepted risk**

- Eventual consistency: dashboards may lag 1–5 s (documented in the FAQ).
- We now operate two stateful systems (Postgres + Kafka); outbox relay is a new
  failure mode — if it stalls, orders exist but events don't (`outbox_age` alert).
- Ordering is per-order only; cross-order ordering is not guaranteed and must
  never be assumed.

## Follow-ups

- ADR-0011 will revisit partition count once per-key skew is measured.
- `outbox-relay` lag alert ships with platform monitoring v4.
