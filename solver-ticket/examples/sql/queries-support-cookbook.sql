-- Support query cookbook (orders-db)
-- Every statement starts with a '-- Q:' line phrased the way support asks it.
-- Paste results into the ticket; never UPDATE from this file.

-- Q: orders stuck in pending_payment for more than 5 minutes?
SELECT id, customer_id, amount_cents, created_at, state
FROM orders
WHERE state = 'pending_payment'
  AND created_at < now() - interval '5 minutes'
ORDER BY created_at
LIMIT 100;

-- Q: has this customer been refunded twice? (double-refund check)
SELECT r.order_id,
       count(*)        AS refund_rows,
       sum(r.amount_cents) AS total_cents
FROM refunds r
JOIN orders o ON o.id = r.order_id
WHERE o.customer_id = $1
GROUP BY r.order_id
HAVING count(*) > 1;

-- Q: what payment attempts did this order make?
SELECT attempt_no,
       status,
       gateway_code,
       latency_ms,
       created_at
FROM payment_attempts
WHERE order_id = $1
ORDER BY attempt_no;

-- Q: how many orders failed today by error code?
SELECT error_code,
       count(*) AS n
FROM order_events
WHERE event_type = 'order.failed'
  AND created_at::date = current_date
GROUP BY error_code
ORDER BY n DESC;

-- Q: invoice aging — open money by customer, oldest first
SELECT bc.account_id,
       count(*) FILTER (WHERE i.due_at < now() - interval '30 days') AS over_30d,
       sum(i.total_cents) FILTER (WHERE i.state = 'open')            AS open_cents
FROM invoices i
JOIN billing_customers bc ON bc.id = i.customer_id
WHERE i.state = 'open'
GROUP BY bc.account_id
ORDER BY open_cents DESC
LIMIT 50;

-- Q: is the outbox relay stalled? (no events relayed in 60s)
SELECT max(relayed_at) AS last_relayed,
       now() - max(relayed_at) AS age
FROM outbox_events;
