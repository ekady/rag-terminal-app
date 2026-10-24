-- payments-svc core schema (read-only replica, refreshed hourly)

CREATE TABLE payment_tokens (
    id uuid PRIMARY KEY,
    customer_id uuid NOT NULL,
    token_hash text NOT NULL,
    issued_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz
);

CREATE INDEX payment_tokens_customer_idx ON payment_tokens (customer_id)
    WHERE revoked_at IS NULL;

CREATE TABLE authorizations (
    id bigserial PRIMARY KEY,
    token_id uuid NOT NULL REFERENCES payment_tokens (id),
    amount_cents bigint NOT NULL CHECK (amount_cents > 0),
    currency char(3) NOT NULL DEFAULT 'USD',
    status text NOT NULL,
    gateway_code text,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX authorizations_token_created_idx
    ON authorizations (token_id, created_at DESC);

-- used by the checkout health dashboard
SELECT status, count(*)
FROM authorizations
WHERE created_at > now() - interval '1 hour'
GROUP BY status;
