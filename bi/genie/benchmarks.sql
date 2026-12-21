-- Benchmark questions for the "Ask Orbit Finance" Genie space. In the space: Benchmarks > Add benchmark,
-- paste the title as the question and the SQL as the ground truth. Run all benchmarks before a demo: Genie
-- compares its answer with this SQL's result. The questions are worded differently from the examples on
-- purpose, and name fixed months so the answers do not move as new days land.

-- name: bm_mrr_oct_2026
-- title: What was total MRR at the end of October 2026?
SELECT closing_mrr_usd FROM orbit.gold.kpi_monthly WHERE month = DATE'2026-10-01';

-- name: bm_paying_customers_nov_2026
-- title: How many paying customers did we have at the end of November 2026?
SELECT paying_customers FROM orbit.gold.kpi_monthly WHERE month = DATE'2026-11-01';

-- name: bm_new_mrr_nov_2026
-- title: How much new MRR did we add in November 2026?
SELECT SUM(new_mrr) AS new_mrr_usd FROM orbit.gold.mrr_bridge WHERE month = DATE'2026-11-01';

-- name: bm_grr_smb_nov_2026
-- title: What was gross revenue retention for SMB in November 2026?
SELECT grr FROM orbit.gold.retention_monthly WHERE month = DATE'2026-11-01' AND segment = 'SMB';

-- name: bm_revenue_q3_2026
-- title: How much revenue did we recognize in Q3 2026?
SELECT SUM(recognized_usd) AS recognized_usd
FROM orbit.gold.revenue_monthly
WHERE month BETWEEN DATE'2026-07-01' AND DATE'2026-09-01';

-- name: bm_ar_90_nov_2026
-- title: How much receivables were more than 90 days past due at the end of November 2026?
SELECT SUM(open_ar_usd) AS ar_90_plus_usd
FROM orbit.gold.ar_aging
WHERE month = DATE'2026-11-01' AND aging_bucket = '90+';

-- name: bm_leaked_periods_2026
-- title: How many billing periods in 2026 had overage that was never invoiced?
SELECT COUNT_IF(is_leaked) AS leaked_periods FROM orbit.gold.usage_leakage WHERE year(bill_day) = 2026;

-- name: bm_emea_variance_nov_2026
-- title: By what percent was EMEA above or below its revenue budget in November 2026?
SELECT ROUND(SUM(revenue_variance_usd) / SUM(budget_revenue_usd), 4) AS revenue_variance_pct
FROM orbit.gold.budget_vs_actual
WHERE month = DATE'2026-11-01' AND region = 'EMEA';

-- name: bm_unapplied_payments
-- title: How many payments could not be matched to a valid invoice?
SELECT COUNT(*) AS unapplied_payments FROM orbit.gold.unapplied_payments;

-- name: bm_top_region_arr_nov_2026
-- title: Which region had the highest ARR at the end of November 2026?
SELECT region, SUM(mrr_usd) * 12 AS arr_usd
FROM orbit.gold.fct_mrr_monthly
WHERE month = DATE'2026-11-01'
GROUP BY region
ORDER BY arr_usd DESC
LIMIT 1;
