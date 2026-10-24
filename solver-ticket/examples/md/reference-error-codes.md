# Error Code Catalog

**Scope:** customer-facing codes returned by `orders-api` and `payments-svc`.
Code format is `AREA-NNN`. Unknown codes: search this page first, then ask
#support-eng — do not invent a meaning in a customer reply.

## Orders (ORD-*)

| Code | Meaning | Customer-safe wording | Fix |
|---|---|---|---|
| `ORD-101` | validation failed | "Some order details are missing." | Check required fields in the request |
| `ORD-104` | inventory reservation lost | "An item just sold out." | Refresh cart, offer backorder |
| `ORD-118` | order already fulfilled | "This order was already shipped." | Nothing — link tracking page |
| `ORD-120` | state transition illegal | "We can't cancel this order anymore." | If paid, start a refund instead |

## Payments (PAY-*)

| Code | Meaning | Customer-safe wording | Fix |
|---|---|---|---|
| `PAY-201` | card declined | "Your bank declined the payment." | Ask customer to contact bank |
| `PAY-207` | 3-D Secure abandoned | "Verification wasn't completed." | Ask customer to retry checkout |
| `PAY-213` | expired payment token | "Your saved card needs to be updated." | Re-enter card details; token rotates automatically |
| `PAY-219` | gateway timeout | "Payment is taking longer than usual." | Retry after 60s; check gateway status page |

## Refunds (REF-*)

| Code | Meaning | Customer-safe wording | Fix |
|---|---|---|---|
| `REF-301` | refund not allowed in state | "This order can't be refunded yet." | Wait for `fulfilled`, or escalate |
| `REF-305` | duplicate refund blocked | "The refund is already on its way." | Reassure — idempotency key matched |
| `REF-311` | refund amount exceeds order | "We couldn't process that amount." | Support must approve an override |

## Internal codes (never shown to customers)

- `IDEM-000` idempotency key reused for a different payload — logs in `ledger-svc`.
  If seen in production, page #ledger-oncall immediately (double-spend risk).
- `DLQ-777` event exhausted retries and landed in a dead-letter topic.
