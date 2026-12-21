"""Finance rules shared by the reference calculations and documented for the gold SQL.

These are the written-down definitions from the design doc, as code with tests. The gold SQL implements the
same rules; tests/databricks/check_gold.py compares the two.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def month_end(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def months_between_inclusive(first: date, last: date) -> list[date]:
    """First day of every month from first's month to last's month."""
    out, d = [], date(first.year, first.month, 1)
    while d <= last:
        out.append(d)
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


def bridge_category(prev: float, cur: float, had_before: bool) -> str:
    """Which MRR bridge line a customer's month-over-month change belongs to."""
    if prev == 0 and cur == 0:
        return "none"
    if prev == 0:
        return "reactivation" if had_before else "new"
    if cur == 0:
        return "churn"
    if cur > prev:
        return "expansion"
    if cur < prev:
        return "contraction"
    return "unchanged"


def recognize_evenly(amount: Decimal, start: date, end: date) -> dict[date, Decimal]:
    """Spread `amount` evenly per day over start..end (inclusive), summed per calendar month.

    Each month gets amount x days_in_month / total_days, rounded to cents; the last month takes the rounding
    remainder so the parts always add back to the amount.
    """
    total_days = (end - start).days + 1
    parts: dict[date, Decimal] = {}
    d = start
    while d <= end:
        stop = min(end, month_end(d))
        days = (stop - d).days + 1
        parts[date(d.year, d.month, 1)] = (amount * days / total_days).quantize(CENT, ROUND_HALF_UP)
        d = stop + timedelta(days=1)
    last = max(parts)
    parts[last] += amount.quantize(CENT, ROUND_HALF_UP) - sum(parts.values())
    return parts


def ar_bucket(days_past_due: int) -> str:
    if days_past_due <= 0:
        return "current"
    if days_past_due <= 30:
        return "1-30"
    if days_past_due <= 60:
        return "31-60"
    if days_past_due <= 90:
        return "61-90"
    return "90+"


def dso(open_ar: Decimal, revenue: Decimal, days_in_period: int) -> Decimal | None:
    """Days sales outstanding: how many days of revenue are still unpaid."""
    if revenue == 0:
        return None
    return (open_ar / revenue * days_in_period).quantize(Decimal("0.1"), ROUND_HALF_UP)
