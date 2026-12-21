from datetime import date, timedelta
from decimal import Decimal

import pytest

from generator.config import load_config
from generator.fx_budget import budget_rows, fx_rate, fx_rows_on
from generator.rng import daterange
from generator.world import simulate_world

CFG = load_config(n_customers=300)


def test_three_rates_per_day_usd_is_one():
    rows = fx_rows_on(CFG, date(2026, 3, 2))
    assert [r["currency"] for r in rows] == ["USD", "EUR", "GBP"]
    assert rows[0]["usd_per_unit"] == Decimal("1")


def test_fx_daily_step_bounded():
    for ccy, anchor in (("EUR", Decimal("1.08")), ("GBP", Decimal("1.27"))):
        prev = None
        for day in daterange(CFG.history_start, date(2026, 12, 31)):
            rate = fx_rate(CFG, day, ccy)
            assert abs(rate - anchor) <= anchor * Decimal("0.12")
            if prev is not None:
                assert abs(rate - prev) <= prev * Decimal("0.005")
            prev = rate


def test_fx_deterministic_and_order_independent():
    late = fx_rate(load_config(n_customers=300), date(2026, 11, 3), "EUR")
    cfg2 = load_config(n_customers=300)
    fx_rate(cfg2, date(2025, 7, 1), "EUR")
    assert fx_rate(cfg2, date(2026, 11, 3), "EUR") == late


@pytest.fixture(scope="module")
def budget():
    world = simulate_world(CFG, CFG.live_start - timedelta(days=1))
    return budget_rows(CFG, world)


def test_budget_grain_complete(budget):
    assert len(budget) == 24 * 3 * 3
    keys = {(r["month"], r["region"], r["segment"]) for r in budget}
    assert len(keys) == 216
    assert min(r["month"] for r in budget) == date(2025, 1, 1)
    assert max(r["month"] for r in budget) == date(2026, 12, 1)


def test_budget_positive(budget):
    assert all(r["budget_mrr_usd"] > 0 and r["budget_revenue_usd"] > r["budget_mrr_usd"] for r in budget)
