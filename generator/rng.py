"""Deterministic randomness: the same keys always give the same random stream, in any process."""
from __future__ import annotations

import hashlib
import random
from datetime import date, timedelta
from typing import Iterator


def rng_for(seed: int, *keys: object) -> random.Random:
    digest = hashlib.sha256(repr((seed,) + keys).encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def daterange(start: date, end: date) -> Iterator[date]:
    """Every day from start to end, both included."""
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)
