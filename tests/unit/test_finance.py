from datetime import date
from decimal import Decimal

from lakehouse.finance import (
    ar_bucket, bridge_category, dso, month_end, months_between_inclusive, recognize_evenly,
)


def test_month_end():
    assert month_end(date(2026, 2, 10)) == date(2026, 2, 28)
    assert month_end(date(2028, 2, 1)) == date(2028, 2, 29)
    assert month_end(date(2026, 12, 31)) == date(2026, 12, 31)


def test_months_between_inclusive():
    assert months_between_inclusive(date(2025, 11, 15), date(2026, 2, 3)) == [
        date(2025, 11, 1), date(2025, 12, 1), date(2026, 1, 1), date(2026, 2, 1)]


def test_bridge_categories():
    assert bridge_category(0, 100, had_before=False) == "new"
    assert bridge_category(0, 100, had_before=True) == "reactivation"
    assert bridge_category(100, 150, had_before=True) == "expansion"
    assert bridge_category(150, 100, had_before=True) == "contraction"
    assert bridge_category(100, 0, had_before=True) == "churn"
    assert bridge_category(100, 100, had_before=True) == "unchanged"
    assert bridge_category(0, 0, had_before=True) == "none"


def test_recognition_sums_to_amount():
    # Annual invoice starting mid-month spans 13 calendar months.
    parts = recognize_evenly(Decimal("1200.00"), date(2026, 3, 15), date(2027, 3, 14))
    assert len(parts) == 13
    assert sum(parts.values()) == Decimal("1200.00")
    assert parts[date(2026, 4, 1)] > parts[date(2026, 3, 1)]   # full month vs 17 days


def test_recognition_single_day_and_month():
    assert recognize_evenly(Decimal("10"), date(2026, 1, 1), date(2026, 1, 1)) == {date(2026, 1, 1): Decimal("10.00")}
    parts = recognize_evenly(Decimal("31"), date(2026, 1, 1), date(2026, 1, 31))
    assert parts == {date(2026, 1, 1): Decimal("31.00")}


def test_ar_buckets():
    assert ar_bucket(-5) == "current"
    assert ar_bucket(0) == "current"
    assert ar_bucket(1) == "1-30"
    assert ar_bucket(30) == "1-30"
    assert ar_bucket(31) == "31-60"
    assert ar_bucket(61) == "61-90"
    assert ar_bucket(91) == "90+"


def test_dso():
    assert dso(Decimal("3000"), Decimal("9000"), 30) == Decimal("10.0")
    assert dso(Decimal("100"), Decimal("0"), 30) is None
