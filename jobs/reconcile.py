# Databricks notebook source
# MAGIC %md
# MAGIC # Reconcile: do the numbers tie out?
# MAGIC Runs after every pipeline update in the daily Job. Each check is an identity that must hold whatever the
# MAGIC data says (the MRR bridge balances, every invoice is fully scheduled, keys are unique...). Results are
# MAGIC appended to `orbit.ops.reconciliation_checks`; any failure fails the Job.

# COMMAND ----------

dbutils.widgets.text("catalog", "orbit")
catalog = dbutils.widgets.get("catalog")
S, G, O = f"{catalog}.silver", f"{catalog}.gold", f"{catalog}.ops"

# COMMAND ----------

from datetime import datetime, timezone

run_ts = datetime.now(timezone.utc)
results = []


def check(name, sql, description):
    """`sql` returns one row with columns `bad` (rows breaking the rule) and `detail`."""
    row = spark.sql(sql).collect()[0]
    status = "PASS" if row["bad"] == 0 else "FAIL"
    results.append((run_ts, name, status, int(row["bad"]), str(row["detail"]), description))
    print(f"{status}  {name}: {row['detail']}")


check("bridge_rows_balance", f"""
  SELECT count(*) AS bad, concat(count(*), ' rows out of balance') AS detail FROM {G}.mrr_bridge
  WHERE abs(opening_mrr + new_mrr + reactivation_mrr + expansion_mrr - contraction_mrr - churned_mrr - closing_mrr) > 0.005
""", "closing = opening + new + reactivation + expansion - contraction - churn, every row")

check("bridge_matches_mrr", f"""
  WITH b AS (SELECT month, sum(closing_mrr) c FROM {G}.mrr_bridge GROUP BY month),
       f AS (SELECT month, sum(mrr_usd) c FROM {G}.fct_mrr_monthly GROUP BY month)
  SELECT count(*) AS bad, concat(count(*), ' months differ') AS detail
  FROM b JOIN f USING (month) WHERE abs(b.c - f.c) > 0.005
""", "bridge closing MRR equals the sum of customer MRR each month")

check("opening_equals_prior_closing", f"""
  WITH t AS (SELECT month, sum(opening_mrr) o, sum(closing_mrr) c FROM {G}.mrr_bridge GROUP BY month),
       f AS (SELECT month, sum(mrr_usd) c FROM {G}.fct_mrr_monthly GROUP BY month)
  SELECT count(*) AS bad, concat(count(*), ' months differ') AS detail
  FROM t JOIN f ON f.month = add_months(t.month, -1) WHERE abs(t.o - f.c) > 0.005
""", "a month's opening MRR equals the previous month's closing MRR (company total)")

check("invoices_fully_scheduled", f"""
  WITH s AS (SELECT invoice_id, sum(recognized_usd) r FROM {G}.revenue_schedule GROUP BY invoice_id)
  SELECT count(*) AS bad, concat(count(*), ' invoices off by more than 5 cents per month') AS detail
  FROM {G}.fct_invoices i LEFT JOIN s USING (invoice_id)
  WHERE abs(coalesce(s.r, 0) - (i.subscription_usd + i.overage_usd))
        > 0.05 * greatest(1, months_between(coalesce(i.period_end, i.usage_period_end, i.invoice_date),
                                            coalesce(i.period_start, i.usage_period_start, i.invoice_date)) + 2)
""", "every non-void invoice's revenue schedule adds back to its amount")

check("deferred_not_negative", f"""
  SELECT count(*) AS bad, concat(count(*), ' months with negative deferred revenue') AS detail
  FROM {G}.revenue_monthly WHERE deferred_revenue_usd < -0.5
""", "deferred revenue is never negative")

check("every_valid_invoice_has_fx", f"""
  SELECT abs((SELECT count(*) FROM {S}.invoices WHERE status <> 'VOID') - (SELECT count(*) FROM {G}.fct_invoices)) AS bad,
         'non-void silver invoices without an FX rate' AS detail
""", "no invoice is lost when converting to USD")

check("fx_rates_complete", f"""
  WITH days AS (SELECT explode(sequence(min(rate_date), max(rate_date))) d FROM {S}.fx_rates),
       got AS (SELECT rate_date d, count(DISTINCT currency) n FROM {S}.fx_rates GROUP BY rate_date)
  SELECT count(*) AS bad, concat(count(*), ' days missing a currency') AS detail
  FROM days LEFT JOIN got USING (d) WHERE coalesce(n, 0) <> 3
""", "an FX rate for USD, EUR and GBP on every day")

for table, key in (("subscriptions", "subscription_id"), ("invoices", "invoice_id"), ("contracts", "contract_id"),
                   ("payments", "payment_id"), ("usage_events", "event_id")):
    check(f"unique_{table}", f"""
      SELECT count(*) - count(DISTINCT {key}) AS bad, concat(count(*) - count(DISTINCT {key}), ' duplicate keys') AS detail
      FROM {S}.{table}
    """, f"silver.{table} has one row per {key}")

check("one_current_customer_row", f"""
  SELECT count(*) - count(DISTINCT customer_id) AS bad, 'customers with more than one current row' AS detail
  FROM {S}.dim_customer WHERE __END_AT IS NULL
""", "dim_customer has exactly one current version per customer")

# COMMAND ----------

spark.sql(f"""
  CREATE TABLE IF NOT EXISTS {O}.reconciliation_checks (
    run_ts TIMESTAMP, check_name STRING, status STRING, bad_rows BIGINT, detail STRING, description STRING)
""")
spark.createDataFrame(results, "run_ts timestamp, check_name string, status string, bad_rows bigint, detail string, description string") \
    .write.mode("append").saveAsTable(f"{O}.reconciliation_checks")

failed = [r[1] for r in results if r[2] == "FAIL"]
assert not failed, f"Reconciliation failed: {failed}"
print(f"\nOK: all {len(results)} reconciliation checks passed")
