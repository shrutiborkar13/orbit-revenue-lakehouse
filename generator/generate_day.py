"""Write one simulated day of every feed to the landing zone, plus a manifest of row counts.

    python -m generator.generate_day --date 2026-12-01 --root ./out [--n-customers 500]
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from generator.billing import invoice_records_on, payment_records_on
from generator.config import Config, load_config
from generator.fx_budget import budget_rows, fx_rows_on
from generator.usage import usage_daily_rows, usage_event_lines
from generator.world import World, events_on, simulate_world
from generator.writers import write_csv, write_jsonl, write_xml

CHANGE_COLS = ["op", "change_ts"]
SUBSCRIPTION_COLS = ["subscription_id", "customer_id", "contract_id", "plan_id", "monthly_price_usd", "discount_pct",
                     "billing_frequency", "currency", "status", "start_date", "cancel_date"] + CHANGE_COLS
INVOICE_COLS = ["invoice_id", "customer_id", "subscription_id", "invoice_date", "due_date", "period_start",
                "period_end", "usage_period_start", "usage_period_end", "billing_frequency", "currency",
                "subscription_amount", "overage_amount", "total_amount", "status"] + CHANGE_COLS
PAYMENT_COLS = ["payment_id", "invoice_id", "customer_id", "payment_date", "currency", "amount", "method"]
ACCOUNT_COLS = ["customer_id", "company_name", "industry", "segment", "region", "country", "currency",
                "account_owner", "signup_date", "updated_at"] + CHANGE_COLS
CONTRACT_COLS = ["contract_id", "customer_id", "subscription_id", "plan_id", "start_date", "end_date", "term_months",
                 "billing_frequency", "auto_renew", "discount_pct", "included_api_calls", "overage_per_1k_usd",
                 "signed_date"] + CHANGE_COLS
USAGE_DAILY_COLS = ["customer_id", "subscription_id", "usage_date", "metric", "quantity"]
FX_COLS = ["rate_date", "currency", "usd_per_unit"]
BUDGET_COLS = ["month", "region", "segment", "budget_mrr_usd", "budget_revenue_usd"]


def _path(root: str, feed: str, day: date, ext: str) -> str:
    return str(Path(root) / feed / f"dt={day.isoformat()}" / f"part-00000.{ext}")


def _change_rows(world: World, day: date, entity: str) -> list[dict]:
    return [e.record | {"op": e.op, "change_ts": e.change_ts} for e in events_on(world, day, entity)]


def generate_day(sim_date: date, landing_root: str, cfg: Config, include_raw_usage: bool = True,
                 include_usage_daily: bool = False, world: World | None = None,
                 include_budget: bool = False) -> dict[str, int]:
    world = world or simulate_world(cfg, sim_date)
    d = sim_date
    counts: dict[str, int] = {}
    if include_raw_usage:
        counts["usage_events"] = write_jsonl(_path(landing_root, "usage_events", d, "jsonl"),
                                             usage_event_lines(cfg, world, d))
    if include_usage_daily:
        counts["usage_daily"] = write_csv(_path(landing_root, "usage_daily", d, "csv"),
                                          usage_daily_rows(cfg, world, d), USAGE_DAILY_COLS)
    counts["subscriptions"] = write_csv(_path(landing_root, "subscriptions", d, "csv"),
                                        _change_rows(world, d, "subscription"), SUBSCRIPTION_COLS)
    counts["invoices"] = write_csv(_path(landing_root, "invoices", d, "csv"),
                                   invoice_records_on(cfg, world, d), INVOICE_COLS)
    counts["payments"] = write_csv(_path(landing_root, "payments", d, "csv"),
                                   payment_records_on(cfg, world, d), PAYMENT_COLS)
    counts["crm_accounts"] = write_xml(_path(landing_root, "crm_accounts", d, "xml"), "accounts", "account",
                                       _change_rows(world, d, "account"), ACCOUNT_COLS)
    counts["crm_contracts"] = write_xml(_path(landing_root, "crm_contracts", d, "xml"), "contracts", "contract",
                                        _change_rows(world, d, "contract"), CONTRACT_COLS)
    counts["fx_rates"] = write_csv(_path(landing_root, "fx_rates", d, "csv"), fx_rows_on(cfg, d), FX_COLS)
    if include_budget:
        counts["budget"] = write_csv(_path(landing_root, "budget", d, "csv"), budget_rows(cfg, world), BUDGET_COLS)

    manifest = Path(landing_root) / "_manifests" / f"dt={d.isoformat()}.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps({"sim_date": d.isoformat(), "feeds": counts}, indent=2, sort_keys=True) + "\n")
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate one simulated day of Orbit Cloud data.")
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    parser.add_argument("--root", required=True, help="landing root, e.g. /Volumes/orbit/landing/files")
    parser.add_argument("--config")
    parser.add_argument("--n-customers", type=int)
    parser.add_argument("--events-per-customer-day", type=int)
    args = parser.parse_args(argv)
    cfg = load_config(args.config, n_customers=args.n_customers,
                      events_per_customer_day=args.events_per_customer_day)
    counts = generate_day(args.date, args.root, cfg)
    print(json.dumps({"sim_date": args.date.isoformat(), "feeds": counts}))


if __name__ == "__main__":
    main()
