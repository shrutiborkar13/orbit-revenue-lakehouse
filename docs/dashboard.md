# The "Orbit Revenue" dashboard

An AI/BI dashboard on the Serverless Starter Warehouse. Every dataset is a named block in
`bi/dashboard_datasets.sql`; `tests/databricks/check_bi` runs them all first.

**Create:** Dashboards > Create dashboard, name it **Orbit Revenue**. In the **Data** tab, for each block:
Create from SQL, paste the SQL, and rename the dataset to the block name. Then build the four pages below
in the canvas (add a page with the `+` next to the page tabs).

| Page | Widget | Dataset | Type and fields |
| --- | --- | --- | --- |
| Executive | ARR | `latest_kpis` | Counter: `arr_usd` (Sum), comparison `prior_arr_usd` if offered |
| | MRR | `latest_kpis` | Counter: `closing_mrr_usd` |
| | NRR, GRR | `latest_kpis` | Counter each: `nrr`, `grr`, format percent |
| | DSO | `latest_kpis` | Counter: `dso_days` |
| | Paying customers | `latest_kpis` | Counter: `paying_customers` |
| | MRR trend | `mrr_trend` | Line: x `month` (monthly), y `closing_mrr_usd`, color `point` |
| | ARR by region | `latest_arr_by_region` | Bar: x `region`, y Sum `arr_usd`, color `segment` |
| MRR bridge | Filters | `bridge_steps`, `bridge_monthly` | Filter widgets: `month` (single value), `region`, `segment` (multi) |
| | Bridge | `bridge_steps` | Bar: x `step_label`, y Sum `amount_usd` |
| | Bridge table | `bridge_monthly` | Table, all columns, sorted by `month` descending |
| Budget vs actual | Revenue vs budget | `budget_vs_actual_monthly` | Combo or bar: x `month`, y Sum `actual_revenue_usd` and Sum `budget_revenue_usd` |
| | MRR vs budget | `budget_vs_actual_monthly` | Same with `actual_mrr_usd` and `budget_mrr_usd` |
| | Filters | `budget_vs_actual_monthly` | Filter widgets: `region`, `segment` |
| | Biggest variances | `latest_biggest_variances` | Table, sorted by the absolute revenue variance |
| Cash and risk | AR aging | `ar_aging_today` | Bar: x `aging_bucket` sorted by `bucket_order`, y Sum `open_ar_usd` |
| | DSO trend | `dso_trend` | Line: x `month`, y `dso_days` |
| | Leakage by month | `leakage_monthly` | Bar: x `month`, y Sum `leaked_usd` |
| | Top leakage customers | `leakage_by_customer` | Table, top rows by `leaked_usd` |
| | Renewals due in 90 days | `renewals_next_90_days` | Table: company, segment, `end_date`, `days_to_renewal`, `auto_renew`, `current_mrr_usd`, `ar_90_plus_usd` |

Give each widget a title. **Publish** the dashboard (top right) so it can be refreshed by the Job and shared.

**Daily refresh:** in Jobs, open `orbit_daily`, add a task `refresh_dashboard` of type **Dashboard**, choose
Orbit Revenue and the Serverless Starter Warehouse, depends on `reconcile`.

Note: the bridge is drawn as a bar per step because steps already carry their sign (contraction and churn
are negative). Power BI draws the same data as a true waterfall (`docs/powerbi.md`).
