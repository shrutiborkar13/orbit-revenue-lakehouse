# Orbit Revenue Intelligence Lakehouse

A Databricks lakehouse that turns billing, product usage, CRM and budget data for **Orbit Cloud**, a
simulated B2B SaaS company, into one trusted set of revenue numbers: MRR/ARR bridge, retention, deferred
revenue, AR aging and DSO, and budget vs actual.

**Stack:** Databricks (Free Edition, serverless), Unity Catalog, Auto Loader, Lakeflow Declarative
Pipelines, PySpark, SQL, Python, Databricks Jobs, AI/BI dashboards, Genie, Power BI.

> All data is generated. Orbit Cloud is fictional.

## Status

| Week | Scope | Status |
| --- | --- | --- |
| 1 | Data generator, landing zone, bronze ingestion | Done |
| 2 | Silver: CDC, SCD Type 2, dedup, data quality | Done |
| 3 | Gold finance tables, reconciliation, daily Job | In progress |
| 4 | Dashboard, Genie, Power BI, docs | Planned |

## Repository layout

```
generator/          Python data generator (stdlib + PyYAML), fully unit-tested
lakehouse/          Silver spec, finance rules, and reference calculations used by the checks (unit-tested)
jobs/               Notebooks run by the daily Job (reconciliation)
notebooks/          Databricks notebooks that run the generator
pipeline/           Lakeflow Declarative Pipeline source: bronze.py, silver.py, gold_*.sql
setup/              Unity Catalog setup SQL
tests/unit/         Generator unit tests (pytest, no Spark needed)
tests/integration/  Generator end-to-end tests (files, manifests, determinism)
tests/databricks/   Checks that run inside the workspace
docs/               Design and plans
```

## The source data

The generator writes one folder per feed and day under `/Volumes/orbit/landing/files/<feed>/dt=YYYY-MM-DD/`,
plus a manifest of row counts per day in `_manifests/`. It replays the whole simulated world from
2025-06-01, so any day can be generated alone, in any order, and a rerun produces identical files.

| Feed | Format | Mess built in |
| --- | --- | --- |
| `usage_events` | JSON lines (~1.6M a day at full scale) | 0.5% duplicates, 2% late by up to 72 h, 0.1% malformed lines |
| `usage_daily` | CSV, history days only | |
| `subscriptions` | CSV change records (op I/U/D + change_ts) | out-of-order re-deliveries, hard deletes |
| `invoices` | CSV change records | voids and re-issues, 0.2% missing currency, ~3% of overage never invoiced |
| `payments` | CSV | partial payments, 7% never paid, 1% match no invoice |
| `crm_accounts`, `crm_contracts` | XML | segment changes, renamed industries, names with `, " & <` |
| `fx_rates` | CSV, daily | |
| `budget` | CSV, once | |

Run the generator locally:

```bash
pip install pyyaml pytest
pytest                                   # 72 tests, about 20 seconds
python -m generator.generate_day --date 2026-12-01 --root ./out --n-customers 500
python -m generator.backfill --root ./out --n-customers 500 --events-per-customer-day 50
```

## Week 1 setup in Databricks

1. In Catalog Explorer create the catalog `orbit` with **Use default storage**, then run
   `setup/00_create_catalog.sql` in the SQL editor.
2. Add this repo as a **Git folder** (Workspace > Create > Git folder).
3. Run `notebooks/01_backfill` (dev scale by default: 500 customers, 50 events per customer-day).
4. Create an **ETL pipeline**: source `pipeline/bronze.py`, catalog `orbit`, schema `bronze`,
   configuration `landing_root = /Volumes/orbit/landing/files`. Start it.
5. Run `notebooks/02_generate_day` twice (it picks the next day each time), then update the pipeline again.
6. Run `tests/databricks/check_bronze` and expect `OK`. Update the pipeline once more with no new files
   and run the check again: counts must not change.

**Bronze design:** every column stays a string and usage events are stored as raw text lines, so nothing
is lost at ingestion. Parsing, typing, deduplication and quarantine happen in silver.

## Week 2: silver

`pipeline/silver.py` builds silver from the rules in `lakehouse/silver_spec.py`:

| Silver table | How it is built |
| --- | --- |
| `subscriptions`, `subscriptions_history` | AUTO CDC from subscription changes, ordered by `change_ts`, deletes applied; SCD Type 1 and Type 2 |
| `invoices`, `contracts` | AUTO CDC, SCD Type 1 (voids, re-issues and PAID updates applied in order) |
| `dim_customer` | AUTO CDC, SCD Type 2 (segment and industry history) |
| `usage_events` | JSON parsed from bronze text, duplicates dropped within a 4-day watermark |
| `usage_daily` | Materialized view: history summaries, then daily totals of raw events |
| `payments`, `fx_rates`, `budget`, `usage_daily_history` | Typed streaming tables |
| `quarantine_<feed>` | Rows that failed a rule, with `_failed_rules` |

Every rule is also an expectation, so pass and fail counts show in the pipeline UI.
`tests/databricks/check_silver` replays the generator and checks silver against it: current state, history
versions, invoice statuses, counts, and that every bronze row is either clean or quarantined.

**Known source quirk:** on a subscription's first simulated day, a change can carry a timestamp earlier than
the record that created it, like clock skew between systems. CDC orders by timestamp, so silver keeps the
record with the newest timestamp; the check expects exactly that.

## Week 3: gold (finance)

Gold tables are SQL materialized views in the same pipeline (`pipeline/gold_*.sql`), all in USD:

| Gold table | Answers |
| --- | --- |
| `fct_mrr_monthly` | MRR per customer at each month end (from subscription history), with region and segment then |
| `mrr_bridge` | Opening + new + reactivation + expansion - contraction - churn = closing, by month, region, segment |
| `retention_monthly` | Trailing 12-month NRR, GRR and logo retention by starting segment |
| `fct_invoices`, `revenue_schedule`, `revenue_monthly` | Invoices in USD; revenue recognized evenly over the service or usage period; billed and deferred revenue |
| `ar_aging`, `dso_monthly`, `unapplied_payments` | Open AR by invoice and aging bucket at each month end; DSO; cash that matches no valid invoice |
| `usage_leakage` | Overage owed on actual usage vs overage invoiced, per billing period |
| `budget_vs_actual` | MRR and revenue vs budget by month, region and segment |
| `kpi_monthly` | One row per month with the headline numbers |

The finance rules are written down once in `lakehouse/finance.py` (unit-tested).
`tests/databricks/check_gold` recomputes every monthly total in plain Python straight from the generator and
compares it with gold. `jobs/reconcile` runs identity checks after every pipeline update (bridge balances,
invoices fully scheduled, keys unique, FX complete) and writes `orbit.ops.reconciliation_checks`.

**Daily Job `orbit_daily`:** `generate_day` (notebooks/02_generate_day) -> `pipeline` (orbit_pipeline) ->
`reconcile` (jobs/reconcile). A failed reconciliation fails the Job and sends the failure email.

**Finding from the leakage check:** gold flags more unbilled overage than the ~3% planted in the generator. The
extra periods belong to customers who changed plan partway through a billing period: the simulated billing
system prices the whole period as if the new plan had applied from day one, so it under-bills. Gold measures
actual usage per day, so it catches this systematic leak.
