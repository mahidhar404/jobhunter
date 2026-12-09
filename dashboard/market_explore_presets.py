"""Saved Market Explorer filter presets (Remote / ATS / Metro chips).

Owner persistence: ``local/owner/market_explore_presets.json`` (gitignored).
Browser mirror: ``localStorage`` key ``jh.market_explore_presets.v1`` (client).

No outbound alerts — ``alerts`` blocks are stub metadata only until wired.
"""

from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PRESETS_FILE = ROOT / "local" / "owner" / "market_explore_presets.json"
STORAGE_VERSION = 1
MAX_PRESETS = 32
MAX_NAME_LEN = 64
MAX_CHIP_LEN = 80
MAX_CHIP_VALUES = 12
VALID_SCOPES = frozenset({"active", "open", "all"})
VALID_MODES = frozenset({"remote", "hybrid", "onsite", "unknown"})

_lock = threading.Lock()
_file_override: Path | None = None


def presets_path() -> Path:
    return _file_override or PRESETS_FILE


def set_presets_path(path: Path | None) -> None:
    global _file_override
    _file_override = path


def alerts_stub() -> dict[str, Any]:
    return {
        "enabled": False,
        "outbound": False,
        "stub": True,
        "note": "Saved-search alerts are not wired; presets are storage-only.",
    }


def default_store() -> dict[str, Any]:
    return {
        "version": STORAGE_VERSION,
        "active_id": "",
        "restore": None,
        "presets": [],
        "alerts": alerts_stub(),
    }


def _clean_text(value: Any, *, limit: int = MAX_CHIP_LEN) -> str:
    text = re.sub(r"[\x00-\x1f\x7f]", "", str(value or "")).strip()
    return text[:limit]


def _clean_multi(raw: Any) -> list[str]:
    if raw is None:
        return []
    items: list[str] = []
    if isinstance(raw, str):
        raw = raw.split("|")
    if not isinstance(raw, list):
        return []
    for item in raw:
        for part in str(item).split("|"):
            part = _clean_text(part)
            if not part or part in items:
                continue
            items.append(part)
            if len(items) >= MAX_CHIP_VALUES:
                return items
    return items


def normalize_chip_filters(raw: Any) -> dict[str, Any]:
    """Sanitised chip subset: mode[], ats[], city (metro)."""
    src = raw if isinstance(raw, dict) else {}
    mode = [m for m in _clean_multi(src.get("mode")) if m in VALID_MODES and m != "unknown"]
    ats = _clean_multi(src.get("ats"))
    city = _clean_text(src.get("city") or src.get("metro") or "")
    return {"mode": mode, "ats": ats, "city": city}


def normalize_scope(raw: Any) -> str:
    scope = _clean_text(raw, limit=16).lower()
    return scope if scope in VALID_SCOPES else "active"


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def normalize_preset(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    name = _clean_text(raw.get("name"), limit=MAX_NAME_LEN)
    if not name:
        return None
    pid = _clean_text(raw.get("id"), limit=24) or _new_id()
    scope = normalize_scope(raw.get("scope"))
    chips = normalize_chip_filters(raw.get("filters") or raw.get("chips") or raw)
    alerts = raw.get("alerts")
    if not isinstance(alerts, dict):
        alerts = alerts_stub()
    else:
        alerts = {
            **alerts_stub(),
            **{k: alerts[k] for k in ("enabled", "outbound", "stub", "note") if k in alerts},
        }
        alerts["enabled"] = False
        alerts["outbound"] = False
        alerts["stub"] = True
    updated = _clean_text(raw.get("updated_at"), limit=40)
    if not updated:
        updated = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    return {
        "id": pid,
        "name": name,
        "scope": scope,
        "filters": chips,
        "alerts": alerts,
        "updated_at": updated,
    }


def normalize_restore(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    scope = normalize_scope(raw.get("scope"))
    chips = normalize_chip_filters(raw.get("filters") or raw)
    if not chips["mode"] and not chips["ats"] and not chips["city"]:
        return None
    return {"scope": scope, "filters": chips}


def sanitize_store(raw: Any) -> dict[str, Any]:
    """Validate and cap a full presets document."""
    if not isinstance(raw, dict):
        raise ValueError("expected a JSON object")
    out = default_store()
    try:
        ver = int(raw.get("version", STORAGE_VERSION))
    except (TypeError, ValueError):
        ver = STORAGE_VERSION
    if ver != STORAGE_VERSION:
        raise ValueError(f"unsupported version {ver}")
    active = _clean_text(raw.get("active_id"), limit=24)
    presets_in = raw.get("presets")
    if not isinstance(presets_in, list):
        presets_in = []
    presets: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in presets_in[: MAX_PRESETS * 2]:
        p = normalize_preset(item)
        if not p or p["id"] in seen:
            continue
        seen.add(p["id"])
        presets.append(p)
        if len(presets) >= MAX_PRESETS:
            break
    if active and active not in seen:
        active = presets[0]["id"] if presets else ""
    out["active_id"] = active
    out["presets"] = presets
    out["restore"] = normalize_restore(raw.get("restore"))
    alerts = raw.get("alerts")
    if isinstance(alerts, dict):
        merged = alerts_stub()
        merged.update({k: alerts[k] for k in merged if k in alerts})
        merged["stub"] = True
        merged["enabled"] = False
        merged["outbound"] = False
        out["alerts"] = merged
    return out


def load_presets() -> dict[str, Any]:
    path = presets_path()
    with _lock:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError):
            return default_store()
    try:
        return sanitize_store(raw)
    except ValueError:
        return default_store()


def save_presets(payload: dict[str, Any]) -> dict[str, Any]:
    store = sanitize_store(payload)
    path = presets_path()
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(store, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
    return store


def capture_chip_state(*, scope: str, filters: dict[str, Any]) -> dict[str, Any]:
    """Build a preset-ready chip snapshot from explorer FILT + scope."""
    return {
        "scope": normalize_scope(scope),
        "filters": normalize_chip_filters(filters),
    }


def apply_preset_filters(preset: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Return (scope, chip filters) for client/server apply."""
    scope = normalize_scope(preset.get("scope"))
    chips = normalize_chip_filters(preset.get("filters") or preset)
    return scope, chips


def preset_summary(preset: dict[str, Any]) -> str:
    chips = normalize_chip_filters(preset.get("filters") or preset)
    bits: list[str] = []
    if chips["mode"]:
        bits.append("mode=" + "+".join(chips["mode"]))
    if chips["ats"]:
        bits.append("ats=" + "+".join(chips["ats"][:3]))
    if chips["city"]:
        bits.append("metro=" + chips["city"])
    return ", ".join(bits) or "no chip filters"
