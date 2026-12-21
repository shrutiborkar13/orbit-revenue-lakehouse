# Databricks notebook source
# MAGIC %md
# MAGIC # Check every BI query before building on it
# MAGIC Runs every named SQL block in `bi/` (dashboard datasets, Genie examples and benchmarks, CFO memo numbers)
# MAGIC against the gold tables, prints the first rows of each, and fails if a query errors or comes back
# MAGIC empty. Also checks the two front-end views: the long-format bridge adds up to closing MRR, and every
# MAGIC renewal falls in the next 90 days. Run after the pipeline update that creates `gold_bi.sql`.

# COMMAND ----------

import os
import sys
from pathlib import Path

ROOT = Path(os.getcwd()).parents[1]          # repo root (this file is in tests/databricks)
sys.path.insert(0, str(ROOT))

from lakehouse.sql_blocks import parse_blocks

# Queries whose answer can legitimately be empty on some days.
MAY_BE_EMPTY = {"churned_last_month", "renewals_next_90_days", "renewals_most_mrr"}

# COMMAND ----------

problems = []
for path in sorted((ROOT / "bi").rglob("*.sql")):
    print(f"\n===== {path.relative_to(ROOT)} =====")
    for block in parse_blocks(path.read_text()):
        try:
            rows = spark.sql(block.sql).limit(5).collect()
        except Exception as e:                               # noqa: BLE001  report every failure, then fail
            problems.append(f"{path.name}:{block.name} failed: {str(e).splitlines()[0]}")
            print(f"BAD {block.name}: {str(e).splitlines()[0]}")
            continue
        status = "OK " if rows or block.name in MAY_BE_EMPTY else "BAD"
        if status == "BAD":
            problems.append(f"{path.name}:{block.name} returned no rows")
        print(f"{status} {block.name} ({block.title})")
        for r in rows[:3]:
            print("      ", r.asDict())

# COMMAND ----------

bad_bridge = spark.sql("""
  SELECT count(*) AS n FROM (
    SELECT month, region, segment,
           SUM(CASE WHEN step <> 'Closing' THEN amount_usd ELSE 0 END) AS walked,
           SUM(CASE WHEN step = 'Closing' THEN amount_usd ELSE 0 END) AS closing
    FROM orbit.gold.mrr_bridge_steps GROUP BY ALL)
  WHERE abs(walked - closing) > 0.005
""").collect()[0].n
print(f"{'OK ' if bad_bridge == 0 else 'BAD'} mrr_bridge_steps walks from opening to closing ({bad_bridge} cells off)")
if bad_bridge:
    problems.append("mrr_bridge_steps does not add up")

bad_renewals = spark.sql(
    "SELECT count(*) AS n FROM orbit.gold.renewals_due WHERE days_to_renewal NOT BETWEEN 1 AND 90"
).collect()[0].n
print(f"{'OK ' if bad_renewals == 0 else 'BAD'} renewals_due all within 90 days ({bad_renewals} outside)")
if bad_renewals:
    problems.append("renewals_due has rows outside 90 days")

assert not problems, f"{len(problems)} problems:\n" + "\n".join(problems)
print("\nOK: every BI query runs and returns data")
