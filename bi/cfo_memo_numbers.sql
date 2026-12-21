-- Numbers for the one-page CFO memo. Run each block in the SQL editor and paste the results back; the memo
-- quotes these and nothing else. Every block uses complete months only, except the reconciliation status.

-- name: latest_memo_kpis
-- title: The latest complete month, the month before, and the same month a year earlier
WITH lm AS (SELECT max(month) AS m FROM orbit.gold.kpi_monthly WHERE NOT is_partial)
SELECT k.month, k.closing_mrr_usd, k.arr_usd, k.paying_customers, k.nrr, k.grr, k.recognized_usd,
       k.subscription_revenue_usd, k.usage_revenue_usd, k.billed_usd, k.deferred_revenue_usd,
       k.open_ar_usd, k.ar_90_plus_usd, k.dso_days, k.leaked_usd
FROM orbit.gold.kpi_monthly k CROSS JOIN lm
WHERE k.month IN (lm.m, add_months(lm.m, -1), add_months(lm.m, -12))
ORDER BY k.month;

-- name: latest_memo_bridge_ytd
-- title: MRR movements from January to the latest complete month
WITH lm AS (SELECT max(month) AS m FROM orbit.gold.kpi_monthly WHERE NOT is_partial)
SELECT SUM(new_mrr_usd) AS new_mrr, SUM(reactivation_mrr_usd) AS reactivation_mrr,
       SUM(expansion_mrr_usd) AS expansion_mrr, SUM(contraction_mrr_usd) AS contraction_mrr,
       SUM(churned_mrr_usd) AS churned_mrr, SUM(new_customers) AS new_customers,
       SUM(churned_customers) AS churned_customers,
       min_by(closing_mrr_usd - new_mrr_usd - reactivation_mrr_usd - expansion_mrr_usd
              + contraction_mrr_usd + churned_mrr_usd, month) AS opening_mrr_jan,
       max_by(closing_mrr_usd, month) AS closing_mrr_latest
FROM orbit.gold.kpi_monthly k CROSS JOIN lm
WHERE NOT k.is_partial AND year(k.month) = year(lm.m) AND k.month <= lm.m;

-- name: latest_memo_budget_by_region
-- title: Revenue and closing MRR against budget by region, latest complete month and year to date
WITH lm AS (SELECT max(month) AS m FROM orbit.gold.dim_month WHERE NOT is_partial)
SELECT b.region,
       SUM(CASE WHEN b.month = lm.m THEN b.actual_revenue_usd END) AS revenue_month,
       SUM(CASE WHEN b.month = lm.m THEN b.revenue_variance_usd END) AS revenue_variance_month,
       SUM(CASE WHEN b.month = lm.m THEN b.mrr_variance_usd END) AS mrr_variance_month,
       SUM(b.actual_revenue_usd) AS revenue_ytd,
       SUM(b.budget_revenue_usd) AS budget_revenue_ytd,
       SUM(b.revenue_variance_usd) AS revenue_variance_ytd,
       ROUND(SUM(b.revenue_variance_usd) / SUM(b.budget_revenue_usd), 4) AS revenue_variance_pct_ytd
FROM orbit.gold.budget_vs_actual b CROSS JOIN lm
WHERE NOT b.is_partial AND year(b.month) = year(lm.m) AND b.month <= lm.m
GROUP BY b.region
ORDER BY b.region;

-- name: memo_leakage
-- title: Overage never invoiced, all history and the current year, and the largest single customer
WITH y AS (SELECT year(max(month)) AS yr FROM orbit.gold.dim_month),
per_customer AS (
  SELECT customer_id, SUM(leaked_usd) AS leaked_usd FROM orbit.gold.usage_leakage GROUP BY customer_id
)
SELECT SUM(l.leaked_usd) AS leaked_usd_all,
       SUM(CASE WHEN year(l.bill_day) = y.yr THEN l.leaked_usd ELSE 0 END) AS leaked_usd_this_year,
       COUNT_IF(l.is_leaked) AS leaked_periods_all,
       COUNT(DISTINCT CASE WHEN l.is_leaked THEN l.customer_id END) AS customers_affected,
       SUM(l.invoiced_overage_usd) AS invoiced_overage_usd_all,
       (SELECT max(leaked_usd) FROM per_customer) AS largest_customer_leak_usd
FROM orbit.gold.usage_leakage l CROSS JOIN y;

-- name: memo_cash_risk
-- title: Receivables over 90 days today, and payments matching no valid invoice by currency
SELECT 'ar_90_plus_today' AS item, CAST(NULL AS STRING) AS currency, SUM(open_ar_usd) AS amount, COUNT(*) AS n
FROM orbit.gold.ar_aging
WHERE month = (SELECT max(month) FROM orbit.gold.dim_month) AND aging_bucket = '90+'
UNION ALL
SELECT 'unapplied_payments', currency, SUM(amount), COUNT(*)
FROM orbit.gold.unapplied_payments
GROUP BY currency;

-- name: memo_reconciliation
-- title: Result of the latest reconciliation run
SELECT run_ts, COUNT(*) AS checks, COUNT_IF(status = 'PASS') AS passed
FROM orbit.ops.reconciliation_checks
WHERE run_ts = (SELECT max(run_ts) FROM orbit.ops.reconciliation_checks)
GROUP BY run_ts;
