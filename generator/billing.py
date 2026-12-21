"""Invoices and payments.

Monthly plans bill every month on the start date's day (clamped to month end). Annual plans bill 12 months
upfront on each anniversary. Every bill day also invoices last period's usage overage, except for ~3% of
customer-months where it is left off on purpose (revenue leakage for the gold layer to find).
"""
from __future__ import annotations

import calendar
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from generator.catalog import PLANS, add_months
from generator.config import Config
from generator.fx_budget import fx_rate
from generator.rng import rng_for
from generator.usage import api_calls_between
from generator.world import World, active_subscriptions_on

CENT = Decimal("0.01")
P_LEAK = 0.03
P_VOID = 0.01
P_FULL, P_PARTIAL = 0.85, 0.08   # remaining 7% never pay
MAX_PAY_DELAY = 45
MAX_VOID_DELAY = 5
METHODS = ["card", "ach", "wire"]


def bill_day(start: date, month: date) -> date:
    """The subscription's anniversary day within `month` (any date in that month)."""
    last = calendar.monthrange(month.year, month.month)[1]
    return date(month.year, month.month, min(start.day, last))


def true_overage_usd(api_calls: int, allowance: int, per_1k: Decimal) -> Decimal:
    return (Decimal(max(0, api_calls - allowance)) / 1000 * per_1k).quantize(CENT, ROUND_HALF_UP)


def _ts(day: date, seconds: int) -> datetime:
    return datetime.combine(day, time(), tzinfo=timezone.utc) + timedelta(seconds=seconds)


def _months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def _cache(world: World) -> dict:
    return world.__dict__.setdefault("_invoice_cache", {})


def issued_invoices(cfg: Config, world: World, day: date) -> list[dict]:
    """Invoices first issued on `day` (before voids). Keys starting with '_' are internal, not written."""
    return [inv for inv in billing_candidates(cfg, world, day) if not inv["_skipped"]]


def billing_candidates(cfg: Config, world: World, day: date) -> list[dict]:
    """Every subscription billed on `day`, including leaked overage-only months that produced no invoice."""
    cache = _cache(world)
    if day in cache:
        return cache[day]
    out = []
    if day >= cfg.history_start:
        for sub in active_subscriptions_on(world, day):
            start = sub["start_date"]
            if day < start or bill_day(start, day) != day:
                continue
            n = _months_between(start, day)
            annual = sub["billing_frequency"] == "annual"
            charge_sub = (not annual) or n % 12 == 0
            mrr_usd = sub["monthly_price_usd"] * (1 - sub["discount_pct"] / 100)
            sub_usd = mrr_usd * (12 if annual else 1) if charge_sub else Decimal(0)

            plan = PLANS[sub["plan_id"]]
            usage_start = add_months(start, n - 1) if n >= 1 else None
            if usage_start is not None and usage_start < cfg.history_start:
                usage_start = None
            calls = api_calls_between(cfg, sub, usage_start, day - timedelta(days=1)) if usage_start else 0
            true_over = true_overage_usd(calls, plan.included_api_calls, plan.overage_per_1k_usd)
            leaked = rng_for(cfg.seed, "leak", sub["subscription_id"], day.isoformat()).random() < P_LEAK
            over_usd = Decimal(0) if leaked else true_over
            if sub_usd == 0 and true_over == 0:
                continue

            currency = sub["currency"]
            rate = fx_rate(cfg, day, currency)
            sub_amt = (sub_usd / rate).quantize(CENT, ROUND_HALF_UP)
            over_amt = (over_usd / rate).quantize(CENT, ROUND_HALF_UP)
            period_end = (add_months(start, n + (12 if annual else 1)) - timedelta(days=1)) if charge_sub else None
            inv_id = f"INV-{day:%Y%m%d}-{sub['subscription_id']}"
            mess = rng_for(cfg.seed, "invoice-mess", inv_id)
            out.append({
                "invoice_id": inv_id, "customer_id": sub["customer_id"], "subscription_id": sub["subscription_id"],
                "invoice_date": day, "due_date": day + timedelta(days=30),
                "period_start": day if charge_sub else None, "period_end": period_end,
                "usage_period_start": usage_start, "usage_period_end": (day - timedelta(days=1)) if usage_start else None,
                "billing_frequency": sub["billing_frequency"],
                "currency": "" if mess.random() < cfg.mess["missing_currency"] else currency,
                "subscription_amount": sub_amt, "overage_amount": over_amt, "total_amount": sub_amt + over_amt,
                "status": "OPEN", "op": "I", "change_ts": _ts(day, 6 * 3600 + mess.randrange(3600)),
                "_currency": currency, "_true_overage_usd": true_over, "_allowance": plan.included_api_calls,
                "_skipped": sub_usd == 0 and over_usd == 0,
            })
    cache[day] = out
    return out


def _fate(cfg: Config, inv: dict) -> dict:
    rng = rng_for(cfg.seed, "invoice-fate", inv["invoice_id"])
    r = rng.random()
    kind = "full" if r < P_FULL else "partial" if r < P_FULL + P_PARTIAL else "none"
    void_delay = rng.randint(1, MAX_VOID_DELAY) if rng.random() < P_VOID else None
    pay_delay = rng.randint(0, MAX_PAY_DELAY)
    if void_delay is not None:
        pay_delay = max(pay_delay, void_delay + 1)
    return {"kind": kind, "pay_delay": pay_delay, "void_delay": void_delay,
            "share": Decimal(str(round(rng.uniform(0.4, 0.9), 2))), "method": rng.choice(METHODS),
            "seconds": rng.randrange(86400)}


def _public(inv: dict) -> dict:
    return {k: v for k, v in inv.items() if not k.startswith("_")}


def invoice_records_on(cfg: Config, world: World, day: date) -> list[dict]:
    """Invoice change records landing on `day`: new invoices, voids with re-issues, PAID status updates."""
    out = [_public(inv) for inv in issued_invoices(cfg, world, day)]
    for back in range(1, MAX_PAY_DELAY + 1):
        for inv in issued_invoices(cfg, world, day - timedelta(days=back)):
            fate = _fate(cfg, inv)
            if fate["void_delay"] == back:
                ts = _ts(day, fate["seconds"])
                out.append(_public(inv) | {"status": "VOID", "op": "U", "change_ts": ts})
                out.append(_public(inv) | {"invoice_id": inv["invoice_id"] + "-R", "status": "OPEN", "op": "I",
                                           "change_ts": ts + timedelta(seconds=1)})
            if fate["kind"] == "full" and fate["pay_delay"] == back:
                target = inv["invoice_id"] + ("-R" if fate["void_delay"] is not None else "")
                out.append(_public(inv) | {"invoice_id": target, "status": "PAID", "op": "U",
                                           "change_ts": _ts(day, fate["seconds"]) + timedelta(seconds=2)})
    return out


def payment_records_on(cfg: Config, world: World, day: date) -> list[dict]:
    out = []
    for back in range(0, MAX_PAY_DELAY + 1):
        for inv in issued_invoices(cfg, world, day - timedelta(days=back)):
            fate = _fate(cfg, inv)
            if fate["kind"] == "none" or fate["pay_delay"] != back:
                continue
            amount = inv["total_amount"] if fate["kind"] == "full" else (inv["total_amount"] * fate["share"]).quantize(CENT)
            out.append({
                "payment_id": f"PAY-{inv['invoice_id'][4:]}",
                "invoice_id": inv["invoice_id"] + ("-R" if fate["void_delay"] is not None else ""),
                "customer_id": inv["customer_id"], "payment_date": day, "currency": inv["_currency"],
                "amount": amount, "method": fate["method"],
            })
    rng = rng_for(cfg.seed, "unmatched-payments", day.isoformat())
    # Pick payers from today's payments only, so the result never depends on how far the world was simulated.
    payers = sorted({p["customer_id"] for p in out})
    for n in range(sum(1 for _ in out if rng.random() < cfg.mess["unmatched_payments"])):
        out.append({
            "payment_id": f"PAY-X-{day:%Y%m%d}-{n:03d}", "invoice_id": f"INV-UNKNOWN-{rng.randrange(10**6):06d}",
            "customer_id": rng.choice(payers), "payment_date": day, "currency": "USD",
            "amount": Decimal(rng.randrange(5000, 500000)) / 100, "method": "wire",
        })
    return out
