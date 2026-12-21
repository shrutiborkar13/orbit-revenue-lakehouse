# Databricks notebook source
# MAGIC %md
# MAGIC # Export gold tables to CSV (Power BI fallback)
# MAGIC Only needed if Power BI Desktop cannot connect to the SQL warehouse. Writes one CSV per table to
# MAGIC `/Volumes/orbit/landing/files/_exports/`; download them from Catalog Explorer and load them in Power BI
# MAGIC with Get data > Text/CSV.

# COMMAND ----------

dbutils.widgets.text("catalog", "orbit")
catalog = dbutils.widgets.get("catalog")
out = f"/Volumes/{catalog}/landing/files/_exports"
dbutils.fs.mkdirs(out)

TABLES = ["kpi_monthly", "mrr_bridge", "mrr_bridge_steps", "fct_mrr_monthly", "retention_monthly",
          "revenue_monthly", "budget_vs_actual", "dso_monthly", "renewals_due", "dim_month"]

for t in TABLES:
    pdf = spark.table(f"{catalog}.gold.{t}").toPandas()
    pdf.to_csv(f"{out}/{t}.csv", index=False)
    print(f"{t}: {len(pdf):,} rows -> {out}/{t}.csv")
