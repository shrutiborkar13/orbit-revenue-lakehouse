# Ask Orbit Finance: Genie space setup

**Space name:** Ask Orbit Finance
**Warehouse:** Serverless Starter Warehouse
**Description (shown to users):** Ask about Orbit Cloud's recurring revenue, retention, revenue
recognition, receivables, usage leakage and budget. Numbers come from the same gold tables as the
Orbit Revenue dashboard.

**Tables to add:**

- `orbit.gold.kpi_monthly`, `orbit.gold.fct_mrr_monthly`, `orbit.gold.mrr_bridge`, `orbit.gold.mrr_bridge_steps`,
  `orbit.gold.retention_monthly`
- `orbit.gold.revenue_monthly`, `orbit.gold.revenue_schedule`, `orbit.gold.fct_invoices`
- `orbit.gold.ar_aging`, `orbit.gold.dso_monthly`, `orbit.gold.unapplied_payments`
- `orbit.gold.usage_leakage`, `orbit.gold.budget_vs_actual`, `orbit.gold.renewals_due`, `orbit.gold.dim_month`
- `orbit.silver.dim_customer`

**Sample questions (shown on the space's start screen):**

- What was ARR at the end of last month?
- Show the MRR bridge for last month
- Which 10 customers have the most AR over 90 days?
- Which region missed its revenue budget by the most last month?

**Joins** (Instructions > Joins): `customer_id` links every customer table to `orbit.silver.dim_customer`;
for the customer's region and segment at a month end, join on
`dim_customer.__START_AT <= dim_month.as_of_ts AND (dim_customer.__END_AT IS NULL OR dim_customer.__END_AT > dim_month.as_of_ts)`;
for their current region and segment, use `dim_customer.__END_AT IS NULL`. `month` links every monthly
table to `orbit.gold.dim_month`.

## General instructions (paste everything below this line into Instructions > Text)

You answer finance questions for Orbit Cloud, a B2B SaaS company.

- All amounts are USD. Months are calendar months; the `month` column is the first day of the month.
- Each month's balances are taken at the end of the month. The current month is still running: it has
  `is_partial = true` in `dim_month`, `kpi_monthly`, `revenue_monthly` and `budget_vs_actual`.
- "Last month", "latest month" and "this month's numbers" mean the latest complete month:
  `max(month) WHERE NOT is_partial`. Only use the partial month when the user says "month to date",
  "today" or "right now".
- Quarters are calendar quarters (Q1 = January to March). Use complete months only, and say if a quarter is
  not finished.
- For headline numbers prefer `kpi_monthly` (one row per month). Use `mrr_bridge` or `mrr_bridge_steps`
  for movements, `retention_monthly` for NRR and GRR by segment, `budget_vs_actual` for budget questions.
- NRR and GRR exist only from the 13th month of history onward; if they are NULL, say there is not yet 12
  months of history, never treat them as 0.
- Region is one of NA, EMEA, APAC. Segment is one of SMB, MidMarket, Enterprise.
- Show money rounded to whole dollars and ratios as percentages with one decimal.

Metric definitions:

- MRR: Monthly recurring subscription fee after discount, for active subscriptions at month-end. Annual plans count at 1/12. Usage overage is excluded and reported as usage revenue.
- ARR: MRR x 12
- New MRR: MRR from a customer with zero MRR last month and no MRR ever before
- Reactivation MRR: MRR from a customer with zero MRR last month who had MRR at some earlier point
- Expansion MRR: Increase for a customer with MRR in both months
- Contraction MRR: Decrease for a customer who still has MRR this month
- Churned MRR: Last month's MRR for a customer with zero MRR this month
- NRR (12 month): MRR today from customers active 12 months ago, divided by their MRR 12 months ago
- GRR (12 month): Same as NRR, but each customer's MRR today is capped at their starting MRR
- Recognized revenue: Subscription charges recognized evenly by day across the service period; usage overage recognized evenly by day across the usage period it was billed for
- Billed revenue: Total of non-void invoices issued in the month
- Deferred revenue: Cumulative billed minus cumulative recognized, over invoices issued by month-end
- Open AR: Invoice amount minus payments applied by month-end, for invoices not voided
- AR aging bucket: Days past the invoice due date at month-end: current, 1-30, 31-60, 61-90, 90+
- DSO: Month-end open AR divided by the month's recognized revenue, times days in the month
- Usage leakage: Overage owed on actual usage (API calls above the plan allowance x the plan's price per 1,000) in a billing period where no valid invoice charged any overage
- Unapplied cash: Payments whose invoice is not a valid invoice
- Budget variance: Actual minus budget, in $ and as a % of budget, for recognized revenue and closing MRR

Rules that always hold: closing MRR = opening + new + reactivation + expansion - contraction - churned, for
every region and segment; a month's opening MRR equals the previous month's closing MRR.
