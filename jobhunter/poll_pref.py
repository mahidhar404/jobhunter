"""User continuous-poll on/off preference (survives Recover / supervisor restart).

Missing file ⇒ enabled (prod default: poll runs with ``jobhunter start``).
OmniDex Off writes ``enabled: false``; On writes ``enabled: true``.
Supervisor must not spawn/respawn poll while disabled.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jobhunter.platform.paths import logs_dir

_lock = threading.Lock()
PREF_FILENAME = "continuous_poll_enabled.json"


def pref_path(logs: Path | None = None) -> Path:
    base = Path(logs) if logs is not None else logs_dir()
    return base / PREF_FILENAME


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_poll_enabled(logs: Path | None = None) -> bool:
    """True when the user wants continuous poll running (default True)."""
    path = pref_path(logs)
    with _lock:
        if not path.is_file():
            return True
        try:
            # utf-8-sig: Windows PowerShell Set-Content -Encoding utf8 writes BOM.
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return True
        if not isinstance(raw, dict):
            return True
        if "enabled" not in raw:
            return True
        return bool(raw.get("enabled"))


def write_poll_enabled(enabled: bool, logs: Path | None = None) -> dict[str, Any]:
    """Persist sticky user intent for continuous poll."""
    path = pref_path(logs)
    payload = {
        "enabled": bool(enabled),
        "updated_at": _now_iso(),
    }
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        # No BOM — keep file portable for PowerShell/notepad readers too.
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
    return payload
