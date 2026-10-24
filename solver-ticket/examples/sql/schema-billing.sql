-- Billing schema (orders-db)
-- One statement per object. Keep a '-- comment' above each statement:
-- comments are searched verbatim by hybrid search, so name the object and
-- what it is for.

-- Customer billing profile, 1:1 with account
CREATE TABLE billing_customers (
    id uuid PRIMARY KEY,
    account_id uuid NOT NULL UNIQUE,
    vat_number text,
    currency char(3) NOT NULL DEFAULT 'EUR',
    payment_terms_days int NOT NULL DEFAULT 30,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Invoices: one per billing cycle per customer
CREATE TABLE invoices (
    id bigserial PRIMARY KEY,
    customer_id uuid NOT NULL REFERENCES billing_customers (id),
    invoice_number text NOT NULL UNIQUE,
    state text NOT NULL DEFAULT 'draft',  -- draft | open | paid | void
    total_cents bigint NOT NULL,
    issued_at timestamptz,
    due_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT invoices_total_positive CHECK (total_cents >= 0)
);

-- Line items belonging to an invoice
CREATE TABLE invoice_lines (
    id bigserial PRIMARY KEY,
    invoice_id bigint NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
    order_id bigint,
    description text NOT NULL,
    quantity int NOT NULL DEFAULT 1,
    unit_price_cents bigint NOT NULL
);

-- Payments applied against invoices; partial payments allowed
CREATE TABLE payments (
    id bigserial PRIMARY KEY,
    invoice_id bigint NOT NULL REFERENCES invoices (id),
    amount_cents bigint NOT NULL,
    method text NOT NULL,  -- card | sepa | wire
    external_ref text,
    received_at timestamptz NOT NULL DEFAULT now()
);

-- Support: open invoices for one customer, oldest first
CREATE INDEX invoices_customer_state_idx
    ON invoices (customer_id, state, due_at);

-- Support: find a payment by gateway reference
CREATE INDEX payments_external_ref_idx
    ON payments (external_ref)
    WHERE external_ref IS NOT NULL;

-- Partial payments per invoice (aging report and support lookups)
CREATE INDEX invoice_lines_invoice_idx ON invoice_lines (invoice_id);

-- Support: invoices overdue more than 7 days, with amount still open
SELECT i.invoice_number,
       i.state,
       i.due_at,
       i.total_cents - coalesce(sum(p.amount_cents), 0) AS open_cents
FROM invoices i
LEFT JOIN payments p ON p.invoice_id = i.id
WHERE i.state = 'open'
  AND i.due_at < now() - interval '7 days'
GROUP BY i.id, i.invoice_number, i.state, i.due_at, i.total_cents
HAVING i.total_cents - coalesce(sum(p.amount_cents), 0) > 0
ORDER BY i.due_at;
