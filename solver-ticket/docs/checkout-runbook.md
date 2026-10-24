# Checkout Runbook

Service owner: checkout squad
On-call channel: #checkout-oncall

## Architecture

The checkout flow is synchronous. If the payment gateway degrades, the cart
page shows a spinner and the order is never created.

```mermaid
flowchart TD
    A[Cart page] --> B[POST /checkout]
    B --> C{Inventory check}
    C -->|ok| D[payments-svc: authorize]
    C -->|out of stock| E[409 Conflict]
    D -->|200| F[Create order row]
    D -->|timeout| G[Retry ×2 then 504]
    F --> H[Send confirmation email]
    G --> H
```

## Error codes

### E-4102 — expired payment token

`E-4102` is returned by `payments-svc` when the stored payment token is older
than 30 days. It is NOT a card decline.

Fix: rotate the token in Vault, then re-run checkout. If the customer sees
this on every attempt, their saved card token must be re-created.

### E-4107 — gateway timeout

`E-4107` means the upstream gateway did not answer within 8s. Check the
gateway status page before touching anything.

## SQL

Orders stuck in `authorizing` for more than 5 minutes usually mean the
retry worker died:

```sql
SELECT id, customer_id, amount_cents, created_at, state
FROM orders
WHERE state = 'authorizing'
  AND created_at < now() - interval '5 minutes'
ORDER BY created_at
LIMIT 100;
```

To requeue them:

```sql
UPDATE orders
SET state = 'pending_payment', updated_at = now()
WHERE state = 'authorizing'
  AND created_at < now() - interval '5 minutes';
```

## Escalation

- Payment data issues → #payments-oncall, never post card data in chat.
- Inventory mismatches → #warehouse-eng with the order id.
