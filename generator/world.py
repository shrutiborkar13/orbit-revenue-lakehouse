"""Replays Orbit Cloud's customers, contracts and subscriptions day by day.

Each day draws from its own random stream (seeded by the date), so day N's outcome never depends on how
many random numbers earlier days used, and simulating to any end date gives the same history prefix.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from generator.catalog import (
    ANNUAL_SHARE, COUNTRIES, INDUSTRIES, INDUSTRY_RENAMES, NAME_A, NAME_B, NAME_SUFFIX, OWNERS, PLAN_MIX,
    PLAN_ORDER, PLANS, REGION_MIX, SEGMENT_MIX, TRICKY_NAMES, add_months, currency_for, pick,
)
from generator.config import Config
from generator.rng import daterange, rng_for

# Daily probabilities per active subscription / customer.
P_UPGRADE = 0.0015
P_DOWNGRADE = 0.0008
P_CANCEL_MONTHLY = 0.0006
P_RENEW_ANNUAL = 0.85
P_REACTIVATE = 0.02 / 30
P_CRM_CHANGE = 0.0005
P_STALE_COPY = 0.01      # a stale earlier change re-delivered late (out-of-order for CDC)
P_HARD_DELETE = 0.05     # share of cancellations the billing system hard-deletes
INITIAL_SHARE = 0.7      # share of n_customers already live at history_start


@dataclass
class ChangeEvent:
    entity: str          # account | contract | subscription
    op: str              # I | U | D
    key: str
    change_ts: datetime
    record: dict
    land_date: date      # the day this record arrives in the landing folder

    def as_tuple(self):
        return (self.entity, self.op, self.key, self.change_ts, tuple(sorted(self.record.items())), self.land_date)


@dataclass
class World:
    customers: dict = field(default_factory=dict)       # customer_id -> current account record
    subscriptions: dict = field(default_factory=dict)   # subscription_id -> current record (deleted ones removed)
    contracts: dict = field(default_factory=dict)       # contract_id -> current record
    events: list = field(default_factory=list)
    sub_versions: dict = field(default_factory=dict)    # subscription_id -> [(effective_date, record or None)]
    events_by_day: dict = field(default_factory=dict)   # land_date -> [ChangeEvent]


def _ts(rng, day: date) -> datetime:
    return datetime.combine(day, time(), tzinfo=timezone.utc) + timedelta(seconds=rng.randrange(86400))


class _Sim:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.w = World()
        self.next_customer = 1001
        self.next_sub = 1
        self.last_event = {}   # (entity, key) -> last ChangeEvent

    # ---- emitting -------------------------------------------------------------------------------
    def emit(self, entity, op, key, ts, record, day):
        ev = ChangeEvent(entity, op, key, ts, dict(record), day)
        self.w.events.append(ev)
        self.w.events_by_day.setdefault(day, []).append(ev)
        self.last_event[(entity, key)] = ev
        return ev

    def emit_sub(self, rng, op, sub, ts, day):
        prev = self.last_event.get(("subscription", sub["subscription_id"]))
        self.emit("subscription", op, sub["subscription_id"], ts, sub, day)
        self.w.sub_versions.setdefault(sub["subscription_id"], []).append((day, None if op == "D" else dict(sub)))
        if prev is not None and op == "U" and rng.random() < P_STALE_COPY:
            # An older change re-delivered after the newer one: same record and timestamp as before.
            stale = ChangeEvent(prev.entity, prev.op, prev.key, prev.change_ts, dict(prev.record), day)
            self.w.events.append(stale)
            self.w.events_by_day[day].append(stale)

    # ---- entities -------------------------------------------------------------------------------
    def new_customer(self, rng, day, backdate_days=0):
        cid = self.next_customer
        self.next_customer += 1
        segment = pick(rng, SEGMENT_MIX)
        region = pick(rng, REGION_MIX)
        country = pick(rng, COUNTRIES[region])
        if rng.random() < 0.02:
            name = rng.choice(TRICKY_NAMES)
        else:
            name = f"{rng.choice(NAME_A)} {rng.choice(NAME_B)} {rng.choice(NAME_SUFFIX)}"
        signup = day - timedelta(days=backdate_days)
        ts = _ts(rng, day)
        account = {
            "customer_id": cid, "company_name": name, "industry": rng.choice(INDUSTRIES), "segment": segment,
            "region": region, "country": country, "currency": currency_for(country, region),
            "account_owner": rng.choice(OWNERS), "signup_date": signup, "updated_at": ts,
        }
        self.w.customers[cid] = account
        self.emit("account", "I", str(cid), ts, account, day)
        self.new_subscription(rng, account, day, signup, ts)

    def new_subscription(self, rng, account, day, start, ts):
        segment = account["segment"]
        plan = PLANS[pick(rng, PLAN_MIX[segment])]
        annual = rng.random() < ANNUAL_SHARE[segment]
        discount = Decimal(0) if segment == "SMB" else Decimal(5 * rng.randrange(0, 3 if segment == "MidMarket" else 6))
        sid = f"S{self.next_sub:07d}"
        cid_contract = f"C{self.next_sub:07d}"
        self.next_sub += 1
        end = ""
        if annual:
            end = add_months(start, 12) - timedelta(days=1)
            while end < day:
                end = add_months(end + timedelta(days=1), 12) - timedelta(days=1)
        sub = {
            "subscription_id": sid, "customer_id": account["customer_id"], "contract_id": cid_contract,
            "plan_id": plan.plan_id, "monthly_price_usd": plan.monthly_price_usd, "discount_pct": discount,
            "billing_frequency": "annual" if annual else "monthly", "currency": account["currency"],
            "status": "ACTIVE", "start_date": start, "cancel_date": "",
        }
        contract = {
            "contract_id": cid_contract, "customer_id": account["customer_id"], "subscription_id": sid,
            "plan_id": plan.plan_id, "start_date": start, "end_date": end, "term_months": 12 if annual else 1,
            "billing_frequency": sub["billing_frequency"], "auto_renew": True, "discount_pct": discount,
            "included_api_calls": plan.included_api_calls, "overage_per_1k_usd": plan.overage_per_1k_usd,
            "signed_date": start,
        }
        self.w.subscriptions[sid] = sub
        self.w.contracts[cid_contract] = contract
        self.emit_sub(rng, "I", sub, ts, day)
        self.emit("contract", "I", cid_contract, ts, contract, day)

    def change_plan(self, rng, sub, step, day):
        idx = PLAN_ORDER.index(sub["plan_id"]) + step
        if not 0 <= idx < len(PLAN_ORDER):
            return
        plan = PLANS[PLAN_ORDER[idx]]
        ts = _ts(rng, day)
        sub.update(plan_id=plan.plan_id, monthly_price_usd=plan.monthly_price_usd)
        self.emit_sub(rng, "U", sub, ts, day)
        contract = self.w.contracts[sub["contract_id"]]
        contract.update(plan_id=plan.plan_id, included_api_calls=plan.included_api_calls,
                        overage_per_1k_usd=plan.overage_per_1k_usd)
        self.emit("contract", "U", contract["contract_id"], ts, contract, day)

    def cancel(self, rng, sub, day):
        ts = _ts(rng, day)
        sub.update(status="CANCELLED", cancel_date=day)
        if rng.random() < P_HARD_DELETE:
            self.emit_sub(rng, "D", {"subscription_id": sub["subscription_id"]}, ts, day)
            del self.w.subscriptions[sub["subscription_id"]]
        else:
            self.emit_sub(rng, "U", sub, ts, day)
        contract = self.w.contracts[sub["contract_id"]]
        contract.update(auto_renew=False)
        self.emit("contract", "U", contract["contract_id"], ts, contract, day)

    def renew_or_end(self, rng, sub, day):
        contract = self.w.contracts[sub["contract_id"]]
        if rng.random() < P_RENEW_ANNUAL:
            contract["end_date"] = add_months(day + timedelta(days=1), 12) - timedelta(days=1)
            self.emit("contract", "U", contract["contract_id"], _ts(rng, day), contract, day)
        else:
            self.cancel(rng, sub, day)

    def crm_change(self, rng, account, day):
        ts = _ts(rng, day)
        renamed = INDUSTRY_RENAMES.get(account["industry"])
        if renamed and rng.random() < 0.5:
            account["industry"] = renamed
        else:
            order = ["SMB", "MidMarket", "Enterprise"]
            i = order.index(account["segment"])
            account["segment"] = order[min(i + 1, 2)] if (i == 0 or rng.random() < 0.7) and i < 2 else order[i - 1]
        account["updated_at"] = ts
        self.emit("account", "U", str(account["customer_id"]), ts, account, day)

    # ---- one simulated day ----------------------------------------------------------------------
    def step(self, day):
        cfg = self.cfg
        rng = rng_for(cfg.seed, "world", day.isoformat())
        span = (cfg.live_start - cfg.history_start).days or 1
        if day == cfg.history_start:
            for _ in range(int(cfg.n_customers * INITIAL_SHARE)):
                self.new_customer(rng, day, backdate_days=rng.randrange(1, 730))
        else:
            elapsed = (day - cfg.history_start).days
            target = round(cfg.n_customers * (INITIAL_SHARE + (1 - INITIAL_SHARE) * elapsed / span))
            while self.next_customer - 1001 < target:
                self.new_customer(rng, day)

        for sid in sorted(self.w.subscriptions):
            sub = self.w.subscriptions.get(sid)
            if sub is None or sub["status"] != "ACTIVE" or sub["start_date"] == day:
                continue
            contract = self.w.contracts[sub["contract_id"]]
            if sub["billing_frequency"] == "annual" and contract["end_date"] == day:
                self.renew_or_end(rng, sub, day)
                continue
            r = rng.random()
            if r < P_UPGRADE:
                self.change_plan(rng, sub, +1, day)
            elif r < P_UPGRADE + P_DOWNGRADE:
                self.change_plan(rng, sub, -1, day)
            elif r < P_UPGRADE + P_DOWNGRADE + P_CANCEL_MONTHLY and sub["billing_frequency"] == "monthly":
                self.cancel(rng, sub, day)

        active_customers = {s["customer_id"] for s in self.w.subscriptions.values() if s["status"] == "ACTIVE"}
        for cid in sorted(self.w.customers):
            account = self.w.customers[cid]
            r = rng.random()
            if cid in active_customers:
                if r < P_CRM_CHANGE:
                    self.crm_change(rng, account, day)
            elif r < P_REACTIVATE:
                self.new_subscription(rng, account, day, day, _ts(rng, day))


def simulate_world(cfg: Config, through: date) -> World:
    sim = _Sim(cfg)
    for day in daterange(cfg.history_start, through):
        sim.step(day)
    return sim.w


def events_on(world: World, day: date, entity: str) -> list[ChangeEvent]:
    return [e for e in world.events_by_day.get(day, []) if e.entity == entity]


def subscription_on(world: World, subscription_id: str, day: date) -> dict | None:
    """The subscription record in effect at the end of `day`, or None if not yet created or deleted."""
    current = None
    for eff, record in world.sub_versions.get(subscription_id, []):
        if eff > day:
            break
        current = record
    return current


def active_subscriptions_on(world: World, day: date) -> list[dict]:
    out = []
    for sid in sorted(world.sub_versions):
        rec = subscription_on(world, sid, day)
        if rec is not None and rec["status"] == "ACTIVE":
            out.append(rec)
    return out
