import csv
import hashlib
import json
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path

from generator.backfill import backfill
from generator.config import load_config
from generator.generate_day import generate_day

CFG = load_config(n_customers=60, events_per_customer_day=20)
DAY = date(2026, 12, 3)
FEEDS = ["usage_events", "subscriptions", "invoices", "payments", "crm_accounts", "crm_contracts", "fx_rates"]


def _hashes(root: Path) -> dict:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def _rows(path: Path) -> int:
    if path.suffix == ".jsonl":
        return len(path.read_text().splitlines())
    if path.suffix == ".csv":
        with open(path, newline="", encoding="utf-8") as fh:
            return len(list(csv.DictReader(fh)))
    return len(list(ET.parse(path).getroot()))


def test_layout_and_manifest(tmp_path):
    counts = generate_day(DAY, str(tmp_path), CFG)
    manifest = json.loads((tmp_path / "_manifests" / f"dt={DAY}.json").read_text())
    assert manifest["feeds"] == counts
    for feed in FEEDS:
        files = list((tmp_path / feed / f"dt={DAY}").glob("part-00000.*"))
        assert len(files) == 1, feed
        assert _rows(files[0]) == counts[feed], feed
    assert counts["usage_events"] > 0 and counts["fx_rates"] == 3


def test_rerun_is_byte_identical(tmp_path):
    generate_day(DAY, str(tmp_path), CFG)
    first = _hashes(tmp_path)
    generate_day(DAY, str(tmp_path), CFG)
    assert _hashes(tmp_path) == first


def test_day_independent_of_generation_order(tmp_path):
    alone, seq = tmp_path / "alone", tmp_path / "seq"
    generate_day(DAY, str(alone), CFG)
    for d in (DAY - timedelta(days=2), DAY - timedelta(days=1), DAY):
        generate_day(d, str(seq), CFG)
    alone_hashes = _hashes(alone)
    seq_hashes = {k: v for k, v in _hashes(seq).items() if f"dt={DAY}" in k}
    assert alone_hashes == seq_hashes


def test_backfill_small_world(tmp_path):
    cfg = load_config(n_customers=50, events_per_customer_day=10,
                      history_start=date(2026, 9, 1), live_start=date(2026, 11, 1), raw_usage_days=7)
    backfill(str(tmp_path), cfg, progress=None)
    raw_days = sorted(p.name for p in (tmp_path / "usage_events").iterdir())
    daily_days = sorted(p.name for p in (tmp_path / "usage_daily").iterdir())
    assert raw_days == [f"dt={date(2026, 10, 25) + timedelta(days=i)}" for i in range(7)]
    assert daily_days[0] == "dt=2026-09-01" and daily_days[-1] == "dt=2026-10-24"
    assert [p.name for p in (tmp_path / "budget").iterdir()] == ["dt=2026-09-01"]
    assert len(list((tmp_path / "_manifests").iterdir())) == 61
    # backfill day equals the same day generated on its own
    alone = tmp_path / "alone"
    generate_day(date(2026, 10, 30), str(alone), cfg)
    for feed in FEEDS:
        a = (alone / feed / "dt=2026-10-30").glob("part-00000.*")
        b = (tmp_path / feed / "dt=2026-10-30").glob("part-00000.*")
        assert [p.read_bytes() for p in a] == [p.read_bytes() for p in b], feed
