# Order Service — Architecture

**Owner:** orders squad · **Diagram sources:** draw.io in /orders/architecture · **Updated:** 2026-10-02

## Components

| Component | Tech | Responsibility | Depends on |
|---|---|---|---|
| `orders-api` | Go | REST endpoints, validation | `orders-db`, `ledger-svc` |
| `orders-worker` | Go | async jobs: email, retries | `orders-db`, `queue` |
| `orders-db` | Postgres 16 | orders, line items | — |
| `ledger-svc` | Python | money movement, refunds | `payments-svc` |
| `queue` | Kafka | order events, retries | — |

## Order lifecycle

```mermaid
flowchart LR
    A[POST /orders] --> B[orders-api: validate]
    B --> C[orders-db: INSERT pending]
    C --> D[Kafka: order.created]
    D --> E[ledger-svc: book entry]
    D --> F[orders-worker: send email]
    E -->|failed| G[DLQ: order-dead-letter]
    G --> H[replay tool /orders/replay]
```

State machine: `pending → paid → fulfilled → closed`, with `cancelled` reachable
from `pending` and `paid` (refund required after `paid`).

## Refund flow

```mermaid
sequenceDiagram
    participant C as Customer
    participant O as orders-api
    participant L as ledger-svc
    participant P as payments-svc
    C->>O: POST /orders/{id}/refund
    O->>L: request refund (idempotency-key)
    L->>P: refund(amount_cents)
    P-->>L: refunded
    L-->>O: refund recorded
    O-->>C: 202 Accepted
    Note over L,P: timeout → retry with same idempotency-key, never new key
```

## Data model

```mermaid
erDiagram
    CUSTOMER ||--o{ ORDER : places
    ORDER ||--|{ ORDER_ITEM : contains
    ORDER ||--o{ REFUND : has
    CUSTOMER {
        uuid id PK
        string email
    }
    ORDER {
        bigint id PK
        uuid customer_id FK
        text state
        bigint amount_cents
    }
    ORDER_ITEM {
        bigint id PK
        bigint order_id FK
        string sku
        int quantity
    }
    REFUND {
        bigint id PK
        bigint order_id FK
        bigint amount_cents
        text status
    }
```

## Failure handling

- `orders-api` is stateless — scale horizontally, no sticky sessions.
- `ledger-svc` timeouts are retried 3× with the **same** idempotency key;
  a new key on retry causes double refunds (see postmortem 2026-09-14).
- Kafka `order-dead-letter` topic holds every event that failed 6× — replay
  only after fixing the consumer, and never replay blindly.
- `orders-db` failover: the primary is in `eu-west-1`; failover runbook lives
  in the DB squad docs, not here.
