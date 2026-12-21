# Databricks notebook source
# MAGIC %md
# MAGIC # Check gold against an independent calculation
# MAGIC Replays the generator and computes the finance numbers in plain Python (`lakehouse/expected_gold.py`),
# MAGIC then compares them month by month with the gold SQL: closing MRR, every MRR bridge line, recognized
# MAGIC revenue, billing, deferred revenue, open AR, and the exact list of leaked billing periods.

# COMMAND ----------

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.getcwd())))

dbutils.widgets.text("catalog", "orbit")
dbutils.widgets.text("landing_root", "/Volumes/orbit/landing/files")
dbutils.widgets.text("n_customers", "500")
dbutils.widgets.text("events_per_customer_day", "50")

# COMMAND ----------

from datetime import date
from decimal import Decimal
from pathlib import Path

from generator.config import load_config
from lakehouse.expected_gold import expected_gold

G = f"{dbutils.widgets.get('catalog')}.gold"
cfg = load_config(
    n_customers=int(dbutils.widgets.get("n_customers")),
    events_per_customer_day=int(dbutils.widgets.get("events_per_customer_day")),
)
days = sorted(p.stem.removeprefix("dt=") for p in Path(dbutils.widgets.get("landing_root"), "_manifests").glob("dt=*.json"))
through = date.fromisoformat(days[-1])
print(f"Computing reference numbers through {through} ...")
ref = expected_gold(cfg, through)

# COMMAND ----------

problems = []


def close(name, month, expected, actual, abs_tol=Decimal("0.01"), rel_tol=Decimal("0")):
    expected, actual = Decimal(str(expected or 0)), Decimal(str(actual or 0))
    tol = max(abs_tol, abs(expected) * rel_tol)
    if abs(expected - actual) > tol:
        problems.append(f"{name} {month}: expected {expected:,.2f}, gold {actual:,.2f}")


kpi = {r["month"].isoformat(): r for r in spark.sql(f"SELECT * FROM {G}.kpi_monthly").collect()}
bridge = {r["month"].isoformat(): r for r in spark.sql(f"""
  SELECT month, sum(opening_mrr) opening, sum(new_mrr) new, sum(reactivation_mrr) reactivation,
         sum(expansion_mrr) expansion, sum(contraction_mrr) contraction, sum(churned_mrr) churn,
         sum(closing_mrr) closing FROM {G}.mrr_bridge GROUP BY month""").collect()}

for m in ref["months"]:
    k = kpi.get(m)
    if k is None:
        problems.append(f"kpi_monthly has no row for {m}")
        continue
    close("closing MRR", m, ref["closing_mrr"][m], k["closing_mrr_usd"])
    close("recognized revenue", m, ref["recognized"][m], k["recognized_usd"], Decimal("1"), Decimal("0.001"))
    close("billed", m, ref["billed"][m], k["billed_usd"], Decimal("1"), Decimal("0.001"))
    close("deferred revenue", m, ref["deferred"][m], k["deferred_revenue_usd"], Decimal("1"), Decimal("0.001"))
    close("open AR", m, ref["open_ar"][m], k["open_ar_usd"], Decimal("1"), Decimal("0.001"))
    if m in ref["bridge"]:
        for line in ("opening", "new", "reactivation", "expansion", "contraction", "churn", "closing"):
            close(f"bridge {line}", m, ref["bridge"][m].get(line, 0), bridge[m][line] if m in bridge else 0)

gold_leaked = {(r["subscription_id"], r["usage_start"].isoformat()) for r in spark.sql(
    f"SELECT subscription_id, usage_start FROM {G}.usage_leakage WHERE is_leaked").collect()}
ref_leaked = ref["leaked"]
print(f"Leaked billing periods: reference {len(ref_leaked)}, gold {len(gold_leaked)}")
for sid, start in sorted(ref_leaked - gold_leaked)[:20]:
    problems.append(f"leaked period missing in gold: {sid} from {start}")
for sid, start in sorted(gold_leaked - ref_leaked)[:20]:
    problems.append(f"leaked period in gold but not in reference: {sid} from {start}")

print(f"Compared {len(ref['months'])} months.")
for p in problems[:60]:
    print("BAD", p)
assert not problems, f"{len(problems)} differences"
print("OK: gold matches the independent calculation")
