-- Datasets for the "Orbit Revenue" dashboard. In the dashboard's Data tab, create one dataset per block:
-- name it as the block's name and paste the SQL below the name line. Widgets read from these datasets.
-- "latest_" datasets use the latest complete month, never the partial current month.

-- ============================== Page 1: Executive ==============================

-- name: latest_kpis
-- title: Headline numbers for the latest complete month, with the month before for comparison
WITH k AS (
  SELECT *, lag(closing_mrr_usd) OVER (ORDER BY month) AS prior_mrr_usd,
         lag(arr_usd) OVER (ORDER BY month) AS prior_arr_usd
  FROM orbit.gold.kpi_monthly
  WHERE NOT is_partial
)
SELECT month, closing_mrr_usd, prior_mrr_usd, arr_usd, prior_arr_usd, paying_customers,
       nrr, grr, dso_days, recognized_usd, deferred_revenue_usd, ar_90_plus_usd, leaked_usd
FROM k
WHERE month = (SELECT max(month) FROM orbit.gold.kpi_monthly WHERE NOT is_partial);

-- name: mrr_trend
-- title: MRR and ARR at every month end (the last month is partial)
SELECT month, closing_mrr_usd, arr_usd, paying_customers, nrr, grr,
       CASE WHEN is_partial THEN 'Month to date' ELSE 'Month end' END AS point
FROM orbit.gold.kpi_monthly
ORDER BY month;

-- name: latest_arr_by_region
-- title: ARR by region and segment at the latest complete month end
SELECT f.region, f.segment, SUM(f.mrr_usd) * 12 AS arr_usd, COUNT(*) AS customers
FROM orbit.gold.fct_mrr_monthly f
WHERE f.month = (SELECT max(month) FROM orbit.gold.dim_month WHERE NOT is_partial)
GROUP BY f.region, f.segment;

-- ============================== Page 2: MRR bridge ==============================

-- name: bridge_steps
-- title: MRR bridge, one row per month, region, segment and step (for the waterfall)
SELECT s.month, s.region, s.segment, s.step_order, s.step,
       concat(s.step_order, '. ', s.step) AS step_label,      -- sorts in bridge order on a chart axis
       s.amount_usd, m.is_partial
FROM orbit.gold.mrr_bridge_steps s
JOIN orbit.gold.dim_month m ON m.month = s.month;

-- name: bridge_monthly
-- title: MRR bridge per month, region and segment, as a table
SELECT b.month, b.region, b.segment, b.opening_mrr, b.new_mrr, b.reactivation_mrr, b.expansion_mrr,
       b.contraction_mrr, b.churned_mrr, b.closing_mrr, b.new_customers, b.churned_customers, m.is_partial
FROM orbit.gold.mrr_bridge b
JOIN orbit.gold.dim_month m ON m.month = b.month;

-- ============================== Page 3: Budget vs actual ==============================

-- name: budget_vs_actual_monthly
-- title: Revenue and closing MRR against budget, by month, region and segment
SELECT month, region, segment, is_partial,
       budget_revenue_usd, actual_revenue_usd, revenue_variance_usd, revenue_variance_pct,
       budget_mrr_usd, actual_mrr_usd, mrr_variance_usd, mrr_variance_pct
FROM orbit.gold.budget_vs_actual;

-- name: latest_biggest_variances
-- title: Region and segment cells furthest from revenue budget in the latest complete month
SELECT region, segment, budget_revenue_usd, actual_revenue_usd, revenue_variance_usd, revenue_variance_pct,
       mrr_variance_usd, mrr_variance_pct
FROM orbit.gold.budget_vs_actual
WHERE month = (SELECT max(month) FROM orbit.gold.dim_month WHERE NOT is_partial) AND NOT is_partial
ORDER BY abs(revenue_variance_usd) DESC;

-- ============================== Page 4: Cash and risk ==============================

-- name: ar_aging_today
-- title: Open receivables by aging bucket at the latest landed day
SELECT a.aging_bucket,
       CASE a.aging_bucket WHEN 'current' THEN 1 WHEN '1-30' THEN 2 WHEN '31-60' THEN 3
                           WHEN '61-90' THEN 4 ELSE 5 END AS bucket_order,
       SUM(a.open_ar_usd) AS open_ar_usd, COUNT(*) AS invoices
FROM orbit.gold.ar_aging a
WHERE a.month = (SELECT max(month) FROM orbit.gold.dim_month)
GROUP BY a.aging_bucket;

-- name: dso_trend
-- title: DSO and open AR by complete month
SELECT d.month, d.dso_days, d.open_ar_usd, d.ar_90_plus_usd
FROM orbit.gold.dso_monthly d
JOIN orbit.gold.dim_month m ON m.month = d.month
WHERE NOT m.is_partial
ORDER BY d.month;

-- name: leakage_by_customer
-- title: Customers with the most overage owed but never invoiced
SELECT l.customer_id, c.company_name, c.region, c.segment,
       COUNT_IF(l.is_leaked) AS leaked_periods, SUM(l.leaked_usd) AS leaked_usd,
       max(CASE WHEN l.is_leaked THEN l.bill_day END) AS last_leaked_bill_day
FROM orbit.gold.usage_leakage l
LEFT JOIN orbit.silver.dim_customer c ON c.customer_id = l.customer_id AND c.__END_AT IS NULL
GROUP BY l.customer_id, c.company_name, c.region, c.segment
HAVING SUM(l.leaked_usd) > 0
ORDER BY leaked_usd DESC;

-- name: leakage_monthly
-- title: Leaked overage by bill month
SELECT trunc(bill_day, 'MM') AS month, COUNT_IF(is_leaked) AS leaked_periods, SUM(leaked_usd) AS leaked_usd,
       SUM(invoiced_overage_usd) AS invoiced_overage_usd
FROM orbit.gold.usage_leakage
GROUP BY 1
ORDER BY 1;

-- name: renewals_next_90_days
-- title: Contracts ending in the next 90 days, largest MRR first
SELECT contract_id, customer_id, company_name, region, segment, plan_id, end_date, days_to_renewal,
       auto_renew, current_mrr_usd, ar_90_plus_usd
FROM orbit.gold.renewals_due
ORDER BY current_mrr_usd DESC;
