# Finance metric definitions

One written definition per metric, as the gold tables compute it. The same text is in the Genie space
instructions (`bi/genie/instructions.md`), so a question asked in plain English uses the same math as the
dashboard. The rules are also code with unit tests in `lakehouse/finance.py`.

All amounts are in USD. Months are calendar months. A month's balances are taken at the end of the month;
for the current month, at the latest landed day, and that month is marked `is_partial = true`.

| Metric | Definition | Gold table |
| --- | --- | --- |
| MRR | Monthly recurring subscription fee after discount, for active subscriptions at month-end. Annual plans count at 1/12. Usage overage is excluded and reported as usage revenue. | `fct_mrr_monthly`, `kpi_monthly.closing_mrr_usd` |
| ARR | MRR x 12 | `kpi_monthly.arr_usd` |
| New MRR | MRR from a customer with zero MRR last month and no MRR ever before | `mrr_bridge.new_mrr` |
| Reactivation MRR | MRR from a customer with zero MRR last month who had MRR at some earlier point | `mrr_bridge.reactivation_mrr` |
| Expansion MRR | Increase for a customer with MRR in both months | `mrr_bridge.expansion_mrr` |
| Contraction MRR | Decrease for a customer who still has MRR this month | `mrr_bridge.contraction_mrr` |
| Churned MRR | Last month's MRR for a customer with zero MRR this month | `mrr_bridge.churned_mrr` |
| NRR (12 month) | MRR today from customers active 12 months ago, divided by their MRR 12 months ago | `retention_monthly.nrr`, `kpi_monthly.nrr` |
| GRR (12 month) | Same as NRR, but each customer's MRR today is capped at their starting MRR | `retention_monthly.grr`, `kpi_monthly.grr` |
| Recognized revenue | Subscription charges recognized evenly by day across the service period; usage overage recognized evenly by day across the usage period it was billed for | `revenue_schedule`, `revenue_monthly.recognized_usd` |
| Billed revenue | Total of non-void invoices issued in the month | `revenue_monthly.billed_usd` |
| Deferred revenue | Cumulative billed minus cumulative recognized, over invoices issued by month-end | `revenue_monthly.deferred_revenue_usd` |
| Open AR | Invoice amount minus payments applied by month-end, for invoices not voided | `ar_aging.open_ar_usd` |
| AR aging bucket | Days past the invoice due date at month-end: current, 1-30, 31-60, 61-90, 90+ | `ar_aging.aging_bucket` |
| DSO | Month-end open AR divided by the month's recognized revenue, times days in the month | `dso_monthly.dso_days` |
| Usage leakage | Overage owed on actual usage (API calls above the plan allowance x the plan's price per 1,000) in a billing period where no valid invoice charged any overage | `usage_leakage.leaked_usd` |
| Unapplied cash | Payments whose invoice is not a valid invoice | `unapplied_payments` |
| Budget variance | Actual minus budget, in $ and as a % of budget, for recognized revenue and closing MRR | `budget_vs_actual` |

**Rules that hold every month** (checked by `jobs/reconcile.py` after every run):

- closing MRR = opening + new + reactivation + expansion - contraction - churned, for every region and segment;
- a month's opening MRR equals the previous month's closing MRR;
- every invoice's revenue schedule adds back to the invoice amount;
- deferred revenue is never negative.

**Dimensions:** a customer's region and segment are the ones they had at that month-end (`silver.dim_customer`
keeps the history). NRR and GRR are grouped by the segment the customer had 12 months earlier.

**Currency:** invoices and payments are converted to USD at the rate on the invoice date, and open AR and
deferred revenue keep that rate.

## Where the build differs from the design doc

- Usage revenue is spread evenly over the usage period it was billed for, not booked in a single month.
- Open AR and deferred revenue stay at the invoice-date FX rate instead of being revalued at month-end, so
  the budget variance has no separate FX line. Revaluation is a possible next step.
- Usage leakage counts a whole billing period as leaked when overage was owed and none was invoiced; partly
  invoiced overage is not counted.
- Retention is grouped by the customer's segment 12 months earlier, not by signup cohort.
