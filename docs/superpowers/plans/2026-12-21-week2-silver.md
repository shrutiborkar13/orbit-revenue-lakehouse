# Week 2: Silver Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the nine bronze tables into typed, deduplicated, correctly ordered silver tables with history, quarantine every row that breaks a rule, and prove silver matches the state the generator says is true.

**Architecture:** A pure-Python spec (`lakehouse/silver_spec.py`) holds every silver column type, quality rule and CDC setting, so it is unit-tested locally against the generator's column lists. `pipeline/silver.py` reads that spec and builds the Lakeflow tables. A second pure module (`lakehouse/expected.py`) replays the generator to compute what silver must contain; the workspace notebook `tests/databricks/check_silver.py` compares the two.

**Tech Stack:** Python 3.11 stdlib, pytest; Lakeflow Declarative Pipelines (`import dlt`): streaming tables, views with expectations, AUTO CDC (`create_auto_cdc_flow`, falling back to `apply_changes`), SCD Type 1 and 2, `dropDuplicatesWithinWatermark`, materialized views.

**Spec:** Design doc "Revenue Intelligence Lakehouse: design" (https://claude.ai/artifact/PCgNQsLqpuAW9j9fFiAJGi), sections "Data model: Silver" and "Data quality, testing and orchestration".

## Global Constraints

- Silver tables live in `orbit.silver` (catalog from pipeline configuration `catalog`, default `orbit`), written by the same pipeline as bronze (Free Edition allows one active pipeline per type).
- Silver files: `pipeline/silver.py` only; helper modules live in `lakehouse/` (on `sys.path` because the pipeline root folder is the repo root). Nothing else goes in `pipeline/`, because every file there runs as pipeline code.
- Currencies USD, EUR, GBP; regions NA, EMEA, APAC; segments SMB, MidMarket, Enterprise; metrics api_calls, storage_mb, seat_sessions.
- Money columns `decimal(18,2)`; FX `decimal(18,6)`; ids as strings except `customer_id` (int).
- A rule is a SQL boolean expression; a NULL result counts as a failure. Failing rows go to `orbit.silver.quarantine_<feed>` with an array column `_failed_rules`; they never reach the clean table.
- Usage dedup: `dropDuplicatesWithinWatermark(["event_id"])` with a 4-day watermark on `event_ts` (72 h lateness plus one day of file granularity).
- CDC: sequence by `change_ts`; subscriptions `op = 'D'` are deletes; duplicate `(key, change_ts)` records are dropped before CDC.

## Review Focus

1. A stale subscription change re-delivered after a newer one must not overwrite the newer state → Task 2 `test_expected_subscriptions_ignore_stale_copies`, checked in the workspace by `check_silver`.
2. A hard-deleted subscription must disappear from `silver.subscriptions` but keep its history rows in `subscriptions_history` → Task 2 `test_expected_subscriptions_exclude_deleted`.
3. An invoice with no currency must be quarantined together with its later PAID update, not half-loaded → Task 2 `test_expected_invoices_exclude_missing_currency`.
4. A late usage event (up to 72 h) must be kept, not dropped by the watermark → `check_silver` usage count equals distinct valid events.
5. Every generator column must have a silver type, or casting silently drops it → Task 1 `test_every_generator_column_has_a_type`.

---

### Task 1: Silver spec (types, rules, CDC settings)

**Files:** Create `lakehouse/__init__.py`, `lakehouse/silver_spec.py`; Test `tests/unit/test_silver_spec.py`

**Interfaces:**
- Produces `FeedSpec(bronze_table: str, columns: dict[str, str], rules: dict[str, str], cdc: CdcSpec | None)` and `CdcSpec(keys: list[str], sequence: str, delete_when: str | None, scd1_table: str | None, scd2_table: str | None)`; `FEEDS: dict[str, FeedSpec]` for all nine feeds; `quarantine_table(feed) -> str`.

- [ ] **Step 1: Write failing tests**: `test_every_generator_column_has_a_type` (columns of each CSV/XML feed equal the generator's `*_COLS`; usage_events equals the JSON keys), `test_rules_reference_known_columns`, `test_cdc_feeds` (subscriptions SCD1 + SCD2 with deletes; invoices and contracts SCD1; crm_accounts SCD2 into `dim_customer`), `test_types_are_valid_spark_types`.
- [ ] **Step 2:** `pytest tests/unit/test_silver_spec.py` → FAIL.
- [ ] **Step 3: Implement** `silver_spec.py`.
- [ ] **Step 4:** → PASS. **Step 5: Commit** "silver spec: types, rules, CDC settings".

### Task 2: Expected silver state from the generator

**Files:** Create `lakehouse/expected.py`; Test `tests/unit/test_expected.py`

**Interfaces:**
- Consumes `simulate_world`, `invoice_records_on`, `payment_records_on`, `usage_event_lines`, `generate_day`.
- Produces `expected_state(cfg, through: date) -> dict` with keys `subscriptions` (sid → {plan_id, status}), `subscription_versions` (int), `customers` (cid → {segment, industry}), `customer_versions` (int), `contracts` (contract_id → {plan_id, end_date, auto_renew}), `invoices` (invoice_id → status, valid currency only), `payments` (int, valid only), `usage_events` (int, distinct valid event ids landed from `live_start − raw_usage_days` through `through`).

- [ ] **Step 1: Write failing tests** (`n_customers=60`, small windows): `test_expected_subscriptions_ignore_stale_copies`, `test_expected_subscriptions_exclude_deleted`, `test_expected_invoices_exclude_missing_currency`, `test_usage_count_matches_written_files` (distinct valid event ids in files written by `generate_day` equal the expected count).
- [ ] **Step 2–4:** run → FAIL, implement, run → PASS. **Step 5: Commit** "expected silver state from the generator".

### Task 3: Silver pipeline

**Files:** Create `pipeline/silver.py`

- [ ] **Step 1: Implement** from `FEEDS`: per feed a typed view with `@dlt.expect_all(rules)` (warn, for UI metrics) and `_failed_rules`; a quarantine streaming table; a clean path that is a streaming table (usage_events with watermark dedup, payments with dedup, fx_rates, budget, usage_daily history) or an AUTO CDC target (subscriptions SCD1 + SCD2, invoices SCD1, contracts SCD1, dim_customer SCD2); `silver.usage_daily` as a materialized view = history summaries ∪ aggregated events.
- [ ] **Step 2: Syntax check** locally (`python -c "import ast; ast.parse(...)"`); full verification is Task 4 in the workspace. **Commit** "silver pipeline".

### Task 4: Workspace check and docs

**Files:** Create `tests/databricks/check_silver.py`; Modify `README.md`

- [ ] **Step 1: Implement** `check_silver`: rebuild `expected_state` with the dev settings (widgets) through the latest manifest date and compare: current subscriptions (plan, status), SCD2 version counts, current customers (segment, industry), contracts, invoice statuses, payments count, usage events count; bronze rows = clean + quarantine (+ duplicates) per feed; print `OK` or every mismatch.
- [ ] **Step 2: Run in the workspace** after a pipeline update: `OK`. Generate another day, update, rerun: `OK`. Update with no new files: counts unchanged.
- [ ] **Step 3:** README week 2 section. **Commit** "silver checks and docs".

**Week 2 done when:** local tests pass, the pipeline runs green with silver and quarantine tables, and `check_silver` reports OK after two consecutive days.
