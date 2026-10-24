# Business Flow — Purchase Order Approval

**Owner:** procurement-ops · **Applies to:** all POs raised in the procurement portal
**Updated:** 2026-10-05 · **System of record:** `procurement-db` (table `purchase_orders`)

## When this flow runs

Any purchase order created in the portal, from €1 to €2M. It covers *who must
sign off and in what order* — not how the vendor is paid (that is the
invoice-payment flow). The portal enforces every gate below; manual DB updates
to `purchase_orders.state` are forbidden.

## Flow

```mermaid
flowchart TD
    subgraph Requester
        A[Create PO draft] --> B{Vendor on vendor master?}
        B -->|no| B1[Reject: PO-411 vendor not onboarded]
        B -->|yes| C{Budget available?}
        C -->|no| C1[Reject: PO-402 budget exceeded]
        C -->|yes| D[Submit for approval]
    end
    subgraph Approvals
        D --> E{Amount?}
        E -->|≤ 5,000| F[Auto-approve]
        E -->|5,001–50,000| G[Department head]
        E -->|50,001–250,000| H[Department head then Finance]
        E -->|> 250,000| I[Head → Finance → CFO]
        G -->|approved| K[Issue PO to vendor]
        H -->|approved| K
        I -->|approved| K
        G -->|rejected| R[Return to requester]
        H -->|rejected| R
        I -->|rejected| R
    end
    subgraph Exceptions
        E -.->|emergency PO| J[Issue now, approve within 48h]
        J --> K
    end
    K --> L[Goods / service received]
    L --> M[Three-way match: PO · receipt · invoice]
    M -->|match| N[Close PO]
    M -->|mismatch| O[Hold invoice, AP investigates]
```

## Stages and who owns them

| Stage | Owner | SLA | Outcome |
|---|---|---|---|
| Draft | Requester | — | Submit or discard |
| Gate checks | Portal (automatic) | instant | `PO-411` / `PO-402` or advance |
| Approval | see thresholds | 2 business days per approver | approved / rejected |
| Issue | Procurement | 1 business day | vendor receives PO |
| Receive | Requester | per delivery | goods receipt booked |
| Three-way match | Accounts payable | 3 business days | close / hold |
| Close | Finance | month-end | archived, immutable |

## Approval thresholds

### ≤ €5,000 — auto-approve

Submitted and issued immediately. Still subject to both gate checks
(vendor onboarding, budget).

### €5,001 – €50,000 — department head

One approver: the requester's department head. Auto-escalates after the 2-day
SLA to the department head's delegate, **not** to a skip-level.

### €50,001 – €250,000 — department head, then Finance

Sequential, never parallel: Finance only sees the PO after the head approves.
Finance checks the budget line and the vendor's risk rating.

### > €250,000 — head → Finance → CFO

Three sequential approvals. A CFO rejection closes the PO permanently;
resubmission requires a new PO number.

## Business rules

1. **Vendor must exist on the vendor master** with status `active` — otherwise
   `PO-411`. Onboarding lives in the vendor flow, not here.
2. **Budget is checked twice**: at submission (soft reservation) and at issue
   (hard reservation). Failure at issue = `PO-402`.
3. **No PO splitting.** Two POs to the same vendor on the same day, each under
   a threshold, are auto-flagged `PO-433 possible threshold splitting` for
   Finance review.
4. **Delegation:** an approver on leave sets a delegate in the portal; the
   delegate approves under the original approver's threshold, never higher.
5. **Emergency POs** may be issued by procurement-ops immediately, but must
   complete all approvals within 48 hours or the PO flips to `expired` and
   goods must be returned or re-issued.

## States

| `state` | Means | Next states |
|---|---|---|
| `draft` | editable by requester | `pending_approval`, `cancelled` |
| `pending_approval` | with an approver, SLA running | `approved`, `rejected` |
| `approved` | all gates passed, not yet sent | `issued` |
| `issued` | vendor has the PO | `received`, `cancelled` |
| `received` | goods receipt booked | `closed`, `hold` |
| `hold` | three-way mismatch, AP investigating | `closed`, `cancelled` |
| `rejected` / `cancelled` / `expired` / `closed` | terminal | — |

## Checking where a PO is stuck

```sql
SELECT po_number,
       state,
       amount_cents,
       approver_role,
       updated_at,
       now() - updated_at AS waiting_for
FROM purchase_orders
WHERE state = 'pending_approval'
  AND updated_at < now() - interval '2 days'
ORDER BY amount_cents DESC
LIMIT 50;
```

## Related flows

- **Vendor onboarding** (gates `PO-411`) — vendor-ops docs, not here.
- **Invoice payment** (three-way match, `hold` state) — AP docs.
- **Budget reservation** — finance-systems docs.
