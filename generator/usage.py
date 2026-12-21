"""Product usage: daily rates per customer, raw JSON events (with mess) and daily summaries.

Event i of a customer-day is computed arithmetically from (customer, day, i), so late events from earlier
days can be re-created for today's file without generating those days in full.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Iterator

from generator.catalog import PLANS
from generator.config import Config
from generator.rng import daterange, rng_for
from generator.world import World, active_subscriptions_on

METRICS = ("api_calls", "storage_mb", "seat_sessions")
MAX_LATE_HOURS = 72
WEEKEND_FACTOR = 0.6


def _profile(cfg: Config, customer_id: int) -> tuple[float, float]:
    """(share of plan allowance used at history_start, monthly growth rate), fixed per customer."""
    rng = rng_for(cfg.seed, "usage-profile", customer_id)
    return rng.lognormvariate(-0.35, 0.35), rng.uniform(-0.01, 0.03)


def daily_rate(cfg: Config, sub: dict, day: date) -> dict[str, int]:
    """Usage totals for the subscription's customer on `day`, per metric (whole units)."""
    ratio, growth = _profile(cfg, sub["customer_id"])
    months = (day - cfg.history_start).days / 30.4
    factor = ratio * (1 + growth) ** months * (WEEKEND_FACTOR if day.weekday() >= 5 else 1.0)
    plan = PLANS[sub["plan_id"]]
    api = int(plan.included_api_calls / 30 * factor)
    return {
        "api_calls": api,
        "storage_mb": int(api / 40),
        "seat_sessions": max(1, int(math.sqrt(api) / 10)),
    }


def api_calls_between(cfg: Config, sub: dict, start: date, end: date) -> int:
    return sum(daily_rate(cfg, sub, d)["api_calls"] for d in daterange(start, end))


def _metric_for(i: int) -> str:
    r = i % 10
    return "storage_mb" if r == 0 else "seat_sessions" if r == 1 else "api_calls"


class _CustomerDay:
    """The ordered events of one customer on one day, computed on demand."""

    def __init__(self, cfg: Config, sub: dict, day: date, region: str):
        self.cfg, self.sub, self.day, self.region = cfg, sub, day, region
        rng = rng_for(cfg.seed, "usage-n", sub["customer_id"], day.isoformat())
        self.n = max(10, round(cfg.events_per_customer_day * rng.uniform(0.9, 1.1)))
        self.rate = daily_rate(cfg, sub, day)
        self.count = {m: 0 for m in METRICS}
        for i in range(self.n):
            self.count[_metric_for(i)] += 1
        late_rng = rng_for(cfg.seed, "usage-late", sub["customer_id"], day.isoformat())
        k = sum(1 for _ in range(self.n) if late_rng.random() < cfg.mess["late_events"])
        # index -> delay in hours
        self.late = {i: late_rng.randint(1, MAX_LATE_HOURS) for i in sorted(late_rng.sample(range(self.n), k))}

    def ts(self, i: int) -> datetime:
        start = datetime(self.day.year, self.day.month, self.day.day, tzinfo=timezone.utc)
        return start + timedelta(seconds=int((i + 0.5) * 86400 / self.n))

    def land_date(self, i: int) -> date:
        if i not in self.late:
            return self.day
        return max(self.day, (self.ts(i) + timedelta(hours=self.late[i])).date())

    def quantity(self, i: int) -> int:
        metric = _metric_for(i)
        k = self.count[metric]
        rank = (i // 10) if metric != "api_calls" else (i // 10) * 8 + (i % 10) - 2
        total = self.rate[metric]
        return total // k + (1 if rank < total % k else 0)

    def line(self, i: int) -> str:
        s = self.sub
        return (
            f'{{"event_id":"{s["customer_id"]}-{self.day:%Y%m%d}-{i:06d}","customer_id":{s["customer_id"]},'
            f'"subscription_id":"{s["subscription_id"]}","event_ts":"{self.ts(i):%Y-%m-%dT%H:%M:%SZ}",'
            f'"metric":"{_metric_for(i)}","quantity":{self.quantity(i)},"region":"{self.region}"}}'
        )


def usage_event_lines(cfg: Config, world: World, day: date) -> Iterator[str]:
    """Today's landing file: on-time events, late events from up to 3 days back, duplicates, malformed lines."""
    def region(sub):
        return world.customers[sub["customer_id"]]["region"]

    for back in range(math.ceil(MAX_LATE_HOURS / 24), 0, -1):
        prior = day - timedelta(days=back)
        if prior < cfg.history_start:
            continue
        for sub in active_subscriptions_on(world, prior):
            cd = _CustomerDay(cfg, sub, prior, region(sub))
            for i in cd.late:
                if cd.land_date(i) == day:
                    yield cd.line(i)
    for sub in active_subscriptions_on(world, day):
        cd = _CustomerDay(cfg, sub, day, region(sub))
        mess = rng_for(cfg.seed, "usage-mess", sub["customer_id"], day.isoformat())
        for i in range(cd.n):
            if cd.land_date(i) != day:
                continue
            line = cd.line(i)
            yield line
            if mess.random() < cfg.mess["duplicate_events"]:
                yield line
            if mess.random() < cfg.mess["malformed_events"]:
                yield line[: len(line) // 2] if mess.random() < 0.5 else line.replace(f'"customer_id":{sub["customer_id"]},', "")


def usage_daily_rows(cfg: Config, world: World, day: date) -> list[dict]:
    """Daily usage summaries, one row per customer and metric (used for history days)."""
    rows = []
    for sub in active_subscriptions_on(world, day):
        for metric, qty in daily_rate(cfg, sub, day).items():
            rows.append({"customer_id": sub["customer_id"], "subscription_id": sub["subscription_id"],
                         "usage_date": day, "metric": metric, "quantity": qty})
    return rows
