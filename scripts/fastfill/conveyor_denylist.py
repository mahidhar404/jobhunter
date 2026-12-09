"""Shared denylist for the W2 and Slot2 conveyors.

Bad hosts and scored FAIL URLs must not re-enter grind. A FAIL URL may be
picked again only when ``CONVEYOR_HYPOTHESIS`` names the landed fix. Banned,
auth-wall, and closed hosts stay denied. This module does not launch Chrome.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse

# Union of the two drivers, plus hosts COORDINATION bans from relaunch.
BANNED_HOSTS = frozenset(
    {
        "aero",
        "amcor",
        "bbh",
        "cisive",
        "crowe",
        "danaher",
        "generac",
        "globe",
        "homedepot",
        "ingrammicro",
        "jefferson",
        "lplfinancial",
        "moog",
        "nvidia",
        "oneok",
        "qnity",
        "relx",
        "sidley",
        "travelers",
        "unity",
        "unitytech",
        "unum",
        "uobgroup",
        "zillow",
    }
)

# Hypothesis cannot override these.
AUTH_WALL_HOSTS = frozenset({"bbh", "oneok"})
CLOSED_HOSTS = frozenset({"jefferson"})

# Scored FAIL apply URLs (path tail). Not a host ban.
SCORED_FAIL_TAILS = frozenset(
    {
        "senior-data-scientist_34796r",  # vizient_yearto_1793346178
        "data-analyst---2026-2027-graduates_112849",  # gartner_hh_1793345922
        "data-scientist-lead_jr202638694",  # ace_retest_1793345653 / 3989 / 4885
    }
)

_WEAK_HYPOTHESIS = frozenset(
    {
        "",
        "1",
        "true",
        "yes",
        "y",
        "retest",
        "grind",
        "retry",
        "again",
        "fix",
        "hypothesis",
    }
)


def normalize_url(url: str | None) -> str:
    return (url or "").split("?")[0].rstrip("/").lower()


def tenant_of(url: str | None) -> str:
    try:
        return urlparse(url or "").netloc.split(".")[0].lower()
    except Exception:
        return ""


def url_tail(url: str | None) -> str:
    path = urlparse(normalize_url(url)).path
    return path.rstrip("/").split("/")[-1].lower()


def hypothesis_names_fix(flag: str | None) -> bool:
    """True when the flag names a landed fix, not a bare retest/grind bit."""
    text = " ".join(str(flag or "").split())
    if len(text) < 12:
        return False
    if text.lower() in _WEAK_HYPOTHESIS:
        return False
    return bool(re.search(r"[A-Za-z]", text))


def _extra_hosts(extra: dict | None, key: str) -> set[str]:
    if not isinstance(extra, dict):
        return set()
    raw = extra.get(key) or []
    if isinstance(raw, str):
        raw = [raw]
    return {str(h).strip().lower() for h in raw if str(h).strip()}


def _extra_fail_tails(extra: dict | None) -> set[str]:
    tails: set[str] = set()
    if not isinstance(extra, dict):
        return tails
    raw = extra.get("fail_urls") or []
    if isinstance(raw, str):
        raw = [raw]
    for item in raw:
        text = str(item or "").strip()
        if not text:
            continue
        tails.add(url_tail(text) if "://" in text else text.lower())
    return tails


def is_scored_fail_url(url: str | None, extra: dict | None = None) -> bool:
    tail = url_tail(url)
    if not tail:
        return False
    return tail in SCORED_FAIL_TAILS or tail in _extra_fail_tails(extra)


def denied_reason(
    url: str | None,
    *,
    hypothesis: str | None = None,
    extra: dict | None = None,
) -> str | None:
    """Why this URL must not be picked, or None when grind may take it.

    Host bans win over a hypothesis flag. A scored FAIL URL is denied until
    the flag names a fix.
    """
    ten = tenant_of(url)
    auth = AUTH_WALL_HOSTS | _extra_hosts(extra, "auth_wall_hosts")
    closed = CLOSED_HOSTS | _extra_hosts(extra, "closed_hosts")
    banned = BANNED_HOSTS | _extra_hosts(extra, "hosts")
    if ten and ten in auth:
        return "auth_wall_host"
    if ten and ten in closed:
        return "closed_host"
    if ten and ten in banned:
        return "banned_host"
    if is_scored_fail_url(url, extra) and not hypothesis_names_fix(hypothesis):
        return "fail_url"
    return None


def load_overlay(path: Path | None) -> dict:
    """Optional JSON overlay. Missing or unreadable files add nothing."""
    empty = {"hosts": [], "auth_wall_hosts": [], "closed_hosts": [], "fail_urls": []}
    if path is None or not path.is_file():
        return empty
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return empty
    if not isinstance(data, dict):
        return empty
    out = dict(empty)
    for key in empty:
        raw = data.get(key) or []
        if isinstance(raw, str):
            raw = [raw]
        if isinstance(raw, list):
            out[key] = [str(x) for x in raw if str(x).strip()]
    return out
