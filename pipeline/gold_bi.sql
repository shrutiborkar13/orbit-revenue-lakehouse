-- Gold: shapes the front ends need. A long-format MRR bridge for waterfall charts, and renewals coming up.

-- MRR bridge as one row per step, so a waterfall or bar chart can plot it directly.
-- Contraction and churn are negative here, so the steps add up from opening to closing.
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.mrr_bridge_steps
COMMENT 'MRR bridge in long format: one row per month, region, segment and step. Contraction and churn are negative.'
AS
SELECT month, region, segment,
  stack(7,
    1, 'Opening',      opening_mrr,
    2, 'New',          new_mrr,
    3, 'Reactivation', reactivation_mrr,
    4, 'Expansion',    expansion_mrr,
    5, 'Contraction',  -contraction_mrr,
    6, 'Churn',        -churned_mrr,
    7, 'Closing',      closing_mrr
  ) AS (step_order, step, amount_usd)
FROM orbit.gold.mrr_bridge;


-- Contracts that end in the next 90 days after the latest landed day, with the customer's current MRR and
-- overdue receivables, so RevOps can see which renewals carry the most revenue and the most risk.
CREATE OR REFRESH MATERIALIZED VIEW orbit.gold.renewals_due
COMMENT 'Contracts ending in the next 90 days, with current MRR and AR over 90 days per customer.'
AS
WITH today AS (
  SELECT max(as_of_date) AS d, max(month) AS m FROM orbit.gold.dim_month
),
mrr AS (
  SELECT f.customer_id, f.mrr_usd FROM orbit.gold.fct_mrr_monthly f JOIN today t ON f.month = t.m
),
ar AS (
  SELECT a.customer_id, SUM(a.open_ar_usd) AS ar_90_plus_usd
  FROM orbit.gold.ar_aging a JOIN today t ON a.month = t.m
  WHERE a.aging_bucket = '90+'
  GROUP BY a.customer_id
)
SELECT c.contract_id, c.customer_id, d.company_name, d.region, d.segment, c.plan_id, c.end_date,
       datediff(c.end_date, t.d) AS days_to_renewal,
       c.auto_renew,
       coalesce(mrr.mrr_usd, 0) AS current_mrr_usd,
       coalesce(ar.ar_90_plus_usd, 0) AS ar_90_plus_usd
FROM orbit.silver.contracts c
CROSS JOIN today t
LEFT JOIN orbit.silver.dim_customer d ON d.customer_id = c.customer_id AND d.__END_AT IS NULL
LEFT JOIN mrr ON mrr.customer_id = c.customer_id
LEFT JOIN ar ON ar.customer_id = c.customer_id
WHERE c.end_date > t.d AND c.end_date <= date_add(t.d, 90);
