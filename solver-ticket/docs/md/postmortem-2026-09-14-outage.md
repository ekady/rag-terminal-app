# Postmortem — 2026-09-14 double refunds

**Severity:** SEV-1 · **Duration:** 47 min · **Impact:** 214 customers refunded twice
**Authors:** ledger-squad · **Status:** action items tracked in LED-1900..1906

## Summary

A retry storm against `ledger-svc` created duplicate refunds for 214 orders
(total €18,412 recovered within 24h). Root cause: a timeout path generated a
**new** idempotency key on every retry instead of reusing the original key.

## Timeline (UTC)

| Time | Event |
|---|---|
| 14:02 | `payments-svc` p99 latency rises to 9s (upstream incident) |
| 14:04 | `ledger-svc` starts timing out at 5s, retries with fresh keys |
| 14:07 | First duplicate refund alert (`refund.dup_detected`) |
| 14:11 | On-call pages, assumes `payments-svc` bug, escalates |
| 14:26 | Duplicate count reaches 214, refunds paused via feature flag |
| 14:38 | Root cause identified in `ledger/retry.py:48` |
| 14:49 | Patch deployed, flag removed, retry storm over |

## Root cause

`ledger/retry.py` called `new_idempotency_key()` inside the retry loop.
The contract with `payments-svc` is: same key ⇒ deduplicated, new key ⇒ new
money movement. Under normal latency the retry never fired, so the bug sat in
production for 7 months.

Contributing factors:

1. No integration test covering the timeout path (only the happy path).
2. `refund.dup_detected` was a warning-level log, not a page — 4 minutes lost.
3. The runbook said "escalate to payments-svc first" — wrong direction; cost 15 min.

## Fix shipped

```python
# ledger/retry.py — key computed ONCE, outside the loop
key = new_idempotency_key()
for attempt in range(3):
    try:
        return payments.refund(order_id, amount, idempotency_key=key)
    except Timeout:
        sleep(backoff(attempt))
```

SQL used to find the affected customers:

```sql
SELECT order_id, count(*) AS refund_rows, sum(amount_cents) AS total_cents
FROM refunds
WHERE created_at BETWEEN '2026-09-14 14:00+00' AND '2026-09-14 15:00+00'
GROUP BY order_id
HAVING count(*) > 1
ORDER BY total_cents DESC;
```

## What went right

- Refund pause flag worked within seconds of being flipped.
- Customer support had the affected list 12 minutes after the fix.

## Action items

1. **LED-1900** Move key generation outside the retry loop (done 2026-09-14).
2. **LED-1901** Contract test: timeout + retry must reuse idempotency key.
3. **LED-1902** Page on `refund.dup_detected` instead of logging a warning.
4. **LED-1903** Rewrite escalation section: check `ledger-svc` logs first.
5. **LED-1904** Metrics: idempotency-key reuse ratio gauge.
