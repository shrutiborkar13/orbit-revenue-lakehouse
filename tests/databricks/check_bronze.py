# Databricks notebook source
# MAGIC %md
# MAGIC # Check bronze against the generator's manifests
# MAGIC For every landed day and feed, the bronze row count must equal the manifest count. Run after a
# MAGIC pipeline update. A second pipeline update with no new files must not change any count.

# COMMAND ----------

dbutils.widgets.text("landing_root", "/Volumes/orbit/landing/files")
dbutils.widgets.text("catalog", "orbit")

# COMMAND ----------

import json
from pathlib import Path

from pyspark.sql import functions as F

root = dbutils.widgets.get("landing_root")
catalog = dbutils.widgets.get("catalog")
TABLES = {
    "usage_events": "usage_events_raw", "usage_daily": "usage_daily_raw",
    "subscriptions": "subscription_changes_raw", "invoices": "invoice_changes_raw", "payments": "payments_raw",
    "crm_accounts": "crm_accounts_raw", "crm_contracts": "crm_contracts_raw",
    "fx_rates": "fx_rates_raw", "budget": "budget_raw",
}

expected = {}
for path in sorted(Path(root, "_manifests").glob("dt=*.json")):
    manifest = json.loads(path.read_text())
    for feed, rows in manifest["feeds"].items():
        expected[(feed, manifest["sim_date"])] = rows

actual = {}
for feed, table in TABLES.items():
    counts = (
        spark.table(f"{catalog}.bronze.{table}")
        .withColumn("dt", F.regexp_extract("_source_file", r"dt=(\d{4}-\d{2}-\d{2})", 1))
        .groupBy("dt").count().collect()
    )
    for row in counts:
        actual[(feed, row["dt"])] = row["count"]

failures = [(k, n, actual.get(k, 0)) for k, n in sorted(expected.items()) if actual.get(k, 0) != n]
extra = sorted(set(actual) - set(expected))
print(f"Checked {len(expected)} feed-days across {len({d for _, d in expected})} days.")
for (feed, day), want, got in failures[:50]:
    print(f"MISMATCH {feed} {day}: manifest {want}, bronze {got}")
for feed, day in extra[:50]:
    print(f"UNEXPECTED {feed} {day}: in bronze but not in any manifest")
assert not failures and not extra, f"{len(failures)} mismatches, {len(extra)} unexpected"
print("OK: every feed and day matches its manifest")
