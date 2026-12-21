"""Daily FX rates (USD per unit) and the annual budget by month, region and segment."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from generator.config import Config
from generator.rng import rng_for
from generator.world import World, active_subscriptions_on

ANCHORS = {"USD": Decimal("1"), "EUR": Decimal("1.08"), "GBP": Decimal("1.27")}
MAX_STEP = 0.004          # daily move, as a share of the previous rate (under the 0.5% limit after rounding)
BAND = Decimal("0.12")    # rates stay within +/-12% of the anchor
BUDGET_UPLIFT = 1.06      # plan targets 6% above the actual trend
REVENUE_PER_MRR = Decimal("1.05")  # usage overage adds ~5% on top of subscription revenue

_series_cache: dict = {}


def fx_rate(cfg: Config, day: date, currency: str) -> Decimal:
    """USD per one unit of `currency` on `day`. Days before history_start use the first day's rate."""
    if currency == "USD":
        return Decimal("1")
    key = (cfg.seed, cfg.history_start, currency)
    series = _series_cache.setdefault(key, [])
    anchor = ANCHORS[currency]
    index = max(0, (day - cfg.history_start).days)
    while len(series) <= index:
        d = cfg.history_start + timedelta(days=len(series))
        if not series:
            series.append(anchor)
            continue
        step = rng_for(cfg.seed, "fx", currency, d.isoformat()).uniform(-MAX_STEP, MAX_STEP)
        rate = series[-1] * (1 + Decimal(str(round(step, 6))))
        rate = min(max(rate, anchor * (1 - BAND)), anchor * (1 + BAND))
        series.append(rate.quantize(Decimal("0.000001")))
    return series[index]


def fx_rows_on(cfg: Config, day: date) -> list[dict]:
    return [{"rate_date": day, "currency": c, "usd_per_unit": fx_rate(cfg, day, c)} for c in cfg.currencies]


def _month_starts(first: date, last: date):
    d = first
    while d <= last:
        yield d
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def _mrr_by_cell(world: World, day: date) -> dict:
    totals: dict = {}
    for sub in active_subscriptions_on(world, day):
        account = world.customers[sub["customer_id"]]
        # Annual plans are priced per month too; paying upfront does not change MRR.
        mrr = sub["monthly_price_usd"] * (1 - sub["discount_pct"] / 100)
        cell = (account["region"], account["segment"])
        totals[cell] = totals.get(cell, Decimal(0)) + mrr
    return totals


def budget_rows(cfg: Config, world: World) -> list[dict]:
    """Budget for every month of live_start's year and the year before, per region x segment.

    Fits a straight line through actual MRR at history_start and the day before live_start, extends it
    to all 24 months, lifts it by BUDGET_UPLIFT and adds seeded noise of +/-4%.
    """
    first_day, last_day = cfg.history_start, cfg.live_start - timedelta(days=1)
    start_mrr, end_mrr = _mrr_by_cell(world, first_day), _mrr_by_cell(world, last_day)
    span_months = max(1, (last_day.year - first_day.year) * 12 + last_day.month - first_day.month)
    rows = []
    for month in _month_starts(date(cfg.live_start.year - 1, 1, 1), date(cfg.live_start.year, 12, 1)):
        offset = (month.year - first_day.year) * 12 + month.month - first_day.month
        for region in cfg.regions:
            for segment in cfg.segments:
                a = float(start_mrr.get((region, segment), 0)) or 1000.0
                b = float(end_mrr.get((region, segment), 0)) or a
                trend = max(a + (b - a) * offset / span_months, a * 0.5)
                noise = rng_for(cfg.seed, "budget", month.isoformat(), region, segment).uniform(-0.04, 0.04)
                budget_mrr = Decimal(str(round(trend * BUDGET_UPLIFT * (1 + noise), 2)))
                rows.append({
                    "month": month, "region": region, "segment": segment,
                    "budget_mrr_usd": budget_mrr,
                    "budget_revenue_usd": (budget_mrr * REVENUE_PER_MRR).quantize(Decimal("0.01")),
                })
    return rows
