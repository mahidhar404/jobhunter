"""Named OmniDex list-filter presets (Cases view) — schema + built-ins.

Browser storage: ``localStorage`` key ``jh.ops_filter_presets.v1``.
Optional owner mirror: ``local/owner/ops_filter_presets.json`` (gitignored).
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
PRESETS_FILE = ROOT / "local" / "owner" / "ops_filter_presets.json"
STORAGE_VERSION = 1
STORAGE_KEY = "jh.ops_filter_presets.v1"
MAX_PRESETS = 24
MAX_NAME_LEN = 64
VALID_FAMILIES = frozenset({"open", "applied", "pipeline", "deleted"})

FILTER_KEYS = (
    "search",
    "source",
    "group",
    "sort",
    "mode",
    "yoe",
    "date",
    "salary",
    "extras",
    "apply",
    "postedAccuracy",
    "flags",
    "deletedReason",
    "region",
)

BUILTIN_PRESETS: tuple[dict[str, Any], ...] = (
    {
        "id": "builtin_today",
        "name": "Today · US · ≤5 YOE · 2d",
        "family": "open",
        "filters": {
            "source": "",
            "group": "none",
            "sort": "pulled",
            "mode": "",
            "yoe": "le5",
            "date": "2d",
            "salary": "",
            "extras": "",
            "apply": "",
            "postedAccuracy": "",
            "flags": "",
            "deletedReason": "",
            "region": "us",
        },
        "builtin": True,
    },
    {
        "id": "builtin_remote_us",
        "name": "Remote · US",
        "family": "open",
        "filters": {
            "sort": "pulled",
            "mode": "remote",
            "region": "us",
            "yoe": "",
            "date": "",
        },
        "builtin": True,
    },
    {
        "id": "builtin_stale",
        "name": "Stale listings (>10d posted)",
        "family": "open",
        "filters": {
            "sort": "date",
            "flags": "stale",
            "region": "us",
        },
        "builtin": True,
    },
)

_lock = threading.Lock()
_file_override: Path | None = None


def presets_path() -> Path:
    return _file_override or PRESETS_FILE


def set_presets_path(path: Path | None) -> None:
    global _file_override
    _file_override = path


def default_store() -> dict[str, Any]:
    return {
        "version": STORAGE_VERSION,
        "active_id": "",
        "restore": None,
        "presets": [dict(p) for p in BUILTIN_PRESETS],
    }


def _clean_text(value: Any, *, limit: int = 80) -> str:
    text = re.sub(r"[\x00-\x1f\x7f]", "", str(value or "")).strip()
    return text[:limit]


def normalize_filters(raw: Any) -> dict[str, str]:
    src = raw if isinstance(raw, dict) else {}
    out: dict[str, str] = {}
    for k in FILTER_KEYS:
        out[k] = _clean_text(src.get(k), limit=120)
    return out


def normalize_family(raw: Any) -> str:
    fam = _clean_text(raw, limit=16).lower()
    return fam if fam in VALID_FAMILIES else "open"


def normalize_restore(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    fam = normalize_family(raw.get("family"))
    flt = normalize_filters(raw.get("filters"))
    if not any(flt.values()):
        return None
    return {"family": fam, "filters": flt}


def normalize_preset(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    name = _clean_text(raw.get("name"), limit=MAX_NAME_LEN)
    if not name:
        return None
    pid = _clean_text(raw.get("id"), limit=32) or uuid.uuid4().hex[:12]
    fam = normalize_family(raw.get("family"))
    flt = normalize_filters(raw.get("filters"))
    if not any(flt.values()):
        return None
    updated = _clean_text(raw.get("updated_at"), limit=40)
    if not updated:
        updated = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    return {
        "id": pid,
        "name": name,
        "family": fam,
        "filters": flt,
        "builtin": bool(raw.get("builtin")),
        "updated_at": updated,
    }


def sanitize_store(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("expected a JSON object")
    try:
        ver = int(raw.get("version", STORAGE_VERSION))
    except (TypeError, ValueError):
        ver = STORAGE_VERSION
    if ver != STORAGE_VERSION:
        raise ValueError(f"unsupported version {ver}")
    active = _clean_text(raw.get("active_id"), limit=32)
    presets_in = raw.get("presets")
    if not isinstance(presets_in, list):
        presets_in = []
    presets: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in list(BUILTIN_PRESETS) + presets_in:
        p = normalize_preset(item)
        if not p or p["id"] in seen:
            continue
        seen.add(p["id"])
        presets.append(p)
        if len(presets) >= MAX_PRESETS:
            break
    if active and active not in seen:
        active = presets[0]["id"] if presets else ""
    return {
        "version": STORAGE_VERSION,
        "active_id": active,
        "restore": normalize_restore(raw.get("restore")),
        "presets": presets,
    }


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


def capture_filter_state(*, family: str, filters: dict[str, Any]) -> dict[str, Any]:
    return {"family": normalize_family(family), "filters": normalize_filters(filters)}


def apply_preset(preset: dict[str, Any]) -> tuple[str, dict[str, str]]:
    return normalize_family(preset.get("family")), normalize_filters(preset.get("filters"))
