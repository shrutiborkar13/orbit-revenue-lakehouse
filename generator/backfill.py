"""Write every history day from history_start to the day before live_start.

Billing, CRM and FX for every day; raw usage events only for the last `raw_usage_days`; daily usage
summaries for the earlier days; the budget once, in the history_start folder.

    python -m generator.backfill --root ./out [--n-customers 500]
"""
from __future__ import annotations

import argparse
import json
from datetime import timedelta

from generator.config import Config, load_config
from generator.generate_day import generate_day
from generator.rng import daterange
from generator.world import simulate_world


def backfill(landing_root: str, cfg: Config, progress=print) -> dict[str, int]:
    last = cfg.live_start - timedelta(days=1)
    raw_from = cfg.live_start - timedelta(days=cfg.raw_usage_days)
    world = simulate_world(cfg, last)
    totals: dict[str, int] = {}
    for day in daterange(cfg.history_start, last):
        raw = day >= raw_from
        counts = generate_day(day, landing_root, cfg, include_raw_usage=raw, include_usage_daily=not raw,
                              world=world, include_budget=day == cfg.history_start)
        for feed, n in counts.items():
            totals[feed] = totals.get(feed, 0) + n
        if progress and (day.day == 1 or day == last):
            progress(f"{day.isoformat()} done")
    return totals


def main(argv=None):
    parser = argparse.ArgumentParser(description="Backfill Orbit Cloud history into the landing zone.")
    parser.add_argument("--root", required=True)
    parser.add_argument("--config")
    parser.add_argument("--n-customers", type=int)
    parser.add_argument("--events-per-customer-day", type=int)
    args = parser.parse_args(argv)
    cfg = load_config(args.config, n_customers=args.n_customers,
                      events_per_customer_day=args.events_per_customer_day)
    print(json.dumps(backfill(args.root, cfg)))


if __name__ == "__main__":
    main()
