# Databricks notebook source
# MAGIC %md
# MAGIC # 01 Backfill history
# MAGIC Writes every history day (2025-06-01 to 2026-11-30) into the landing volume: billing, CRM and FX for
# MAGIC every day, raw usage events for the last 30 days, daily usage summaries before that, and the budget once.
# MAGIC
# MAGIC **Start at dev scale** (`n_customers = 500`, `events_per_customer_day = 50`): it takes a few minutes.
# MAGIC Full scale (8,000 customers, 250 events) writes about 50M usage events and takes much longer.

# COMMAND ----------

import os
import sys

# The notebook lives in <repo>/notebooks; put the repo root on the path so `generator` imports.
sys.path.insert(0, os.path.dirname(os.getcwd()))

dbutils.widgets.text("landing_root", "/Volumes/orbit/landing/files")
dbutils.widgets.text("n_customers", "500")
dbutils.widgets.text("events_per_customer_day", "50")

# COMMAND ----------

import json

from generator.backfill import backfill
from generator.config import load_config

cfg = load_config(
    n_customers=int(dbutils.widgets.get("n_customers")),
    events_per_customer_day=int(dbutils.widgets.get("events_per_customer_day")),
)
totals = backfill(dbutils.widgets.get("landing_root"), cfg)
print(json.dumps(totals, indent=2))
