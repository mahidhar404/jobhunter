"""Pure Discover settings normalizers (extracted from server.py).

Import-stable: ``server`` re-exports these names for existing tests/callers.
No I/O — file load/save stays in ``server``.
"""
from __future__ import annotations

from discovery_sources import RECENCY_SOURCE_IDS

SOURCE_DAYS_MIN = 1
SOURCE_DAYS_MAX = 10
SOURCE_DAYS_DEFAULT = 7
# Built In harvest is Past month. Other recency sources stay 1–10.
BUILTIN_DAYS_MIN = 1
BUILTIN_DAYS_MAX = 30
BUILTIN_DEFAULT_DAYS = 30
BUILTIN_SUPPORTED_DAYS = tuple(range(BUILTIN_DAYS_MIN, BUILTIN_DAYS_MAX + 1))


def normalize_source_days(value, *, default: int = SOURCE_DAYS_DEFAULT) -> int:
    """Validate a per-source lookback: integer 1–10 inclusive."""
    if value is None:
        return int(default)
    try:
        days = int(value)
    except (TypeError, ValueError):
        raise ValueError(
            f"source days must be an integer from {SOURCE_DAYS_MIN} to {SOURCE_DAYS_MAX}"
        ) from None
    if days < SOURCE_DAYS_MIN or days > SOURCE_DAYS_MAX:
        raise ValueError(
            f"source days must be an integer from {SOURCE_DAYS_MIN} to {SOURCE_DAYS_MAX}"
        )
    return days


def normalize_default_days(value) -> int | None:
    """Blanket recency for all filterable sources (None = adaptive)."""
    if value is None:
        return None
    if isinstance(value, str):
        v = value.strip().lower()
        if v in ("", "auto", "adaptive"):
            return None
    return normalize_source_days(value)


def clamp_source_days(value, *, default: int = SOURCE_DAYS_DEFAULT) -> int:
    """Load-time clamp for corrupt values on the 1–10 recency sources."""
    if value is None:
        return int(default)
    try:
        days = int(value)
    except (TypeError, ValueError):
        return int(default)
    return max(SOURCE_DAYS_MIN, min(SOURCE_DAYS_MAX, days))


def clamp_builtin_days(value, *, default: int = BUILTIN_DEFAULT_DAYS) -> int:
    """Load-time clamp for Built In. 30 (Past month) is valid."""
    if value is None:
        return int(default)
    try:
        days = int(value)
    except (TypeError, ValueError):
        return int(default)
    return max(BUILTIN_DAYS_MIN, min(BUILTIN_DAYS_MAX, days))


def normalize_source_days_map(raw, *, current: dict | None = None) -> dict:
    """Merge recency-capable pins. Unknown / full-board ids are ignored."""
    out = dict(current or {})
    if raw is None:
        return {sid: out[sid] for sid in RECENCY_SOURCE_IDS if sid in out}
    if not isinstance(raw, dict):
        raise ValueError("source_days must be an object")
    for sid, val in raw.items():
        if sid not in RECENCY_SOURCE_IDS:
            continue
        if val is None:
            out.pop(sid, None)
            continue
        if sid == "builtin":
            out[sid] = normalize_builtin_days_since_updated(val)
        else:
            out[sid] = normalize_source_days(val)
    return {sid: out[sid] for sid in RECENCY_SOURCE_IDS if sid in out}


def normalize_builtin_days_since_updated(value) -> int:
    """Validate Built In lookback (1–30, Past month)."""
    if value is None:
        return int(BUILTIN_DEFAULT_DAYS)
    try:
        days = int(value)
    except (TypeError, ValueError):
        raise ValueError(
            f"builtin_days_since_updated must be an integer from "
            f"{BUILTIN_DAYS_MIN} to {BUILTIN_DAYS_MAX}"
        ) from None
    if days < BUILTIN_DAYS_MIN or days > BUILTIN_DAYS_MAX:
        raise ValueError(
            f"builtin_days_since_updated must be an integer from "
            f"{BUILTIN_DAYS_MIN} to {BUILTIN_DAYS_MAX}"
        )
    return days


def load_source_days_from_raw(raw: dict) -> dict:
    source_days: dict[str, int] = {}
    raw_map = raw.get("source_days")
    has_map = isinstance(raw_map, dict)
    if has_map:
        for sid in RECENCY_SOURCE_IDS:
            if sid in raw_map:
                if sid == "builtin":
                    source_days[sid] = clamp_builtin_days(raw_map[sid])
                else:
                    source_days[sid] = clamp_source_days(raw_map[sid])
    # Legacy files (no source_days object) treated Built In's global
    # days field as an explicit pin.
    if (
        "builtin" not in source_days
        and not has_map
        and "builtin_days_since_updated" in raw
    ):
        source_days["builtin"] = clamp_builtin_days(
            raw.get("builtin_days_since_updated")
        )
    return source_days


def coerce_bool(value, default: bool) -> bool:
    """Best-effort bool from JSON / query values; ``default`` when absent."""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return default


def normalize_ats_fetch_mode(raw) -> str:
    v = (str(raw or "hot")).strip().lower()
    if v in ("hot", "delta", "allowlist"):
        return "hot"
    if v in ("full", "cold"):
        return "full"
    return "hot"
