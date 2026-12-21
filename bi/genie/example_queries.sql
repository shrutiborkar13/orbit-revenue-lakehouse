-- Example questions for the "Ask Orbit Finance" Genie space. In the space: Instructions > SQL Queries >
-- Add, paste the title as the question and the SQL as the answer. Genie learns the joins and filters from these.
-- "Last month" always means the latest complete month.

-- name: arr_last_month
-- title: What was ARR at the end of last month?
SELECT month, arr_usd, closing_mrr_usd, paying_customers
FROM orbit.gold.kpi_monthly
WHERE month = (SELECT max(month) FROM orbit.gold.kpi_monthly WHERE NOT is_partial);

-- name: bridge_last_month
-- title: Show the MRR bridge for last month?
SELECT step, SUM(amount_usd) AS amount_usd
FROM orbit.gold.mrr_bridge_steps
WHERE month = (SELECT max(month) FROM orbit.gold.dim_month WHERE NOT is_partial)
GROUP BY step, step_order
ORDER BY step_order;

-- name: nrr_enterprise
-- title: What was NRR for Enterprise customers last month?
SELECT month, segment, nrr, grr, starting_mrr, retained_mrr, starting_customers, retained_customers
FROM orbit.gold.retention_monthly
WHERE segment = 'Enterprise'
  AND month = (SELECT max(month) FROM orbit.gold.dim_month WHERE NOT is_partial);

-- name: top_ar_90_plus
-- title: Which 10 customers have the most AR over 90 days?
SELECT a.customer_id, c.company_name, c.region, c.segment,
       SUM(a.open_ar_usd) AS ar_90_plus_usd, COUNT(*) AS invoices
FROM orbit.gold.ar_aging a
LEFT JOIN orbit.silver.dim_customer c ON c.customer_id = a.customer_id AND c.__END_AT IS NULL
WHERE a.month = (SELECT max(month) FROM orbit.gold.dim_month) AND a.aging_bucket = '90+'
GROUP BY a.customer_id, c.company_name, c.region, c.segment
ORDER BY ar_90_plus_usd DESC
LIMIT 10;

-- name: region_budget_miss
-- title: Which region missed its revenue budget by the most last month?
SELECT region, SUM(budget_revenue_usd) AS budget_revenue_usd, SUM(actual_revenue_usd) AS actual_revenue_usd,
       SUM(revenue_variance_usd) AS revenue_variance_usd,
       ROUND(SUM(revenue_variance_usd) / SUM(budget_revenue_usd), 4) AS revenue_variance_pct
FROM orbit.gold.budget_vs_actual
WHERE month = (SELECT max(month) FROM orbit.gold.dim_month WHERE NOT is_partial)
GROUP BY region
ORDER BY revenue_variance_usd ASC;

-- name: leakage_this_year
-- title: How much overage revenue leaked this year because it was never invoiced?
SELECT COUNT_IF(is_leaked) AS leaked_periods, SUM(leaked_usd) AS leaked_usd,
       COUNT(DISTINCT CASE WHEN is_leaked THEN customer_id END) AS customers
FROM orbit.gold.usage_leakage
WHERE year(bill_day) = (SELECT year(max(month)) FROM orbit.gold.dim_month);

-- name: renewals_most_mrr
-- title: Which renewals in the next 90 days carry the most MRR?
SELECT company_name, region, segment, plan_id, end_date, days_to_renewal, auto_renew, current_mrr_usd,
       ar_90_plus_usd
FROM orbit.gold.renewals_due
ORDER BY current_mrr_usd DESC
LIMIT 10;

-- name: dso_last_six_months
-- title: How has DSO moved over the last six complete months?
SELECT d.month, d.dso_days, d.open_ar_usd, d.recognized_usd
FROM orbit.gold.dso_monthly d
JOIN orbit.gold.dim_month m ON m.month = d.month
WHERE NOT m.is_partial
  AND d.month > add_months((SELECT max(month) FROM orbit.gold.dim_month WHERE NOT is_partial), -6)
ORDER BY d.month;

-- name: deferred_revenue_now
-- title: How much deferred revenue do we have right now?
SELECT month, is_partial, deferred_revenue_usd
FROM orbit.gold.revenue_monthly
WHERE month = (SELECT max(month) FROM orbit.gold.dim_month);

-- name: churned_last_month
-- title: Which customers churned last month and how much MRR did we lose?
WITH lm AS (SELECT max(month) AS m FROM orbit.gold.dim_month WHERE NOT is_partial)
SELECT p.customer_id, p.company_name, p.region, p.segment, p.mrr_usd AS lost_mrr_usd
FROM orbit.gold.fct_mrr_monthly p
CROSS JOIN lm
LEFT JOIN orbit.gold.fct_mrr_monthly c ON c.customer_id = p.customer_id AND c.month = lm.m AND c.mrr_usd > 0
WHERE p.month = add_months(lm.m, -1) AND p.mrr_usd > 0 AND c.customer_id IS NULL
ORDER BY lost_mrr_usd DESC;
