# Week 1: Data Generator and Bronze Ingestion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A deterministic generator that writes one simulated day of messy Orbit Cloud data (usage, billing changes, CRM, budget, FX) into a Unity Catalog volume, and a Lakeflow pipeline that ingests every feed into bronze streaming tables.

**Architecture:** The generator is plain Python (stdlib only) so every rule is unit-tested locally without Spark. It replays the world from the backfill start date to the requested day, so any day can be generated alone, in any order, with identical bytes on rerun. Databricks notebooks are thin wrappers that call it with a `/Volumes/...` path. Bronze is one Lakeflow Declarative Pipeline file using Auto Loader per feed.

**Tech Stack:** Python 3.11+ stdlib, PyYAML, pytest; Databricks Free Edition (serverless), Unity Catalog volumes, Lakeflow Declarative Pipelines (`import dlt`), Auto Loader (json, csv, xml).

**Spec:** Design doc "Revenue Intelligence Lakehouse: design", https://claude.ai/artifact/PCgNQsLqpuAW9j9fFiAJGi (sections: Source data and generator; Data model: Bronze; Constraints).

## Global Constraints

- Catalog `orbit` (config key `catalog`, fallback `workspace` if Free Edition refuses `CREATE CATALOG`); schemas `landing`, `bronze`, `silver`, `gold`, `ops`; volume `orbit.landing.files`.
- Landing layout: `<landing_root>/<feed>/dt=YYYY-MM-DD/part-00000.<ext>`; manifests at `<landing_root>/_manifests/dt=YYYY-MM-DD.json` (outside feed folders).
- Feeds and formats: `usage_events` (.jsonl), `usage_daily` (.csv, history days only), `subscriptions` (.csv), `invoices` (.csv), `payments` (.csv), `crm_accounts` (.xml), `crm_contracts` (.xml), `fx_rates` (.csv), `budget` (.csv, once).
- Currencies USD, EUR, GBP. Regions NA, EMEA, APAC. Segments SMB, MidMarket, Enterprise.
- Defaults: `seed=42`, `n_customers=8000`, `events_per_customer_day=250`, `history_start=2025-06-01`, `live_start=2026-12-01`, `raw_usage_days=30`.
- Mess rates (config): duplicate events 0.5%, late events 2% (up to 72 h), malformed events 0.1%, invoices missing currency 0.2%, unmatched payments 1%.
- Change-record feeds carry `op` in {I, U, D} and `change_ts` (ISO-8601 UTC).
- Every bronze table adds `_ingested_at` (current_timestamp) and `_source_file` (`_metadata.file_path`); Auto Loader keeps `_rescued_data`.
- Generator code: stdlib + PyYAML only. No pandas, no PySpark in `generator/`.

## Review Focus

1. Rerunning the same `sim_date` must produce byte-identical files (tests depend on it) → Task 6 `test_rerun_is_byte_identical`.
2. Generating days out of order or skipping days must give the same files as generating them in sequence → Task 6 `test_day_independent_of_generation_order`.
3. Subscriptions started on the 29th–31st must bill in short months on the last day of the month, not crash or skip → Task 5 `test_anniversary_clamps_to_month_end`.
4. Company names with commas, quotes, `&` and `<` must survive CSV and XML writing → Task 6 `test_csv_and_xml_escape_special_names`.
5. Late usage events keep their original `event_ts` (possibly in the previous month) but land in today's folder → Task 4 `test_late_events_land_today_with_old_timestamp`.

---

### Task 1: Project scaffold, config and deterministic randomness

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `generator/__init__.py`, `generator/config.py`, `generator/rng.py`, `generator/config.yaml`
- Test: `tests/unit/test_config_rng.py`

**Interfaces:**
- Produces: `Config` (frozen dataclass with the Global Constraints defaults + `mess: dict[str, float]`), `load_config(path: str | None = None, **overrides) -> Config`, `rng_for(seed: int, *keys: object) -> random.Random`, `daterange(start: date, end: date) -> Iterator[date]` (inclusive).

- [ ] **Step 1: Write failing tests**: `test_defaults_match_spec` (n_customers 8000, events 250, currencies `("USD","EUR","GBP")`, mess duplicate 0.005), `test_overrides_apply` (`load_config(n_customers=50).n_customers == 50`), `test_rng_same_keys_same_sequence`, `test_rng_different_keys_differ`, `test_rng_stable_across_processes` (assert `rng_for(42,"x",1).random()` equals a hard-coded value recorded on first run; derive the seed with `hashlib.sha256`, never `hash()`).
- [ ] **Step 2: Run** `pytest tests/unit/test_config_rng.py -v` → FAIL (module not found).
- [ ] **Step 3: Implement** the interfaces above; `rng_for` seeds `random.Random` with the first 8 bytes of `sha256(repr((seed,)+keys))`.
- [ ] **Step 4: Run** the tests → PASS.
- [ ] **Step 5: Commit** `git commit -m "scaffold generator config and deterministic rng"`

### Task 2: World simulation: customers, contracts and subscriptions

**Files:**
- Create: `generator/catalog.py` (plan price book), `generator/world.py`
- Test: `tests/unit/test_world.py`

**Interfaces:**
- Consumes: `Config`, `rng_for`, `daterange`.
- Produces:
  - `PLANS: dict[str, Plan]` with `Plan(plan_id, name, monthly_price_usd: Decimal, included_api_calls: int, overage_per_1k_usd: Decimal)`; plans `starter` 99, `growth` 499, `scale` 1999, `enterprise` 7999.
  - `World` dataclass: `customers: dict[int, Customer]`, `subscriptions: dict[str, Subscription]`, `events: list[ChangeEvent]`.
  - `ChangeEvent(entity: Literal["account","contract","subscription"], op: Literal["I","U","D"], key: str, change_ts: datetime, record: dict)`.
  - `simulate_world(cfg: Config, through: date) -> World` (replays every day from `history_start`; customer ids 1001…; a customer's region decides currency: NA→USD, EMEA→EUR or GBP, APAC→USD).
  - `events_on(world: World, day: date, entity: str) -> list[ChangeEvent]` (events whose `change_ts.date() == day`).
- Daily dynamics (per active customer, per day): new customers so the base grows from ~70% of `n_customers` at `history_start` to `n_customers` at `live_start`; upgrade 0.15%, downgrade 0.08%, cancel 0.06%, reactivate 2% of cancelled per month; CRM segment or industry change 0.05%. About 0.3% of subscription change records get a `change_ts` earlier than the previous record for that key (out-of-order); about 0.05% of cancellations are emitted as `op="D"`.

- [ ] **Step 1: Write failing tests** (use `load_config(n_customers=300)`): `test_simulation_is_deterministic` (two calls, equal `events`), `test_customer_count_reaches_target_at_live_start` (within 2% of 300), `test_every_change_event_has_valid_op_and_ts`, `test_some_subscription_events_are_out_of_order` (≥1 key whose events are not sorted by `change_ts` in emission order), `test_deletes_present`, `test_currency_follows_region`, `test_events_on_filters_by_day`.
- [ ] **Step 2: Run** `pytest tests/unit/test_world.py -v` → FAIL.
- [ ] **Step 3: Implement** `catalog.py` and `world.py`; each day's randomness comes from `rng_for(cfg.seed, "world", day.isoformat())` so the outcome of day N does not depend on how many random draws earlier days used.
- [ ] **Step 4: Run** → PASS; also run once with `n_customers=8000` through `live_start` and confirm it finishes in under 60 s (`pytest -k determinism` is enough locally; record the timing in the commit message).
- [ ] **Step 5: Commit** `git commit -m "simulate customers, contracts and subscription lifecycle"`

### Task 3: FX rates and budget

**Files:**
- Create: `generator/fx_budget.py`
- Test: `tests/unit/test_fx_budget.py`

**Interfaces:**
- Produces: `fx_rate(cfg, day, currency) -> Decimal` (USD per unit; USD = 1; EUR random walk around 1.08, GBP around 1.27, daily step ≤ 0.5%, bounded ±12% of the anchor), `fx_rows_on(cfg, day) -> list[dict]` keys `rate_date, currency, usd_per_unit` (3 rows), `budget_rows(cfg, world) -> list[dict]` keys `month, region, segment, budget_mrr_usd, budget_revenue_usd` for every month of the calendar year of `live_start` and of the year before, region × segment (budget = simulated actual trend × 1.06, with seeded noise of ±4%).

- [ ] **Step 1: Write failing tests**: `test_three_rates_per_day_usd_is_one`, `test_fx_daily_step_bounded`, `test_fx_deterministic`, `test_budget_grain_complete` (24 months × 3 regions × 3 segments = 216 rows), `test_budget_positive`.
- [ ] **Step 2: Run** `pytest tests/unit/test_fx_budget.py -v` → FAIL.
- [ ] **Step 3: Implement** `fx_budget.py`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "generate fx rates and budget"`

### Task 4: Usage events and daily usage summaries

**Files:**
- Create: `generator/usage.py`
- Test: `tests/unit/test_usage.py`

**Interfaces:**
- Consumes: `World`, `Config`, `rng_for`.
- Produces:
  - `daily_rate(cfg, customer_id, day) -> dict[str, float]` for metrics `api_calls`, `storage_gb`, `active_seats` (smooth per-customer trend + weekday dip; deterministic).
  - `monthly_usage_api_calls(cfg, customer_id, month: date) -> int` (sum of `daily_rate` api_calls over the month, rounded).
  - `usage_event_lines(cfg, world, day) -> Iterator[str]` yielding JSON lines `{"event_id","customer_id","subscription_id","event_ts","metric","quantity","region"}`; event quantities for a customer-day sum to that day's `daily_rate`; injects duplicates (same line repeated), late events (event_ts 1–72 h before `day` 00:00, still yielded today), malformed lines (truncated JSON or missing `customer_id`).
  - `usage_daily_rows(cfg, world, day) -> list[dict]` keys `customer_id, usage_date, metric, quantity` (used for history days).
- Volume: `n_active_customers × events_per_customer_day` events per day, ±5%.

- [ ] **Step 1: Write failing tests** (`n_customers=100, events_per_customer_day=50`): `test_event_count_near_target`, `test_duplicate_rate_near_half_percent` (0.2%–0.9%), `test_late_events_land_today_with_old_timestamp` (some `event_ts` earlier than `day`, none earlier than `day − 72h`, including a run where `day` is the 1st of a month so the timestamp falls in the previous month), `test_malformed_lines_exist_and_rest_parse`, `test_event_quantities_sum_to_daily_rate` (per customer-metric, excluding duplicates, ±1 unit), `test_monthly_usage_matches_daily_rates`.
- [ ] **Step 2: Run** `pytest tests/unit/test_usage.py -v` → FAIL.
- [ ] **Step 3: Implement** `usage.py` as a generator (never build the day's 2M events in a list); `event_id` = `f"{customer_id}-{day:%Y%m%d}-{n:06d}"` so duplicates are detectable downstream.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "generate usage events with duplicates, late and malformed rows"`

### Task 5: Billing: invoices and payments

**Files:**
- Create: `generator/billing.py`
- Test: `tests/unit/test_billing.py`

**Interfaces:**
- Consumes: `World`, `PLANS`, `Config`, `monthly_usage_api_calls` (Task 4), `fx_rate` (Task 3).
- Produces:
  - `invoice_records_on(cfg: Config, world: World, day: date) -> list[dict]` with keys `invoice_id, customer_id, subscription_id, invoice_date, due_date, period_start, period_end, currency, subscription_amount, overage_amount, total_amount, status, op, change_ts`.
  - `payment_records_on(cfg: Config, world: World, day: date) -> list[dict]` with keys `payment_id, invoice_id, customer_id, payment_date, currency, amount, method`.
  - `bill_day(start: date, month: date) -> date` (anniversary day clamped to the month's last day).
- Rules: invoice on each subscription's monthly anniversary for the coming period; `due_date = invoice_date + 30 days`; amounts in the invoice currency at the FX rate of `invoice_date` (`fx_rate`, Task 3); overage = `max(0, usage − allowance)/1000 × overage_per_1k`, but for 3% of customer-months the overage is deliberately left off (leakage). 1% of invoices later get `status="VOID"` (op U) and a re-issued invoice (op I). 0.2% have `currency=""`. Payments: 85% pay in full 0–45 days after invoice date, 8% partial, 7% unpaid; 1% of payments carry an `invoice_id` that does not exist.

- [ ] **Step 1: Write failing tests**: `test_anniversary_clamps_to_month_end` (`bill_day(date(2026,1,31), date(2026,2,1)) == date(2026,2,28)`; leap year 2028 → Feb 29), `test_total_equals_subscription_plus_overage`, `test_leakage_rate_about_three_percent` (between 1.5% and 4.5% on 300 customers × 6 months), `test_void_has_reissue`, `test_missing_currency_rows_exist`, `test_payments_never_exceed_invoice_except_unmatched`, `test_unmatched_payments_reference_unknown_invoice`.
- [ ] **Step 2: Run** `pytest tests/unit/test_billing.py -v` → FAIL.
- [ ] **Step 3: Implement** `billing.py`; amounts as `Decimal` quantized to 0.01, serialized as strings.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "generate invoices, payments, voids and leakage"`

### Task 6: Writers, generate_day, backfill and manifests

**Files:**
- Create: `generator/writers.py`, `generator/generate_day.py`, `generator/backfill.py`
- Test: `tests/unit/test_writers.py`, `tests/integration/test_generate_day.py`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `write_jsonl(path, lines: Iterable[str]) -> int`, `write_csv(path, rows: list[dict], columns: list[str]) -> int`, `write_xml(path, root_tag: str, row_tag: str, rows: list[dict]) -> int` (each returns rows written; creates parent dirs; `\n` line endings; UTF-8).
  - `generate_day(sim_date: date, landing_root: str, cfg: Config, include_raw_usage: bool = True, include_usage_daily: bool = False) -> dict[str, int]` writes every feed for that day plus the manifest `{"sim_date", "feeds": {feed: rows}}` and returns the counts. Writes to a temp file then `os.replace`, so a rerun overwrites atomically.
  - `backfill(landing_root, cfg) -> None`: for each day from `history_start` to `live_start − 1`: billing, CRM, FX feeds; raw usage only for the last `raw_usage_days`; `usage_daily` for the earlier days; budget once into `budget/dt=<history_start>/`.
  - CLI: `python -m generator.generate_day --date 2026-12-01 --root ./out [--config path] [--n-customers N]` and `python -m generator.backfill --root ./out`.
- CRM XML: `crm_accounts` root `accounts`, row `account`; `crm_contracts` root `contracts`, row `contract`; one element per field.

- [ ] **Step 1: Write failing tests**: `test_csv_and_xml_escape_special_names` (a name `Smith, "Jones" & <Co>` round-trips through `csv.DictReader` and `xml.etree.ElementTree.parse`), `test_layout_and_manifest` (every feed folder exists for the day; manifest counts equal lines/rows in each file), `test_rerun_is_byte_identical` (sha256 of every file equal across two runs), `test_day_independent_of_generation_order` (generate 2026-12-03 alone vs after 12-01 and 12-02 in a separate root → identical files), `test_backfill_small_world` (`n_customers=50`, history of 60 days: usage raw only for last `raw_usage_days`, usage_daily for earlier days, budget written once).
- [ ] **Step 2: Run** `pytest tests -v` → new tests FAIL.
- [ ] **Step 3: Implement** writers, `generate_day`, `backfill`, CLI (`argparse`).
- [ ] **Step 4: Run** `pytest tests -v` → all PASS. Then `time python -m generator.generate_day --date 2026-12-01 --root /tmp/orbit_out` at full scale and record rows and seconds (target: ~2M usage events, under 3 minutes).
- [ ] **Step 5: Commit** `git commit -m "write feeds to landing layout with manifests and backfill"`

### Task 7: Unity Catalog setup, Databricks notebooks and bronze pipeline

**Files:**
- Create: `setup/00_create_catalog.sql`, `notebooks/01_backfill.py`, `notebooks/02_generate_day.py`, `pipeline/bronze.py`, `tests/databricks/check_bronze.py`, `README.md`
- Test: `tests/databricks/check_bronze.py` (runs in the workspace)

**Interfaces:**
- Consumes: `generate_day`, `backfill`, landing layout, manifests.
- Produces bronze tables `orbit.bronze.<feed>_raw` for all nine feeds (names: `usage_events_raw`, `usage_daily_raw`, `subscription_changes_raw`, `invoice_changes_raw`, `payments_raw`, `crm_accounts_raw`, `crm_contracts_raw`, `fx_rates_raw`, `budget_raw`), each with `_ingested_at`, `_source_file`, `_rescued_data`. Pipeline config keys: `landing_root` (default `/Volumes/orbit/landing/files`).
- Notebooks: Databricks source-format `.py` files (`# Databricks notebook source`), widgets `sim_date`, `n_customers`; they `sys.path.append` the repo root (Git folder) and call the generator.

- [ ] **Step 1: Write** `setup/00_create_catalog.sql` (catalog, five schemas, volume `orbit.landing.files`) and `tests/databricks/check_bronze.py`: for each `dt` in the manifests, assert bronze row count per feed and `_source_file` folder equals the manifest count (usage_events: manifest counts every line, including malformed ones; malformed lines must appear with non-null `_rescued_data` or null typed columns, not be lost).
- [ ] **Step 2: Write** `pipeline/bronze.py`: one `@dlt.table` per feed using `spark.readStream.format("cloudFiles")` with `cloudFiles.format` json/csv/xml (`rowTag` account / contract), `header=true` for CSV, schema hints for the CSV numeric and date columns, `cloudFiles.schemaEvolutionMode=addNewColumns`, `pathGlobFilter` to the feed's extension; add `_ingested_at` and `_source_file`.
- [ ] **Step 3: Run in the workspace**: run `00_create_catalog.sql`; run `01_backfill` with `n_customers=500` (dev scale); create the pipeline (serverless, triggered, target catalog `orbit`, schema `bronze`) from `pipeline/bronze.py`; start an update; run `02_generate_day` for 2026-12-01 and 2026-12-02 and update again. Expected: pipeline update succeeds; nine bronze tables exist.
- [ ] **Step 4: Run** `tests/databricks/check_bronze.py` → every feed and day prints `OK`; then rerun the pipeline without new files and confirm row counts do not change (Auto Loader does not reprocess).
- [ ] **Step 5: Write** README "Week 1" section (setup steps above, dev vs full scale) and **commit** `git commit -m "bronze pipeline, UC setup and workspace checks"`


---

**Week 1 done when:** all local tests pass, two live days are in bronze with counts matching manifests, and a pipeline rerun adds nothing.
