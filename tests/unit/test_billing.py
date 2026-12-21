from datetime import date, timedelta
from decimal import Decimal

import pytest

from generator.billing import bill_day, billing_candidates, invoice_records_on, issued_invoices, payment_records_on, true_overage_usd
from generator.config import load_config
from generator.rng import daterange
from generator.world import simulate_world

CFG = load_config(n_customers=300)
START, END = date(2026, 5, 1), date(2026, 10, 31)


@pytest.fixture(scope="module")
def world():
    return simulate_world(CFG, END + timedelta(days=60))


@pytest.fixture(scope="module")
def invoices(world):
    out = []
    for d in daterange(START, END):
        out.extend(invoice_records_on(CFG, world, d))
    return out


@pytest.fixture(scope="module")
def payments(world):
    out = []
    for d in daterange(START, END + timedelta(days=50)):
        out.extend(payment_records_on(CFG, world, d))
    return out


def test_anniversary_clamps_to_month_end():
    assert bill_day(date(2026, 1, 31), date(2026, 2, 1)) == date(2026, 2, 28)
    assert bill_day(date(2026, 1, 31), date(2028, 2, 1)) == date(2028, 2, 29)
    assert bill_day(date(2026, 1, 31), date(2026, 3, 1)) == date(2026, 3, 31)
    assert bill_day(date(2026, 1, 15), date(2026, 4, 1)) == date(2026, 4, 15)


def test_total_equals_subscription_plus_overage(invoices):
    for inv in invoices:
        if inv["op"] == "I":
            assert inv["total_amount"] == inv["subscription_amount"] + inv["overage_amount"]
            assert inv["due_date"] == inv["invoice_date"] + timedelta(days=30)


def test_leakage_rate_about_three_percent(world):
    with_overage, leaked = 0, 0
    for d in daterange(START, END):
        for inv in billing_candidates(CFG, world, d):
            if inv["_true_overage_usd"] > 0:
                with_overage += 1
                leaked += inv["overage_amount"] == 0
    assert with_overage > 100
    assert 0.01 <= leaked / with_overage <= 0.06


def test_true_overage_zero_below_allowance(world):
    inv = next(i for d in daterange(START, END) for i in issued_invoices(CFG, world, d))
    assert true_overage_usd(0, inv["_allowance"], Decimal("0.4")) == 0


def test_void_has_reissue(invoices):
    voids = [i for i in invoices if i["status"] == "VOID"]
    assert voids
    ids = {i["invoice_id"] for i in invoices if i["op"] == "I"}
    for v in voids:
        assert v["op"] == "U"
        assert v["invoice_id"] + "-R" in ids


def test_missing_currency_rows_exist(world):
    rows = [i for d in daterange(CFG.history_start, END) for i in invoice_records_on(CFG, world, d)]
    assert any(i["currency"] == "" for i in rows)


def test_annual_subscription_billed_upfront(invoices):
    annual = [i for i in invoices if i["op"] == "I" and i["billing_frequency"] == "annual" and i["subscription_amount"] > 0]
    assert annual
    for inv in annual:
        months = (inv["period_end"].year - inv["period_start"].year) * 12 + inv["period_end"].month - inv["period_start"].month
        assert months in (11, 12)


def test_payments_never_exceed_invoice_except_unmatched(world, payments):
    totals = {}
    for d in daterange(CFG.history_start, END + timedelta(days=50)):
        for inv in invoice_records_on(CFG, world, d):
            if inv["op"] == "I":
                totals[inv["invoice_id"]] = inv["total_amount"]
    paid = {}
    for p in payments:
        if p["invoice_id"] in totals:
            paid[p["invoice_id"]] = paid.get(p["invoice_id"], 0) + p["amount"]
    assert paid
    for inv_id, amount in paid.items():
        assert amount <= totals[inv_id]


def test_unmatched_payments_reference_unknown_invoice(payments):
    unmatched = [p for p in payments if p["invoice_id"].startswith("INV-UNKNOWN")]
    assert unmatched
    assert 0.002 <= len(unmatched) / len(payments) <= 0.03


def test_paid_status_update_matches_full_payment(world, payments, invoices):
    paid_updates = {i["invoice_id"] for i in invoices if i["op"] == "U" and i["status"] == "PAID"}
    assert paid_updates
    paid_ids = {p["invoice_id"] for p in payments}
    assert paid_updates <= paid_ids
