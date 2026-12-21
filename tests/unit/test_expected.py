import json
from datetime import date, timedelta

import pytest

from generator.config import load_config
from generator.generate_day import generate_day
from generator.rng import daterange
from generator.world import simulate_world
from lakehouse.expected import expected_state, invoice_final_records

CFG = load_config(n_customers=60, events_per_customer_day=10, history_start=date(2026, 6, 1),
                  live_start=date(2026, 12, 1), raw_usage_days=3)
THROUGH = date(2026, 12, 2)


@pytest.fixture(scope="module")
def state():
    return expected_state(CFG, THROUGH)


@pytest.fixture(scope="module")
def world():
    return simulate_world(CFG, THROUGH)


def test_expected_subscriptions_ignore_stale_copies(state, world):
    # The newest change per subscription wins, even when an older change was re-delivered later.
    latest = {}
    for e in world.events:
        if e.entity == "subscription" and (e.key not in latest or e.change_ts > latest[e.key].change_ts):
            latest[e.key] = e
    for sid, rec in state["subscriptions"].items():
        assert latest[sid].op != "D"
        assert rec == {"plan_id": latest[sid].record["plan_id"], "status": latest[sid].record["status"]}


def test_expected_subscriptions_exclude_deleted(world):
    cfg = load_config(n_customers=300)
    w = simulate_world(cfg, cfg.live_start)
    st = expected_state(cfg, cfg.live_start, include_usage=False)
    deleted = {e.key for e in w.events if e.entity == "subscription" and e.op == "D"}
    assert deleted
    assert not deleted & set(st["subscriptions"])


def test_versions_count_distinct_changes(state, world):
    subs = {(e.key, e.change_ts) for e in world.events if e.entity == "subscription" and e.op != "D"}
    assert state["subscription_versions"] == len(subs)
    accounts = {(e.key, e.change_ts) for e in world.events if e.entity == "account"}
    assert state["customer_versions"] == len(accounts)


def test_expected_invoices_exclude_missing_currency():
    cfg = load_config(n_customers=300)
    world = simulate_world(cfg, date(2026, 6, 30))
    records = invoice_final_records(cfg, world, cfg.history_start, date(2026, 6, 30))
    st = expected_state(cfg, date(2026, 6, 30), include_usage=False)
    missing = {r["invoice_id"] for r in records.values() if r["currency"] == ""}
    assert missing, "expected some invoices without currency"
    assert not missing & set(st["invoices"])
    assert set(st["invoices"]) == {k for k, r in records.items() if r["currency"] != ""}


def test_usage_count_matches_written_files(tmp_path, state):
    ids = set()
    for day in daterange(CFG.live_start - timedelta(days=CFG.raw_usage_days), THROUGH):
        generate_day(day, str(tmp_path), CFG)
        for line in (tmp_path / "usage_events" / f"dt={day}" / "part-00000.jsonl").read_text().splitlines():
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("customer_id") is not None:
                ids.add(obj["event_id"])
    assert state["usage_events"] == len(ids)


def test_payments_and_contracts_present(state):
    assert state["payments"] > 0
    assert state["contracts"]
    assert all(set(v) == {"plan_id", "end_date", "auto_renew"} for v in state["contracts"].values())
