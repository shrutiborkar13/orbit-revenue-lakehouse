-- Gold: recurring revenue. MRR per customer and month, the MRR bridge, and 12-month retention.
-- Definitions: docs and lakehouse/finance.py. All amounts in USD.

-- One row per calendar month, from the first to the latest landed day. Balances are taken "as of" the end
-- of the month, or the latest landed day for the current month.
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.dim_month
COMMENT 'Calendar months with the as-of date and timestamp used for month-end balances.'
AS
WITH bounds AS (
  SELECT min(rate_date) AS first_day, max(rate_date) AS last_day FROM orbit.silver.fx_rates
)
SELECT
  m AS month,
  least(last_day(m), b.last_day) AS as_of_date,
  to_timestamp(concat(CAST(least(last_day(m), b.last_day) AS STRING), ' 23:59:59')) AS as_of_ts,
  day(last_day(m)) AS days_in_month,
  last_day(m) > b.last_day AS is_partial
FROM bounds b
LATERAL VIEW explode(sequence(trunc(b.first_day, 'MM'), trunc(b.last_day, 'MM'), INTERVAL 1 MONTH)) AS m;


-- MRR per customer at each month end: active subscriptions as of that moment (SCD2 history), priced after
-- discount. Region and segment are the customer's as of the same moment.
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.fct_mrr_monthly
COMMENT 'MRR in USD per customer and month end, with the customer''s region and segment at that time.'
AS
WITH subs AS (
  SELECT m.month, s.customer_id, s.subscription_id,
         CAST(s.monthly_price_usd * (1 - s.discount_pct / 100) AS DECIMAL(18,2)) AS mrr_usd
  FROM orbit.gold.dim_month m
  JOIN orbit.silver.subscriptions_history s
    ON s.__START_AT <= m.as_of_ts AND (s.__END_AT IS NULL OR s.__END_AT > m.as_of_ts)
  WHERE s.status = 'ACTIVE'
),
cust AS (
  SELECT m.month, c.customer_id, c.company_name, c.region, c.segment, c.industry
  FROM orbit.gold.dim_month m
  JOIN orbit.silver.dim_customer c
    ON c.__START_AT <= m.as_of_ts AND (c.__END_AT IS NULL OR c.__END_AT > m.as_of_ts)
)
SELECT s.month, s.customer_id, c.company_name, c.region, c.segment, c.industry,
       SUM(s.mrr_usd) AS mrr_usd,
       COUNT(*) AS active_subscriptions
FROM subs s
LEFT JOIN cust c ON c.month = s.month AND c.customer_id = s.customer_id
GROUP BY ALL;


-- MRR bridge: opening + new + reactivation + expansion - contraction - churn = closing, per month, region
-- and segment. A customer's cell is this month's (last month's if churned), so every row balances.
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.mrr_bridge
COMMENT 'Monthly MRR movements by region and segment. closing = opening + new + reactivation + expansion - contraction - churn.'
AS
WITH months AS (
  SELECT month FROM orbit.gold.dim_month
  WHERE month > (SELECT min(month) FROM orbit.gold.dim_month)
),
first_seen AS (
  SELECT customer_id, min(month) AS first_month FROM orbit.gold.fct_mrr_monthly WHERE mrr_usd > 0 GROUP BY customer_id
),
moves AS (
  SELECT month, customer_id, region, segment, mrr_usd AS closing, CAST(0 AS DECIMAL(18,2)) AS opening
  FROM orbit.gold.fct_mrr_monthly
  UNION ALL
  SELECT add_months(month, 1), customer_id, region, segment, CAST(0 AS DECIMAL(18,2)), mrr_usd
  FROM orbit.gold.fct_mrr_monthly
),
per_customer AS (
  SELECT mv.month, mv.customer_id,
         coalesce(max(CASE WHEN mv.closing > 0 THEN mv.region END), max(mv.region)) AS region,
         coalesce(max(CASE WHEN mv.closing > 0 THEN mv.segment END), max(mv.segment)) AS segment,
         SUM(mv.opening) AS opening, SUM(mv.closing) AS closing
  FROM moves mv JOIN months mo ON mo.month = mv.month
  GROUP BY mv.month, mv.customer_id
),
classified AS (
  SELECT p.*, f.first_month < p.month AS had_before FROM per_customer p JOIN first_seen f USING (customer_id)
)
SELECT month, region, segment,
  SUM(opening) AS opening_mrr,
  SUM(CASE WHEN opening = 0 AND closing > 0 AND NOT had_before THEN closing ELSE 0 END) AS new_mrr,
  SUM(CASE WHEN opening = 0 AND closing > 0 AND had_before THEN closing ELSE 0 END) AS reactivation_mrr,
  SUM(CASE WHEN opening > 0 AND closing > opening THEN closing - opening ELSE 0 END) AS expansion_mrr,
  SUM(CASE WHEN opening > 0 AND closing > 0 AND closing < opening THEN opening - closing ELSE 0 END) AS contraction_mrr,
  SUM(CASE WHEN opening > 0 AND closing = 0 THEN opening ELSE 0 END) AS churned_mrr,
  SUM(closing) AS closing_mrr,
  COUNT_IF(opening = 0 AND closing > 0 AND NOT had_before) AS new_customers,
  COUNT_IF(opening > 0 AND closing = 0) AS churned_customers
FROM classified
GROUP BY ALL;


-- 12-month net and gross revenue retention, and logo retention, by segment (segment as of 12 months ago).
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.retention_monthly
COMMENT 'NRR, GRR and logo retention over the trailing 12 months, by starting segment.'
AS
SELECT now_m.month, base.segment,
  SUM(base.mrr_usd) AS starting_mrr,
  SUM(coalesce(cur.mrr_usd, 0)) AS retained_mrr,
  SUM(least(coalesce(cur.mrr_usd, 0), base.mrr_usd)) AS gross_retained_mrr,
  ROUND(SUM(coalesce(cur.mrr_usd, 0)) / SUM(base.mrr_usd), 4) AS nrr,
  ROUND(SUM(least(coalesce(cur.mrr_usd, 0), base.mrr_usd)) / SUM(base.mrr_usd), 4) AS grr,
  COUNT(*) AS starting_customers,
  COUNT_IF(coalesce(cur.mrr_usd, 0) > 0) AS retained_customers
FROM orbit.gold.dim_month now_m
JOIN orbit.gold.fct_mrr_monthly base ON base.month = add_months(now_m.month, -12)
LEFT JOIN orbit.gold.fct_mrr_monthly cur ON cur.month = now_m.month AND cur.customer_id = base.customer_id
WHERE base.mrr_usd > 0
GROUP BY ALL;
