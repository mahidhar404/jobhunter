"""Process-role heartbeats (web / poll / worker). No PII."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jobhunter.platform.paths import logs_dir
from jobhunter.platform.process import pid_alive

ROLES = ("web", "poll", "worker")
STALE_S = 180.0


def _role_path(role: str) -> Path:
    return logs_dir() / "roles" / f"{role}.json"


def write_heartbeat(
    role: str,
    extra: dict[str, Any] | None = None,
    *,
    pid: int | None = None,
) -> Path:
    role_s = str(role or "").strip()
    if role_s not in ROLES:
        raise ValueError(f"unknown role: {role}")
    path = _role_path(role_s)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        pid_i = int(pid) if pid is not None else int(os.getpid())
    except (TypeError, ValueError):
        pid_i = int(os.getpid())
    if pid_i <= 0:
        pid_i = int(os.getpid())
    payload = {
        "role": role_s,
        "pid": pid_i,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "monotonic": time.monotonic(),
    }
    if extra:
        for key, value in extra.items():
            if key in ("role", "pid"):
                continue
            payload[key] = value
    path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return path


def read_role(role: str) -> dict[str, Any] | None:
    path = _role_path(role)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def is_alive(role: str, stale_s: float = STALE_S) -> bool:
    data = read_role(role)
    if not data:
        return False
    try:
        pid = int(data.get("pid") or 0)
    except (TypeError, ValueError):
        pid = 0
    if not pid_alive(pid):
        return False
    updated = str(data.get("updated_at") or "")
    try:
        ts = datetime.fromisoformat(updated.replace("Z", "+00:00")).timestamp()
    except ValueError:
        # Unparseable heartbeat is not proof of life (PID reuse).
        return False
    return (time.time() - ts) <= float(stale_s)


def snapshot() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for role in ROLES:
        data = read_role(role)
        out[role] = {
            "alive": is_alive(role),
            "pid": (data or {}).get("pid"),
            "updated_at": (data or {}).get("updated_at"),
        }
    return out


def clear_role(role: str) -> None:
    path = _role_path(role)
    try:
        path.unlink()
    except OSError:
        pass
