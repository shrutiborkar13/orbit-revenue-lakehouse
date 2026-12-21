from datetime import date, timedelta
from decimal import Decimal

import pytest

from generator.config import load_config
from generator.world import simulate_world
from lakehouse.expected_gold import expected_gold, mrr_by_customer

CFG = load_config(n_customers=120, events_per_customer_day=10, history_start=date(2026, 1, 1),
                  live_start=date(2026, 9, 1), raw_usage_days=5)
THROUGH = date(2026, 9, 3)


@pytest.fixture(scope="module")
def gold():
    return expected_gold(CFG, THROUGH)


def test_bridge_balances_every_month(gold):
    for m, b in gold["bridge"].items():
        lhs = b["opening"] + b.get("new", 0) + b.get("reactivation", 0) + b.get("expansion", 0) \
            - b.get("contraction", 0) - b.get("churn", 0)
        assert lhs == b["closing"], m
        assert b["closing"] == gold["closing_mrr"][m]


def test_opening_equals_previous_closing(gold):
    months = gold["months"]
    for prev, cur in zip(months, months[1:]):
        assert gold["bridge"][cur]["opening"] == gold["closing_mrr"][prev]


def test_deferred_never_negative_and_ar_never_negative(gold):
    assert all(v >= 0 for v in gold["deferred"].values())
    assert all(v >= 0 for v in gold["open_ar"].values())
    assert any(v > 0 for v in gold["deferred"].values())


def test_revenue_and_billing_positive(gold):
    assert all(gold["recognized"][m] > 0 for m in gold["months"][1:-1])
    assert sum(gold["billed"].values()) > 0


def test_leakage_found(gold):
    assert gold["leaked_periods"] > 0


def test_deleted_subscription_churns():
    cfg = load_config(n_customers=300)
    world = simulate_world(cfg, cfg.live_start)
    deletes = [e for e in world.events if e.entity == "subscription" and e.op == "D"]
    assert deletes
    e = deletes[0]
    cid = None
    for ev in world.events:
        if ev.entity == "subscription" and ev.key == e.key and ev.op != "D":
            cid = ev.record["customer_id"]
            break
    before = mrr_by_customer(world, e.change_ts.date() - timedelta(days=1))
    after = mrr_by_customer(world, e.change_ts.date())
    assert before.get(cid, (Decimal(0),))[0] > after.get(cid, (Decimal(0),))[0]
