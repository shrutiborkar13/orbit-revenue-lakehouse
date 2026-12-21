# Databricks notebook source
# MAGIC %md
# MAGIC # 02 Generate one simulated day
# MAGIC Writes every feed for `sim_date` into the landing volume and a manifest of row counts.
# MAGIC Rerunning the same date rewrites identical files. Use the same `n_customers` and
# MAGIC `events_per_customer_day` as the backfill.
# MAGIC
# MAGIC The daily Job (week 3) passes `sim_date`; leave it empty to generate the day after the latest manifest.

# COMMAND ----------

import os
import sys

sys.path.insert(0, os.path.dirname(os.getcwd()))

dbutils.widgets.text("landing_root", "/Volumes/orbit/landing/files")
dbutils.widgets.text("sim_date", "")
dbutils.widgets.text("n_customers", "500")
dbutils.widgets.text("events_per_customer_day", "50")

# COMMAND ----------

import json
from datetime import date, timedelta
from pathlib import Path

from generator.config import load_config
from generator.generate_day import generate_day

root = dbutils.widgets.get("landing_root")
cfg = load_config(
    n_customers=int(dbutils.widgets.get("n_customers")),
    events_per_customer_day=int(dbutils.widgets.get("events_per_customer_day")),
)

value = dbutils.widgets.get("sim_date").strip()
if value:
    sim_date = date.fromisoformat(value)
else:
    done = sorted(p.stem.removeprefix("dt=") for p in Path(root, "_manifests").glob("dt=*.json"))
    sim_date = date.fromisoformat(done[-1]) + timedelta(days=1) if done else cfg.live_start

counts = generate_day(sim_date, root, cfg)
print(json.dumps({"sim_date": sim_date.isoformat(), "feeds": counts}, indent=2))
dbutils.jobs.taskValues.set(key="sim_date", value=sim_date.isoformat())
