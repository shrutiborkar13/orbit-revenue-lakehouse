-- Gold: revenue recognition. Invoices converted to USD at the invoice date's FX rate; subscription charges
-- recognized evenly per day over the service period, usage overage evenly over the usage period.

-- Valid, non-void invoices with their USD rate.
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.fct_invoices
COMMENT 'Non-void invoices with USD amounts at the invoice date FX rate.'
AS
SELECT i.invoice_id, i.customer_id, i.subscription_id, i.invoice_date, i.due_date,
       i.period_start, i.period_end, i.usage_period_start, i.usage_period_end, i.billing_frequency,
       i.currency, i.status, f.usd_per_unit AS fx_rate,
       i.subscription_amount, i.overage_amount, i.total_amount,
       CAST(i.subscription_amount * f.usd_per_unit AS DECIMAL(18,2)) AS subscription_usd,
       CAST(i.overage_amount * f.usd_per_unit AS DECIMAL(18,2)) AS overage_usd,
       CAST(i.total_amount * f.usd_per_unit AS DECIMAL(18,2)) AS total_usd
FROM orbit.silver.invoices i
JOIN orbit.silver.fx_rates f ON f.rate_date = i.invoice_date AND f.currency = i.currency
WHERE i.status <> 'VOID';


-- Revenue schedule: how much of each invoice is recognized in each calendar month.
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.revenue_schedule
COMMENT 'Recognized revenue per invoice, line type (subscription or usage) and month, in USD.'
AS
WITH lines AS (
  SELECT invoice_id, customer_id, subscription_id, invoice_date, 'subscription' AS line_type,
         subscription_amount * fx_rate AS amount_usd, period_start AS svc_start, period_end AS svc_end
  FROM orbit.gold.fct_invoices
  WHERE period_start IS NOT NULL AND subscription_amount > 0
  UNION ALL
  SELECT invoice_id, customer_id, subscription_id, invoice_date, 'usage',
         overage_amount * fx_rate, usage_period_start, usage_period_end
  FROM orbit.gold.fct_invoices
  WHERE usage_period_start IS NOT NULL AND overage_amount > 0
),
days AS (
  SELECT l.*, d AS service_date, datediff(l.svc_end, l.svc_start) + 1 AS n_days
  FROM lines l
  LATERAL VIEW explode(sequence(l.svc_start, l.svc_end)) AS d
)
SELECT invoice_id, customer_id, subscription_id, invoice_date, line_type,
       trunc(service_date, 'MM') AS month,
       CAST(SUM(amount_usd / n_days) AS DECIMAL(18,2)) AS recognized_usd
FROM days
GROUP BY ALL;


-- Monthly revenue summary: recognized (subscription and usage), billed, and deferred revenue at month end.
-- Deferred = billed to date - recognized to date, over invoices issued by the month's as-of date.
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.revenue_monthly
COMMENT 'Recognized, billed and deferred revenue per month in USD.'
AS
WITH rec AS (
  SELECT month,
         SUM(recognized_usd) AS recognized_usd,
         SUM(CASE WHEN line_type = 'subscription' THEN recognized_usd ELSE 0 END) AS subscription_revenue_usd,
         SUM(CASE WHEN line_type = 'usage' THEN recognized_usd ELSE 0 END) AS usage_revenue_usd
  FROM orbit.gold.revenue_schedule GROUP BY month
),
billed AS (
  SELECT trunc(invoice_date, 'MM') AS month, SUM(total_usd) AS billed_usd, COUNT(*) AS invoices
  FROM orbit.gold.fct_invoices GROUP BY 1
),
cum_billed AS (
  SELECT m.month, SUM(i.total_usd) AS billed_to_date
  FROM orbit.gold.dim_month m JOIN orbit.gold.fct_invoices i ON i.invoice_date <= m.as_of_date
  GROUP BY m.month
),
cum_rec AS (
  SELECT m.month, SUM(r.recognized_usd) AS recognized_to_date
  FROM orbit.gold.dim_month m
  JOIN orbit.gold.revenue_schedule r ON r.month <= m.month AND r.invoice_date <= m.as_of_date
  GROUP BY m.month
)
SELECT m.month, m.is_partial,
       coalesce(rec.recognized_usd, 0) AS recognized_usd,
       coalesce(rec.subscription_revenue_usd, 0) AS subscription_revenue_usd,
       coalesce(rec.usage_revenue_usd, 0) AS usage_revenue_usd,
       coalesce(billed.billed_usd, 0) AS billed_usd,
       coalesce(billed.invoices, 0) AS invoices,
       coalesce(cb.billed_to_date, 0) - coalesce(cr.recognized_to_date, 0) AS deferred_revenue_usd
FROM orbit.gold.dim_month m
LEFT JOIN rec ON rec.month = m.month
LEFT JOIN billed ON billed.month = m.month
LEFT JOIN cum_billed cb ON cb.month = m.month
LEFT JOIN cum_rec cr ON cr.month = m.month;
