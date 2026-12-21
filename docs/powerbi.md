# Power BI: the MRR bridge page

Power BI Desktop (Windows) reads the same gold tables through the Databricks SQL warehouse, so its numbers
match the Databricks dashboard and Genie.

## Connect

1. In Databricks: **SQL Warehouses** > Serverless Starter Warehouse > **Connection details**. Copy
   **Server hostname** and **HTTP path**.
2. In Databricks: your profile (top right) > **Settings** > **Developer** > **Access tokens** > **Manage** >
   **Generate new token**, comment `power-bi`, lifetime 30 days. Copy the token once; it is not shown again.
   Never commit it or paste it into a chat.
3. In Power BI Desktop: **Get data** > search **Databricks** > choose **Azure Databricks** (it works for
   Databricks on any cloud) > Connect. Paste the server hostname and HTTP path, data connectivity mode
   **Import**, OK. Authentication: **Personal Access Token**, paste the token, Connect.
4. In the navigator open `orbit` > `gold` and tick `mrr_bridge_steps`, `kpi_monthly`, `budget_vs_actual`,
   `dim_month`. **Load**.

If the connection fails, run `notebooks/03_export_gold_csv`, download the CSVs from Catalog Explorer
(`orbit` > `landing` > `files` > `_exports`), and use **Get data** > **Text/CSV** instead.

## Model

- **Model view:** relate `mrr_bridge_steps[month]` to `dim_month[month]` (many to one) and
  `kpi_monthly[month]` to `dim_month[month]` (one to one).
- In `mrr_bridge_steps`, select `step` > **Column tools** > **Sort by column** > `step_order`.
- New measures (Home > New measure):

```
Bridge Amount = SUM ( mrr_bridge_steps[amount_usd] )
Closing MRR = SUM ( kpi_monthly[closing_mrr_usd] )
ARR = SUM ( kpi_monthly[arr_usd] )
NRR = AVERAGE ( kpi_monthly[nrr] )
```

## The page

1. **Slicers:** `dim_month[month]` (single select, latest complete month), `mrr_bridge_steps[region]`,
   `mrr_bridge_steps[segment]`.
2. **Waterfall chart:** Category `mrr_bridge_steps[step]`, Y-axis `Bridge Amount`. Add a visual-level
   filter `step` is not `Closing`: the waterfall's own Total bar is the closing MRR. Turn on data labels.
3. **Cards:** `Closing MRR`, `ARR`, `NRR`.
4. **Line chart:** `kpi_monthly[month]` vs `Closing MRR`.
5. Title the page "MRR bridge", save as `bi/powerbi/orbit_mrr_bridge.pbix`, and take a screenshot for the
   README (`docs/img/powerbi_bridge.png`).

**Check:** for the latest complete month with no region or segment selected, the waterfall Total equals
the dashboard's MRR tile and `kpi_monthly.closing_mrr_usd`.
