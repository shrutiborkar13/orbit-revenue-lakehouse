"""Generator settings. Defaults come from the design doc; config.yaml and keyword overrides win."""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

DEFAULT_CONFIG_PATH = Path(__file__).with_name("config.yaml")

DEFAULT_MESS = {
    "duplicate_events": 0.005,
    "late_events": 0.02,
    "malformed_events": 0.001,
    "missing_currency": 0.002,
    "unmatched_payments": 0.01,
}


@dataclass(frozen=True)
class Config:
    seed: int = 42
    n_customers: int = 8000
    events_per_customer_day: int = 250
    history_start: date = date(2025, 6, 1)
    live_start: date = date(2026, 12, 1)
    raw_usage_days: int = 30
    currencies: tuple[str, ...] = ("USD", "EUR", "GBP")
    regions: tuple[str, ...] = ("NA", "EMEA", "APAC")
    segments: tuple[str, ...] = ("SMB", "MidMarket", "Enterprise")
    mess: dict = field(default_factory=lambda: dict(DEFAULT_MESS))


def _coerce(name: str, value):
    if name in ("history_start", "live_start") and isinstance(value, str):
        return date.fromisoformat(value)
    if name in ("currencies", "regions", "segments") and isinstance(value, list):
        return tuple(value)
    if name == "mess":
        merged = dict(DEFAULT_MESS)
        merged.update(value or {})
        return merged
    return value


def load_config(path: str | None = None, **overrides) -> Config:
    """Load settings from YAML (defaults to generator/config.yaml if present), then apply overrides."""
    values: dict = {}
    yaml_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if yaml_path.exists():
        try:
            import yaml
        except ImportError:  # defaults above match config.yaml, so the generator still runs without PyYAML
            if path:
                raise
        else:
            values.update(yaml.safe_load(yaml_path.read_text()) or {})
    values.update({k: v for k, v in overrides.items() if v is not None})
    known = {f.name for f in dataclasses.fields(Config)}
    unknown = set(values) - known
    if unknown:
        raise ValueError(f"Unknown config keys: {sorted(unknown)}")
    return Config(**{k: _coerce(k, v) for k, v in values.items()})
