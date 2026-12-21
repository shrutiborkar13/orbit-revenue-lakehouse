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
| 1 | Data generator, landing zone, bronze ingestion | In progress |
| 2 | Silver: CDC, SCD Type 2, dedup, data quality | Planned |
| 3 | Gold finance tables, reconciliation, daily Job | Planned |
| 4 | Dashboard, Genie, Power BI, docs | Planned |

## Repository layout

```
generator/          Python data generator (stdlib + PyYAML), fully unit-tested
notebooks/          Databricks notebooks that run the generator
pipeline/           Lakeflow Declarative Pipeline source (bronze now; silver and gold later)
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
pytest                                   # 46 tests, about 7 seconds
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
