# Databricks notebook source
# MAGIC %md
# MAGIC # Check silver against the generator's truth
# MAGIC Replays the generator (same settings as the backfill) up to the latest landed day and compares what
# MAGIC silver must contain with what it does contain: current subscriptions, customers and contracts, history
# MAGIC versions, invoice statuses, payment and usage counts, and that no bronze row went missing.
# MAGIC Run after a pipeline update. Takes a few minutes at dev scale.

# COMMAND ----------

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.getcwd())))   # repo root (this file is in tests/databricks)

dbutils.widgets.text("catalog", "orbit")
dbutils.widgets.text("landing_root", "/Volumes/orbit/landing/files")
dbutils.widgets.text("n_customers", "500")
dbutils.widgets.text("events_per_customer_day", "50")

# COMMAND ----------

from datetime import date
from pathlib import Path

from generator.config import load_config
from lakehouse.expected import expected_state

catalog = dbutils.widgets.get("catalog")
S, B = f"{catalog}.silver", f"{catalog}.bronze"
cfg = load_config(
    n_customers=int(dbutils.widgets.get("n_customers")),
    events_per_customer_day=int(dbutils.widgets.get("events_per_customer_day")),
)
days = sorted(p.stem.removeprefix("dt=") for p in Path(dbutils.widgets.get("landing_root"), "_manifests").glob("dt=*.json"))
through = date.fromisoformat(days[-1])
print(f"Replaying the generator through {through} ...")
exp = expected_state(cfg, through)
print("Done.")

# COMMAND ----------

problems = []


def compare(name, expected: dict, actual: dict, limit=10):
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    differ = sorted(k for k in set(expected) & set(actual) if expected[k] != actual[k])
    ok = not (missing or extra or differ)
    print(f"{'OK ' if ok else 'BAD'} {name}: {len(actual)} rows (expected {len(expected)})")
    for label, keys in (("missing", missing), ("unexpected", extra), ("different", differ)):
        for k in keys[:limit]:
            print(f"      {label} {k}: expected {expected.get(k)}, got {actual.get(k)}")
    if not ok:
        problems.append(name)


def equal(name, expected, actual):
    ok = expected == actual
    print(f"{'OK ' if ok else 'BAD'} {name}: {actual} (expected {expected})")
    if not ok:
        problems.append(name)


def rows(sql):
    return spark.sql(sql).collect()


compare("subscriptions (current)", exp["subscriptions"],
        {r.subscription_id: {"plan_id": r.plan_id, "status": r.status}
         for r in rows(f"SELECT subscription_id, plan_id, status FROM {S}.subscriptions")})
equal("subscriptions_history versions", exp["subscription_versions"],
      rows(f"SELECT count(*) n FROM {S}.subscriptions_history")[0].n)
compare("dim_customer (current)", exp["customers"],
        {r.customer_id: {"segment": r.segment, "industry": r.industry}
         for r in rows(f"SELECT customer_id, segment, industry FROM {S}.dim_customer WHERE __END_AT IS NULL")})
equal("dim_customer versions", exp["customer_versions"], rows(f"SELECT count(*) n FROM {S}.dim_customer")[0].n)
compare("contracts", exp["contracts"],
        {r.contract_id: {"plan_id": r.plan_id, "end_date": r.end_date, "auto_renew": r.auto_renew}
         for r in rows(f"SELECT contract_id, plan_id, end_date, auto_renew FROM {S}.contracts")})
compare("invoices (status)", exp["invoices"],
        {r.invoice_id: r.status for r in rows(f"SELECT invoice_id, status FROM {S}.invoices")})
equal("payments", exp["payments"], rows(f"SELECT count(*) n FROM {S}.payments")[0].n)
equal("usage_events (distinct valid events)", exp["usage_events"],
      rows(f"SELECT count(*) n FROM {S}.usage_events")[0].n)

# Nothing lost: every bronze row of a plain feed is either clean or quarantined.
for feed, bronze, clean in (("fx_rates", "fx_rates_raw", "fx_rates"), ("budget", "budget_raw", "budget"),
                            ("usage_daily", "usage_daily_raw", "usage_daily_history"),
                            ("payments", "payments_raw", "payments")):
    b = rows(f"SELECT count(*) n FROM {B}.{bronze}")[0].n
    c = rows(f"SELECT count(*) n FROM {S}.{clean}")[0].n
    q = rows(f"SELECT count(*) n FROM {S}.quarantine_{feed}")[0].n
    equal(f"{feed}: bronze = clean + quarantine", b, c + q)

# The mess was caught where it should be.
for feed, why in (("usage_events", "broken JSON lines"), ("invoices", "missing currency")):
    n = rows(f"SELECT count(*) n FROM {S}.quarantine_{feed}")[0].n
    print(f"{'OK ' if n > 0 else 'BAD'} quarantine_{feed}: {n} rows ({why})")
    if n == 0:
        problems.append(f"quarantine_{feed}")

assert not problems, f"{len(problems)} checks failed: {problems}"
print("\nOK: silver matches the generator's truth")
