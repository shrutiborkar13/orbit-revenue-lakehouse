"""Reference finance numbers computed straight from the generator, independently of the gold SQL.

The workspace check compares these monthly totals with the gold tables. Rules come from lakehouse/finance.py
and follow what silver holds: newest change per key by change_ts, invoices without a valid currency left out.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from generator.billing import payment_records_on
from generator.catalog import PLANS, add_months
from generator.usage import daily_rate
from generator.world import subscription_on
from generator.config import Config
from generator.fx_budget import fx_rate
from generator.rng import daterange
from generator.world import World, simulate_world
from lakehouse.expected import CURRENCIES, _valid_invoice_finals
from lakehouse.finance import bridge_category, month_end, months_between_inclusive, recognize_evenly

ZERO = Decimal(0)


def _end_ts(d: date) -> datetime:
    return datetime.combine(d, time(23, 59, 59), tzinfo=timezone.utc)


def _state_as_of(world: World, entity: str, ts: datetime) -> dict:
    """Newest record per key with change_ts <= ts (deleted keys removed), as SCD2 'as of' returns it."""
    latest: dict = {}
    for e in world.events:
        if e.entity == entity and e.change_ts <= ts and (e.key not in latest or e.change_ts > latest[e.key].change_ts):
            latest[e.key] = e
    return {k: e.record for k, e in latest.items() if e.op != "D"}


def mrr_by_customer(world: World, as_of: date) -> dict[int, tuple[Decimal, tuple]]:
    """customer_id -> (MRR in USD, (region, segment)) at the end of `as_of`."""
    ts = _end_ts(as_of)
    subs = _state_as_of(world, "subscription", ts)
    accounts = {int(k): r for k, r in _state_as_of(world, "account", ts).items()}
    out: dict = {}
    for s in subs.values():
        if s["status"] != "ACTIVE":
            continue
        mrr = s["monthly_price_usd"] * (1 - s["discount_pct"] / 100)
        cid = s["customer_id"]
        acc = accounts.get(cid)
        cell = (acc["region"], acc["segment"]) if acc else (None, None)
        total = out.get(cid, (ZERO, cell))[0] + mrr
        out[cid] = (total, cell)
    return out


def _usd(cfg: Config, amount: Decimal, inv: dict) -> Decimal:
    return amount * fx_rate(cfg, inv["invoice_date"], inv["currency"])


def expected_gold(cfg: Config, through: date) -> dict:
    world = simulate_world(cfg, through)
    months = months_between_inclusive(cfg.history_start, through)

    # ---- MRR and bridge ----
    mrr = {m: mrr_by_customer(world, min(month_end(m), through)) for m in months}
    closing = {m: sum((v[0] for v in mrr[m].values()), ZERO) for m in months}
    bridge = {}
    seen: set = set()
    for i, m in enumerate(months):
        cur = mrr[m]
        if i == 0:
            seen |= {c for c, v in cur.items() if v[0] > 0}
            continue
        prev = mrr[months[i - 1]]
        totals = defaultdict(lambda: ZERO)
        for cid in set(cur) | set(prev):
            p, c = (prev.get(cid, (ZERO, None))[0], cur.get(cid, (ZERO, None))[0])
            cat = bridge_category(p, c, had_before=cid in seen)
            totals["opening"] += p
            totals["closing"] += c
            if cat in ("new", "reactivation", "expansion"):
                totals[cat] += c - p
            elif cat in ("contraction", "churn"):
                totals[cat] += p - c
        seen |= {c for c, v in cur.items() if v[0] > 0}
        bridge[m] = dict(totals)

    # ---- revenue, billing, deferred, AR ----
    invoices = {k: r for k, r in _valid_invoice_finals(cfg, world, cfg.history_start, through).items()
                if r["status"] != "VOID"}
    recognized = defaultdict(lambda: ZERO)
    billed = defaultdict(lambda: ZERO)
    schedule = {}
    for inv_id, inv in invoices.items():
        parts = defaultdict(lambda: ZERO)
        if inv["period_start"] and inv["subscription_amount"] > 0:
            for m, a in recognize_evenly(_usd(cfg, inv["subscription_amount"], inv), inv["period_start"], inv["period_end"]).items():
                parts[m] += a
        if inv["usage_period_start"] and inv["overage_amount"] > 0:
            for m, a in recognize_evenly(_usd(cfg, inv["overage_amount"], inv), inv["usage_period_start"], inv["usage_period_end"]).items():
                parts[m] += a
        schedule[inv_id] = parts
        for m, a in parts.items():
            recognized[m] += a
        billed[date(inv["invoice_date"].year, inv["invoice_date"].month, 1)] += _usd(cfg, inv["total_amount"], inv)

    paid = defaultdict(list)   # invoice_id -> [(date, amount)]
    for day in daterange(cfg.history_start, through):
        for p in payment_records_on(cfg, world, day):
            if p["amount"] > 0 and p["currency"] in CURRENCIES:
                paid[p["invoice_id"]].append((p["payment_date"], p["amount"]))

    deferred, open_ar = {}, {}
    for m in months:
        end = min(month_end(m), through)
        d_total, ar_total = ZERO, ZERO
        for inv_id, inv in invoices.items():
            if inv["invoice_date"] > end:
                continue
            billed_usd = _usd(cfg, inv["total_amount"], inv)
            rec_to_date = sum((a for mm, a in schedule[inv_id].items() if mm <= m), ZERO)
            d_total += billed_usd - rec_to_date
            paid_amt = sum((a for pd, a in paid.get(inv_id, []) if pd <= end), ZERO)
            ar_total += max(ZERO, inv["total_amount"] - paid_amt) * fx_rate(cfg, inv["invoice_date"], inv["currency"])
        deferred[m] = d_total
        open_ar[m] = ar_total

    # ---- leakage: overage owed on actual usage but not on a valid invoice ----
    leaked = leaked_periods(cfg, world, through, invoices)

    return {
        "months": [m.isoformat() for m in months],
        "closing_mrr": {m.isoformat(): v for m, v in closing.items()},
        "bridge": {m.isoformat(): v for m, v in bridge.items()},
        "recognized": {m.isoformat(): recognized[m] for m in months},
        "billed": {m.isoformat(): billed[m] for m in months},
        "deferred": {m.isoformat(): v for m, v in deferred.items()},
        "open_ar": {m.isoformat(): v for m, v in open_ar.items()},
        "leaked_periods": len(leaked),
        "leaked": leaked,
    }


def _timelines(world: World) -> dict:
    """subscription_id -> [(change_ts, record or None for a delete)] sorted by change_ts, as SCD2 history holds it."""
    out: dict = {}
    for e in world.events:
        if e.entity == "subscription":
            out.setdefault(e.key, []).append((e.change_ts, None if e.op == "D" else e.record))
    for v in out.values():
        v.sort(key=lambda x: x[0])
    return out


def _as_of(timeline: list, ts: datetime):
    current = None
    for change_ts, record in timeline:
        if change_ts > ts:
            break
        current = record
    return current


def leaked_periods(cfg: Config, world: World, through: date, invoices: dict) -> set:
    """Billing periods where overage was owed on actual usage but no valid invoice charged any overage.

    Same rule as gold.usage_leakage: every monthly anniversary from the subscription start, usage period =
    previous anniversary to the day before the bill day (from history_start), plan and status as of the end
    of the bill day, usage = what the customer actually used each day (the plan in effect that day).
    """
    by_period = {(r["subscription_id"], r["usage_period_start"]): r for r in invoices.values() if r["usage_period_start"]}
    leaked = set()
    for sid, timeline in _timelines(world).items():
        start = next(r["start_date"] for _, r in timeline if r)
        n = 1
        while (bill := add_months(start, n)) <= through:
            usage_start = add_months(start, n - 1)
            n += 1
            if usage_start < cfg.history_start:
                continue
            sub = _as_of(timeline, _end_ts(bill))
            if not sub or sub["status"] != "ACTIVE":
                continue
            calls = 0
            for d in daterange(usage_start, bill - timedelta(days=1)):
                day_sub = subscription_on(world, sid, d)
                if day_sub and day_sub["status"] == "ACTIVE":
                    calls += daily_rate(cfg, day_sub, d)["api_calls"]
            plan = PLANS[sub["plan_id"]]
            owed = (Decimal(max(0, calls - plan.included_api_calls)) / 1000 * plan.overage_per_1k_usd).quantize(Decimal("0.01"))
            inv = by_period.get((sid, usage_start))
            if owed > Decimal("0.01") and (inv is None or inv["overage_amount"] == 0):
                leaked.add((sid, usage_start.isoformat()))
    return leaked
