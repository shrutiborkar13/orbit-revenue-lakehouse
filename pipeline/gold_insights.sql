-- Gold: usage leakage, budget vs actual, and one KPI row per month for dashboards and Genie.

-- Usage leakage: for every billing period, the overage the customer owed (usage above the plan allowance,
-- plan as of the bill day) against the overage actually invoiced. Leaked = owed but not on a valid invoice.
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.usage_leakage
COMMENT 'Overage owed vs invoiced per subscription billing period. is_leaked marks revenue never billed.'
AS
WITH price_book AS (
  SELECT * FROM VALUES
    ('starter', 200000, 0.50), ('growth', 1500000, 0.40), ('scale', 8000000, 0.30), ('enterprise', 40000000, 0.20)
    AS t(plan_id, included_api_calls, overage_per_1k_usd)
),
bounds AS (
  SELECT (SELECT min(usage_date) FROM orbit.silver.usage_daily) AS usage_from,
         (SELECT max(rate_date) FROM orbit.silver.fx_rates) AS last_day
),
subs AS (
  SELECT subscription_id, min(customer_id) AS customer_id, min(start_date) AS start_date
  FROM orbit.silver.subscriptions_history WHERE start_date IS NOT NULL GROUP BY subscription_id
),
periods AS (
  SELECT s.subscription_id, s.customer_id, s.start_date, b.usage_from, b.last_day,
         explode(sequence(1, CAST(months_between(b.last_day, s.start_date) AS INT) + 1)) AS n
  FROM subs s CROSS JOIN bounds b
),
bill_days AS (
  SELECT subscription_id, customer_id,
         add_months(start_date, n) AS bill_day,
         add_months(start_date, n - 1) AS usage_start,
         date_sub(add_months(start_date, n), 1) AS usage_end
  FROM periods
  WHERE add_months(start_date, n) <= last_day AND add_months(start_date, n - 1) >= usage_from
),
billed_state AS (
  SELECT d.*, h.plan_id
  FROM bill_days d
  JOIN orbit.silver.subscriptions_history h
    ON h.subscription_id = d.subscription_id
   AND h.__START_AT <= to_timestamp(concat(CAST(d.bill_day AS STRING), ' 23:59:59'))
   AND (h.__END_AT IS NULL OR h.__END_AT > to_timestamp(concat(CAST(d.bill_day AS STRING), ' 23:59:59')))
  WHERE h.status = 'ACTIVE'
),
usage AS (
  SELECT d.subscription_id, d.usage_start, SUM(u.quantity) AS api_calls
  FROM billed_state d
  JOIN orbit.silver.usage_daily u
    ON u.subscription_id = d.subscription_id AND u.metric = 'api_calls'
   AND u.usage_date BETWEEN d.usage_start AND d.usage_end
  GROUP BY d.subscription_id, d.usage_start
),
owed AS (
  SELECT d.*, coalesce(u.api_calls, 0) AS api_calls, p.included_api_calls, p.overage_per_1k_usd,
         CAST(ROUND(greatest(coalesce(u.api_calls, 0) - p.included_api_calls, 0) / 1000 * p.overage_per_1k_usd, 2)
              AS DECIMAL(18,2)) AS owed_overage_usd
  FROM billed_state d
  JOIN price_book p USING (plan_id)
  LEFT JOIN usage u USING (subscription_id, usage_start)
)
SELECT o.subscription_id, o.customer_id, o.bill_day, o.usage_start, o.usage_end, o.plan_id,
       o.api_calls, o.included_api_calls, o.owed_overage_usd,
       coalesce(i.overage_usd, 0) AS invoiced_overage_usd,
       i.invoice_id,
       o.owed_overage_usd > 0.01 AND coalesce(i.overage_usd, 0) = 0 AS is_leaked,
       CASE WHEN o.owed_overage_usd > 0.01 AND coalesce(i.overage_usd, 0) = 0 THEN o.owed_overage_usd ELSE 0 END
         AS leaked_usd
FROM owed o
LEFT JOIN orbit.gold.fct_invoices i
  ON i.subscription_id = o.subscription_id AND i.usage_period_start = o.usage_start;


-- Budget vs actual by month, region and segment: closing MRR and recognized revenue.
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.budget_vs_actual
COMMENT 'Budget vs actual MRR and revenue by month, region and segment, with variance in USD and percent.'
AS
WITH actual_mrr AS (
  SELECT month, region, segment, SUM(mrr_usd) AS actual_mrr_usd
  FROM orbit.gold.fct_mrr_monthly GROUP BY ALL
),
actual_rev AS (
  SELECT r.month, c.region, c.segment, SUM(r.recognized_usd) AS actual_revenue_usd
  FROM orbit.gold.revenue_schedule r
  JOIN orbit.gold.dim_month m ON m.month = r.month
  JOIN orbit.silver.dim_customer c
    ON c.customer_id = r.customer_id
   AND c.__START_AT <= m.as_of_ts AND (c.__END_AT IS NULL OR c.__END_AT > m.as_of_ts)
  GROUP BY ALL
)
SELECT b.month, b.region, b.segment, m.is_partial,
  b.budget_mrr_usd,
  coalesce(a.actual_mrr_usd, 0) AS actual_mrr_usd,
  coalesce(a.actual_mrr_usd, 0) - b.budget_mrr_usd AS mrr_variance_usd,
  ROUND((coalesce(a.actual_mrr_usd, 0) - b.budget_mrr_usd) / b.budget_mrr_usd, 4) AS mrr_variance_pct,
  b.budget_revenue_usd,
  coalesce(r.actual_revenue_usd, 0) AS actual_revenue_usd,
  coalesce(r.actual_revenue_usd, 0) - b.budget_revenue_usd AS revenue_variance_usd,
  ROUND((coalesce(r.actual_revenue_usd, 0) - b.budget_revenue_usd) / b.budget_revenue_usd, 4) AS revenue_variance_pct
FROM orbit.silver.budget b
JOIN orbit.gold.dim_month m ON m.month = b.month
LEFT JOIN actual_mrr a ON a.month = b.month AND a.region = b.region AND a.segment = b.segment
LEFT JOIN actual_rev r ON r.month = b.month AND r.region = b.region AND r.segment = b.segment;


-- One row per month with the headline numbers.
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.kpi_monthly
COMMENT 'Headline finance KPIs per month: MRR, ARR, movements, retention, revenue, deferred revenue, AR, DSO, leakage.'
AS
WITH mrr AS (
  SELECT month, SUM(mrr_usd) AS closing_mrr_usd, COUNT(*) AS paying_customers
  FROM orbit.gold.fct_mrr_monthly GROUP BY month
),
bridge AS (
  SELECT month, SUM(new_mrr) AS new_mrr_usd, SUM(reactivation_mrr) AS reactivation_mrr_usd,
         SUM(expansion_mrr) AS expansion_mrr_usd, SUM(contraction_mrr) AS contraction_mrr_usd,
         SUM(churned_mrr) AS churned_mrr_usd, SUM(new_customers) AS new_customers,
         SUM(churned_customers) AS churned_customers
  FROM orbit.gold.mrr_bridge GROUP BY month
),
ret AS (
  SELECT month, ROUND(SUM(retained_mrr) / SUM(starting_mrr), 4) AS nrr,
         ROUND(SUM(gross_retained_mrr) / SUM(starting_mrr), 4) AS grr
  FROM orbit.gold.retention_monthly GROUP BY month
),
leak AS (
  SELECT trunc(bill_day, 'MM') AS month, COUNT_IF(is_leaked) AS leaked_periods, SUM(leaked_usd) AS leaked_usd
  FROM orbit.gold.usage_leakage GROUP BY 1
)
SELECT m.month, m.is_partial,
  mrr.closing_mrr_usd, mrr.closing_mrr_usd * 12 AS arr_usd, mrr.paying_customers,
  bridge.new_mrr_usd, bridge.reactivation_mrr_usd, bridge.expansion_mrr_usd,
  bridge.contraction_mrr_usd, bridge.churned_mrr_usd, bridge.new_customers, bridge.churned_customers,
  ret.nrr, ret.grr,
  rev.recognized_usd, rev.subscription_revenue_usd, rev.usage_revenue_usd, rev.billed_usd,
  rev.deferred_revenue_usd,
  dso.open_ar_usd, dso.ar_90_plus_usd, dso.dso_days,
  coalesce(leak.leaked_periods, 0) AS leaked_periods, coalesce(leak.leaked_usd, 0) AS leaked_usd
FROM orbit.gold.dim_month m
LEFT JOIN mrr ON mrr.month = m.month
LEFT JOIN bridge ON bridge.month = m.month
LEFT JOIN ret ON ret.month = m.month
LEFT JOIN orbit.gold.revenue_monthly rev ON rev.month = m.month
LEFT JOIN orbit.gold.dso_monthly dso ON dso.month = m.month
LEFT JOIN leak ON leak.month = m.month;
