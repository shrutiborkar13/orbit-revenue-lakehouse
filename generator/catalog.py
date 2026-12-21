"""Orbit Cloud price book and small reference lists."""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Plan:
    plan_id: str
    name: str
    monthly_price_usd: Decimal
    included_api_calls: int
    overage_per_1k_usd: Decimal


PLANS: dict[str, Plan] = {
    "starter": Plan("starter", "Starter", Decimal("99"), 200_000, Decimal("0.50")),
    "growth": Plan("growth", "Growth", Decimal("499"), 1_500_000, Decimal("0.40")),
    "scale": Plan("scale", "Scale", Decimal("1999"), 8_000_000, Decimal("0.30")),
    "enterprise": Plan("enterprise", "Enterprise", Decimal("7999"), 40_000_000, Decimal("0.20")),
}
PLAN_ORDER = ["starter", "growth", "scale", "enterprise"]

# Starting plan mix by segment: (plan_id, weight)
PLAN_MIX = {
    "SMB": [("starter", 0.7), ("growth", 0.3)],
    "MidMarket": [("growth", 0.6), ("scale", 0.4)],
    "Enterprise": [("scale", 0.4), ("enterprise", 0.6)],
}
ANNUAL_SHARE = {"SMB": 0.05, "MidMarket": 0.30, "Enterprise": 0.60}
SEGMENT_MIX = [("SMB", 0.6), ("MidMarket", 0.3), ("Enterprise", 0.1)]
REGION_MIX = [("NA", 0.5), ("EMEA", 0.35), ("APAC", 0.15)]
COUNTRIES = {
    "NA": [("US", 0.85), ("CA", 0.15)],
    "EMEA": [("GB", 0.30), ("DE", 0.30), ("FR", 0.25), ("NL", 0.15)],
    "APAC": [("AU", 0.4), ("SG", 0.35), ("JP", 0.25)],
}
INDUSTRIES = ["FinTech", "Healthcare", "Retail", "Manufacturing", "Media", "Education", "Logistics", "Software"]
# CRM clean-ups rename industries over time; silver must cope with both spellings.
INDUSTRY_RENAMES = {"FinTech": "Financial Services", "Software": "Technology", "Media": "Media & Entertainment"}
NAME_A = ["Acme", "Blue", "Cobalt", "Delta", "Evergreen", "Falcon", "Granite", "Harbor", "Iris", "Juniper",
          "Kestrel", "Lumen", "Maple", "Nimbus", "Onyx", "Pioneer", "Quartz", "Redwood", "Summit", "Tidal"]
NAME_B = ["Analytics", "Labs", "Systems", "Health", "Logistics", "Retail", "Media", "Works", "Partners", "Group"]
NAME_SUFFIX = ["Inc", "LLC", "Ltd", "GmbH", "SAS", "BV", "Pty Ltd", "KK"]
# Awkward names that must survive CSV and XML writing.
TRICKY_NAMES = ['Smith, "Jones" & <Co>', "O'Neil & Sons", "Müller Ägypten GmbH", "R&D <Labs>, Inc"]
OWNERS = ["A. Patel", "B. Chen", "C. Okafor", "D. Garcia", "E. Novak", "F. Rossi", "G. Kim", "H. Silva"]


def pick(rng, weighted):
    """Choose from [(value, weight), ...]."""
    r = rng.random() * sum(w for _, w in weighted)
    for value, weight in weighted:
        r -= weight
        if r < 0:
            return value
    return weighted[-1][0]


def add_months(d: date, months: int) -> date:
    """Same day-of-month `months` later, clamped to the month's last day."""
    total = d.year * 12 + (d.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def currency_for(country: str, region: str) -> str:
    if country == "GB":
        return "GBP"
    return "EUR" if region == "EMEA" else "USD"
