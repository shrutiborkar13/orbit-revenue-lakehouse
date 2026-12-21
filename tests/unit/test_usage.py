import json
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

import pytest

from generator.config import load_config
from generator.rng import daterange
from generator.usage import METRICS, api_calls_between, daily_rate, usage_daily_rows, usage_event_lines
from generator.world import active_subscriptions_on, simulate_world

CFG = load_config(n_customers=100, events_per_customer_day=50)
DAY = date(2026, 12, 1)   # the 1st, so late events reach back into November


@pytest.fixture(scope="module")
def world():
    return simulate_world(CFG, DAY + timedelta(days=4))


@pytest.fixture(scope="module")
def lines(world):
    return list(usage_event_lines(CFG, world, DAY))


def _parsed(lines):
    good, bad = [], 0
    for line in lines:
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            bad += 1
            continue
        if "customer_id" not in obj:
            bad += 1
            continue
        good.append(obj)
    return good, bad


def test_event_count_near_target(world, lines):
    target = len(active_subscriptions_on(world, DAY)) * CFG.events_per_customer_day
    assert abs(len(lines) - target) <= 0.05 * target


def test_duplicate_rate_near_half_percent(lines):
    good, _ = _parsed(lines)
    counts = Counter(e["event_id"] for e in good)
    dups = sum(c - 1 for c in counts.values())
    assert 0.002 <= dups / len(good) <= 0.009


def test_late_events_land_today_with_old_timestamp(lines):
    good, _ = _parsed(lines)
    day_start = datetime(DAY.year, DAY.month, DAY.day, tzinfo=timezone.utc)
    stamps = [datetime.fromisoformat(e["event_ts"].replace("Z", "+00:00")) for e in good]
    late = [t for t in stamps if t < day_start]
    assert late, "expected some late events"
    assert any(t.month == 11 for t in late)
    assert min(stamps) >= day_start - timedelta(hours=72)
    assert max(stamps) < day_start + timedelta(days=1)


def test_malformed_lines_exist_and_rest_parse(lines):
    good, bad = _parsed(lines)
    assert bad >= 1
    assert len(good) + bad == len(lines)


def test_event_quantities_sum_to_daily_rate(world):
    """Across all landing days, valid de-duplicated events for (customer, metric, event day) sum to the rate."""
    target_day = DAY + timedelta(days=1)
    totals = defaultdict(int)
    seen = set()
    for land in daterange(target_day, target_day + timedelta(days=3)):
        good, _ = _parsed(list(usage_event_lines(CFG, world, land)))
        for e in good:
            if e["event_id"] in seen or not e["event_ts"].startswith(target_day.isoformat()):
                continue
            seen.add(e["event_id"])
            totals[(e["customer_id"], e["metric"])] += e["quantity"]
    subs = active_subscriptions_on(world, target_day)
    assert subs
    for sub in subs:
        rate = daily_rate(CFG, sub, target_day)
        for metric in METRICS:
            assert totals[(sub["customer_id"], metric)] == rate[metric]


def test_daily_rows_match_rates(world):
    rows = usage_daily_rows(CFG, world, DAY)
    sub = active_subscriptions_on(world, DAY)[0]
    mine = {r["metric"]: r["quantity"] for r in rows if r["customer_id"] == sub["customer_id"]}
    assert mine == daily_rate(CFG, sub, DAY)


def test_api_calls_between_sums_daily_rates(world):
    sub = active_subscriptions_on(world, DAY)[0]
    start, end = date(2026, 11, 1), date(2026, 11, 30)
    expected = sum(daily_rate(CFG, sub, d)["api_calls"] for d in daterange(start, end))
    assert api_calls_between(CFG, sub, start, end) == expected
