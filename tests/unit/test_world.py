from datetime import date

import pytest

from generator.catalog import add_months, currency_for
from generator.config import load_config
from generator.world import active_subscriptions_on, events_on, simulate_world

CFG = load_config(n_customers=300)


@pytest.fixture(scope="module")
def world():
    return simulate_world(CFG, CFG.live_start)


def test_simulation_is_deterministic(world):
    again = simulate_world(CFG, CFG.live_start)
    assert [e.as_tuple() for e in again.events] == [e.as_tuple() for e in world.events]


def test_prefix_does_not_depend_on_end_date(world):
    short = simulate_world(CFG, date(2025, 9, 30))
    early = [e.as_tuple() for e in world.events if e.land_date <= date(2025, 9, 30)]
    assert [e.as_tuple() for e in short.events] == early


def test_customer_count_reaches_target_at_live_start(world):
    assert abs(len(world.customers) - 300) <= 6


def test_every_change_event_has_valid_op_and_ts(world):
    for e in world.events:
        assert e.entity in ("account", "contract", "subscription")
        assert e.op in ("I", "U", "D")
        assert e.change_ts.tzinfo is not None
        assert e.change_ts.date() <= e.land_date


def test_some_subscription_events_are_out_of_order(world):
    last_ts = {}
    out_of_order = 0
    for e in world.events:
        if e.entity != "subscription":
            continue
        if e.key in last_ts and e.change_ts < last_ts[e.key]:
            out_of_order += 1
        last_ts[e.key] = max(e.change_ts, last_ts.get(e.key, e.change_ts))
    assert out_of_order >= 1


def test_deletes_present(world):
    assert any(e.op == "D" and e.entity == "subscription" for e in world.events)


def test_currency_follows_region(world):
    for c in world.customers.values():
        assert c["currency"] == currency_for(c["country"], c["region"])


def test_events_on_filters_by_day(world):
    day = next(e.land_date for e in world.events
               if e.entity == "subscription" and e.land_date >= date(2026, 3, 1))
    evs = events_on(world, day, "subscription")
    assert evs and all(e.land_date == day and e.entity == "subscription" for e in evs)


def test_upgrades_downgrades_and_cancels_happen(world):
    sub_updates = [e for e in world.events if e.entity == "subscription" and e.op == "U"]
    statuses = {e.record["status"] for e in sub_updates}
    assert "CANCELLED" in statuses
    assert len(sub_updates) > 50


def test_active_subscriptions_on_live_start(world):
    active = active_subscriptions_on(world, CFG.live_start)
    assert 200 <= len(active) <= 320
    assert all(s["status"] == "ACTIVE" for s in active)


def test_add_months_clamps():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert add_months(date(2026, 11, 30), 3) == date(2027, 2, 28)
