import re

from generator import generate_day as gd
from lakehouse.silver_spec import FEEDS, USAGE_EVENT_COLUMNS, quarantine_table

GENERATOR_COLUMNS = {
    "subscriptions": gd.SUBSCRIPTION_COLS,
    "invoices": gd.INVOICE_COLS,
    "payments": gd.PAYMENT_COLS,
    "crm_accounts": gd.ACCOUNT_COLS,
    "crm_contracts": gd.CONTRACT_COLS,
    "usage_daily": gd.USAGE_DAILY_COLS,
    "fx_rates": gd.FX_COLS,
    "budget": gd.BUDGET_COLS,
    "usage_events": USAGE_EVENT_COLUMNS,
}
SPARK_TYPES = re.compile(r"^(string|int|bigint|date|timestamp|boolean|decimal\(\d+,\d+\))$")


def test_all_nine_feeds_present():
    assert set(FEEDS) == set(GENERATOR_COLUMNS)


def test_every_generator_column_has_a_type():
    for feed, cols in GENERATOR_COLUMNS.items():
        assert list(FEEDS[feed].columns) == list(cols), feed


def test_usage_event_columns_match_generator_json():
    import json
    from datetime import date
    from generator.config import load_config
    from generator.usage import usage_event_lines
    from generator.world import simulate_world
    cfg = load_config(n_customers=20, events_per_customer_day=10)
    world = simulate_world(cfg, date(2026, 12, 1))
    line = next(usage_event_lines(cfg, world, date(2026, 12, 1)))
    assert list(json.loads(line)) == USAGE_EVENT_COLUMNS


def test_types_are_valid_spark_types():
    for feed, spec in FEEDS.items():
        for col, typ in spec.columns.items():
            assert SPARK_TYPES.match(typ), (feed, col, typ)


def test_rules_reference_known_columns():
    for feed, spec in FEEDS.items():
        assert spec.rules, feed
        for name, expr in spec.rules.items():
            idents = set(re.findall(r"\b[a-z_][a-z0-9_]*\b", re.sub(r"'[^']*'", "", expr)))
            idents -= {"is", "not", "null", "and", "or", "in", "between"}
            assert idents <= set(spec.columns), (feed, name, idents - set(spec.columns))


def test_cdc_feeds():
    subs = FEEDS["subscriptions"].cdc
    assert subs.keys == ["subscription_id"] and subs.sequence == "change_ts"
    assert subs.delete_when == "op = 'D'"
    assert subs.scd1_table == "subscriptions" and subs.scd2_table == "subscriptions_history"
    assert FEEDS["invoices"].cdc.scd1_table == "invoices" and FEEDS["invoices"].cdc.scd2_table is None
    assert FEEDS["crm_contracts"].cdc.scd1_table == "contracts"
    acc = FEEDS["crm_accounts"].cdc
    assert acc.scd1_table is None and acc.scd2_table == "dim_customer"
    for feed in ("usage_events", "payments", "fx_rates", "budget", "usage_daily"):
        assert FEEDS[feed].cdc is None


def test_quarantine_names():
    assert quarantine_table("invoices") == "quarantine_invoices"
