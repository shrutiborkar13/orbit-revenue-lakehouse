"""What silver must contain, computed by replaying the generator.

The workspace check compares these numbers and states with the silver tables. Everything here follows the
silver rules: the newest change per key wins (by change_ts), deletes remove the key, rows failing a quality
rule (for example an invoice with no currency) are left out, duplicate usage events count once.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

from generator.billing import invoice_records_on, payment_records_on
from generator.config import Config
from generator.rng import daterange
from generator.usage import usage_event_lines
from generator.world import World, simulate_world

CURRENCIES = {"USD", "EUR", "GBP"}


def invoice_final_records(cfg: Config, world: World, first: date, last: date) -> dict:
    """Newest record per invoice_id (by change_ts) among all invoice records landed first..last."""
    final: dict = {}
    for day in daterange(first, last):
        for rec in invoice_records_on(cfg, world, day):
            old = final.get(rec["invoice_id"])
            if old is None or rec["change_ts"] > old["change_ts"]:
                final[rec["invoice_id"]] = rec
    return final


def _valid_invoice_finals(cfg: Config, world: World, first: date, last: date) -> dict:
    """Like invoice_final_records, but only over records that pass the silver rules."""
    final: dict = {}
    for day in daterange(first, last):
        for rec in invoice_records_on(cfg, world, day):
            if rec["currency"] not in CURRENCIES:
                continue
            old = final.get(rec["invoice_id"])
            if old is None or rec["change_ts"] > old["change_ts"]:
                final[rec["invoice_id"]] = rec
    return final


def _usage_event_count(cfg: Config, world: World, last: date) -> int:
    ids = set()
    first = max(cfg.history_start, cfg.live_start - timedelta(days=cfg.raw_usage_days))
    for day in daterange(first, last):
        for line in usage_event_lines(cfg, world, day):
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("customer_id") is not None:
                ids.add(obj["event_id"])
    return len(ids)


def _latest_by_ts(world: World, entity: str) -> dict:
    """Newest event per key by change_ts, the order CDC applies. Same-day events can carry timestamps
    out of order (like clock skew in a real source), so this can differ from the simulation's own state."""
    latest: dict = {}
    for e in world.events:
        if e.entity == entity and (e.key not in latest or e.change_ts > latest[e.key].change_ts):
            latest[e.key] = e
    return latest


def expected_state(cfg: Config, through: date, include_usage: bool = True) -> dict:
    world = simulate_world(cfg, through)
    sub_events = [e for e in world.events if e.entity == "subscription"]
    account_events = [e for e in world.events if e.entity == "account"]
    subs = {k: e.record for k, e in _latest_by_ts(world, "subscription").items() if e.op != "D"}
    customers = {int(k): e.record for k, e in _latest_by_ts(world, "account").items()}
    contracts = {k: e.record for k, e in _latest_by_ts(world, "contract").items()}
    invoices = _valid_invoice_finals(cfg, world, cfg.history_start, through)
    payments = sum(
        1 for day in daterange(cfg.history_start, through) for p in payment_records_on(cfg, world, day)
        if p["amount"] > 0 and p["currency"] in CURRENCIES
    )
    return {
        "through": through.isoformat(),
        "subscriptions": {sid: {"plan_id": s["plan_id"], "status": s["status"]} for sid, s in subs.items()},
        "subscription_versions": len({(e.key, e.change_ts) for e in sub_events if e.op != "D"}),
        "customers": {cid: {"segment": c["segment"], "industry": c["industry"]} for cid, c in customers.items()},
        "customer_versions": len({(e.key, e.change_ts) for e in account_events}),
        "contracts": {k: {"plan_id": c["plan_id"], "end_date": c["end_date"] or None, "auto_renew": c["auto_renew"]}
                      for k, c in contracts.items()},
        "invoices": {k: r["status"] for k, r in invoices.items()},
        "payments": payments,
        "usage_events": _usage_event_count(cfg, world, through) if include_usage else None,
    }
