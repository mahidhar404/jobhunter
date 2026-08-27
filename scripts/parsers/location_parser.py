"""Location parsing for region stamps — stdlib + re only."""
from __future__ import annotations

import re

# Same codes as discovery_filters.US_STATE_ABBREV_CODES (keep in sync).
_US_STATE_CODES = (
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DC", "DE", "FL", "GA", "HI",
    "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN",
    "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH",
    "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA",
    "WV", "WI", "WY",
)

_US_STATE_ABBREV_RE = re.compile(
    r",\s*(?:" + "|".join(_US_STATE_CODES) + r")\b",
    re.I,
)
_CITY_STATE_RE = re.compile(
    r"\b[A-Za-z][A-Za-z\s.'-]{1,48},\s*"
    r"(?:" + "|".join(_US_STATE_CODES) + r")\b",
    re.I,
)
_REMOTE_US_RE = re.compile(
    r"\b(?:remote[,\s/\-]*(?:us|u\.s\.?(?:\s*a\.?)?|usa|united\s+states)|"
    r"(?:us|u\.s\.?(?:\s*a\.?)?|usa|united\s+states)[,\s/\-]*remote|"
    r"remote[,\s/-]*us[-\s]?based|us[-\s]?only)\b",
    re.I,
)
_US_COUNTRY_RE = re.compile(
    r"\b(?:united\s+states|u\.s\.a\.?|u\.s(?!\w)|\busa\b|\bus\b)\b",
    re.I,
)
_INDIA_RE = re.compile(
    r"\b(?:india|bengaluru|bangalore|mumbai|delhi|hyderabad|pune|chennai|"
    r"kolkata|gurgaon|gurugram|noida|karnataka|telangana|maharashtra)\b",
    re.I,
)
_INDIA_REMOTE_RE = re.compile(
    r"\b(?:remote[,\s/\-]*india|india[,\s/\-]*remote|anywhere\s+in\s+india)\b",
    re.I,
)


def parse(location: str | None) -> str | None:
    """Best-effort region tag: 'us' | 'india' | None when still unknown."""
    loc = str(location or "").strip()
    if not loc:
        return None
    if _INDIA_REMOTE_RE.search(loc) or _INDIA_RE.search(loc):
        return "india"
    if (
        _REMOTE_US_RE.search(loc)
        or _US_COUNTRY_RE.search(loc)
        or _US_STATE_ABBREV_RE.search(loc)
        or _CITY_STATE_RE.search(loc)
    ):
        return "us"
    return None
