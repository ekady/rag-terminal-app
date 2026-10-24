# Changelog

**Repo:** orders-service · **Format:** date + version, newest first.
Notes are written for support and on-call, not for marketing.

## 2026-10-09 — v2.14.0

- Refunds now accept an `idempotency-key` header on `POST /orders/{id}/refund`.
  Duplicate keys return the original refund instead of `REF-305`.
- Dashboard query for stuck orders moved to the support cookbook
  (`queries-support-cookbook.sql`).
- **Breaking:** `GET /orders?status=` renamed to `GET /orders?state=`.

## 2026-09-27 — v2.13.2

- Hotfix: `orders-worker` no longer sends confirmation email twice when Kafka
  delivers a redelivered `order.created` event.
- Fixed timezone off-by-one in the daily revenue export (00:00–01:00 UTC window).

## 2026-09-20 — v2.13.1

- Adds `PAY-219` gateway-timeout response instead of a generic 500 when
  `payments-svc` exceeds its 8s budget.
- Retry budget lowered from 5 to 3 attempts.

## 2026-09-14 — v2.13.0

- **Incident follow-up (postmortem 2026-09-14):** idempotency key is now
  computed once per refund, outside the retry loop. Contract test added.
- `refund.dup_detected` upgraded from log line to page.

## 2026-08-30 — v2.12.0

- Order state machine: `paid → fulfilled` now requires the fulfillment
  provider's webhook; manual state flips removed from admin UI.
- Admin UI: bulk cancel removed (was `ORD-120` generator).
