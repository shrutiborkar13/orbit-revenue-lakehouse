-- Gold: cash. Accounts receivable aging at each month end, DSO, and payments that match no invoice.

-- Open receivables per invoice at each month's as-of date: total minus payments received by then.
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.ar_aging
COMMENT 'Open AR per invoice at each month end, in USD at the invoice FX rate, with days past due and bucket.'
AS
WITH snap AS (
  SELECT m.month, m.as_of_date, i.invoice_id, i.customer_id, i.due_date, i.fx_rate, i.total_amount,
         coalesce(SUM(p.amount), 0) AS paid_amount
  FROM orbit.gold.dim_month m
  JOIN orbit.gold.fct_invoices i ON i.invoice_date <= m.as_of_date
  LEFT JOIN orbit.silver.payments p ON p.invoice_id = i.invoice_id AND p.payment_date <= m.as_of_date
  GROUP BY m.month, m.as_of_date, i.invoice_id, i.customer_id, i.due_date, i.fx_rate, i.total_amount
)
SELECT month, as_of_date, invoice_id, customer_id, due_date,
       CAST(greatest(total_amount - paid_amount, 0) * fx_rate AS DECIMAL(18,2)) AS open_ar_usd,
       datediff(as_of_date, due_date) AS days_past_due,
       CASE WHEN datediff(as_of_date, due_date) <= 0 THEN 'current'
            WHEN datediff(as_of_date, due_date) <= 30 THEN '1-30'
            WHEN datediff(as_of_date, due_date) <= 60 THEN '31-60'
            WHEN datediff(as_of_date, due_date) <= 90 THEN '61-90'
            ELSE '90+' END AS aging_bucket
FROM snap
WHERE total_amount - paid_amount > 0;


-- DSO: month-end open AR divided by the month's recognized revenue, times days in the month.
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.dso_monthly
COMMENT 'Open AR, AR over 90 days, recognized revenue and DSO per month.'
AS
SELECT m.month,
       coalesce(ar.open_ar_usd, 0) AS open_ar_usd,
       coalesce(ar.ar_90_plus_usd, 0) AS ar_90_plus_usd,
       r.recognized_usd,
       ROUND(coalesce(ar.open_ar_usd, 0) / nullif(r.recognized_usd, 0) * m.days_in_month, 1) AS dso_days
FROM orbit.gold.dim_month m
LEFT JOIN (
  SELECT month, SUM(open_ar_usd) AS open_ar_usd,
         SUM(CASE WHEN aging_bucket = '90+' THEN open_ar_usd ELSE 0 END) AS ar_90_plus_usd
  FROM orbit.gold.ar_aging GROUP BY month
) ar ON ar.month = m.month
LEFT JOIN orbit.gold.revenue_monthly r ON r.month = m.month;


-- Payments that cannot be applied to a valid invoice (unknown invoice, or an invoice quarantined in silver).
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.unapplied_payments
COMMENT 'Payments whose invoice is not a valid invoice in silver. cash to investigate.'
AS
SELECT p.payment_id, p.invoice_id, p.customer_id, p.payment_date, p.currency, p.amount, p.method
FROM orbit.silver.payments p
LEFT ANTI JOIN orbit.gold.fct_invoices i ON i.invoice_id = p.invoice_id;
