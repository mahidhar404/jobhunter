"""Process health snapshot for GET /api/health. No job-row PII."""

from __future__ import annotations

import os
import time
from typing import Any

from jobhunter import queue as work_queue
from jobhunter import roles
from jobhunter.platform.paths import jobs_db_path
from jobhunter.platform.process import port_in_use

_STARTED_MONO = time.monotonic()
_STARTED_AT = time.time()


def uptime_s() -> float:
    return max(0.0, time.monotonic() - _STARTED_MONO)


def health_payload(*, role: str | None = None) -> dict[str, Any]:
    """Cheap probe: pid / uptime / port. No ensure_schema, 60s sqlite, or CDP."""
    role_s = (role or os.environ.get("JOBHUNTER_ROLE") or "web").strip() or "web"
    db = jobs_db_path()
    try:
        queue = work_queue.queue_stats_probe()
    except Exception:
        queue = "busy"
    return {
        "ok": True,
        "role": role_s,
        "pid": os.getpid(),
        "uptime_s": round(uptime_s(), 1),
        "started_at": _STARTED_AT,
        "roles": roles.snapshot(),
        "queue": queue,
        "jobs_store": (os.environ.get("JOBS_STORE") or "auto").strip() or "auto",
        "jobs_db_exists": db.is_file(),
        "web_port_bound": port_in_use(
            int(os.environ.get("JOBHUNTER_DASHBOARD_PORT") or "8787")
        ),
        "separate_worker": (os.environ.get("JOBHUNTER_SEPARATE_WORKER") or "").strip()
        in ("1", "true", "yes"),
    }
