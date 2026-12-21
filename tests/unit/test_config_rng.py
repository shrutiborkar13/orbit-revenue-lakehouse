from datetime import date

from generator.config import load_config
from generator.rng import daterange, rng_for


def test_defaults_match_spec():
    cfg = load_config()
    assert cfg.seed == 42
    assert cfg.n_customers == 8000
    assert cfg.events_per_customer_day == 250
    assert cfg.currencies == ("USD", "EUR", "GBP")
    assert cfg.regions == ("NA", "EMEA", "APAC")
    assert cfg.segments == ("SMB", "MidMarket", "Enterprise")
    assert cfg.history_start == date(2025, 6, 1)
    assert cfg.live_start == date(2026, 12, 1)
    assert cfg.raw_usage_days == 30
    assert cfg.mess["duplicate_events"] == 0.005
    assert cfg.mess["late_events"] == 0.02
    assert cfg.mess["malformed_events"] == 0.001
    assert cfg.mess["missing_currency"] == 0.002
    assert cfg.mess["unmatched_payments"] == 0.01


def test_overrides_apply():
    assert load_config(n_customers=50).n_customers == 50


def test_rng_same_keys_same_sequence():
    a = [rng_for(42, "x", 1).random() for _ in range(3)]
    b = [rng_for(42, "x", 1).random() for _ in range(3)]
    assert a == b


def test_rng_different_keys_differ():
    assert rng_for(42, "x", 1).random() != rng_for(42, "x", 2).random()
    assert rng_for(42, "x", 1).random() != rng_for(43, "x", 1).random()


def test_rng_stable_across_processes():
    # Value recorded on first run; guards against using Python's salted hash().
    assert rng_for(42, "x", 1).random() == 0.06194723799315349


def test_daterange_inclusive():
    days = list(daterange(date(2026, 2, 27), date(2026, 3, 1)))
    assert days == [date(2026, 2, 27), date(2026, 2, 28), date(2026, 3, 1)]
