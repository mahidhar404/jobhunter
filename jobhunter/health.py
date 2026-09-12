"""Process health snapshot for GET /api/health. No job-row PII."""

from __future__ import annotations

import os
import time
from typing import Any

from jobhunter import queue as work_queue
from jobhunter import roles
from jobhunter.platform.paths import jobs_db_path
from jobhunter.platform.process import port_in_use


def dashboard_build_is_ours(
    *, port: int | None = None, timeout_s: float = 2.0
) -> bool:
    """True when GET /api/build is JobHunter JSON on our dashboard port.

    Used by ``jobhunter start`` and NativeStart so a healthy :8787 is not
    exec'd again. Dual venv-stub + Python311 is one tree — do not kill it.
    """
    import json
    import urllib.error
    import urllib.request

    try:
        port_i = int(port if port is not None else os.environ.get("JOBHUNTER_DASHBOARD_PORT") or "8787")
    except (TypeError, ValueError):
        port_i = 8787
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port_i}/api/build", method="GET"
        )
        with urllib.request.urlopen(req, timeout=max(0.2, float(timeout_s))) as resp:
            raw = resp.read()
        data = json.loads(raw.decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict) or "build_id" not in data:
        return False
    try:
        return int(data.get("port") or 0) == port_i
    except (TypeError, ValueError):
        return False

_STARTED_MONO: float | None = None
_STARTED_AT: float | None = None


def mark_started() -> None:
    """Stamp process start once. Call from the web process at boot.

    Importing this module on the first /api/health (or from ``jobhunter
    status``) must not reset uptime to 0.0.
    """
    global _STARTED_MONO, _STARTED_AT
    if _STARTED_MONO is None:
        _STARTED_MONO = time.monotonic()
        _STARTED_AT = time.time()


def _os_process_uptime_s() -> float | None:
    """True OS-process uptime so late health import cannot report 0.0."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            class _FILETIME(ctypes.Structure):
                _fields_ = [
                    ("dwLowDateTime", wintypes.DWORD),
                    ("dwHighDateTime", wintypes.DWORD),
                ]

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            get_current = kernel32.GetCurrentProcess
            get_current.restype = ctypes.c_void_p
            get_times = kernel32.GetProcessTimes
            get_times.argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(_FILETIME),
                ctypes.POINTER(_FILETIME),
                ctypes.POINTER(_FILETIME),
                ctypes.POINTER(_FILETIME),
            ]
            get_times.restype = wintypes.BOOL
            get_now = kernel32.GetSystemTimeAsFileTime
            get_now.argtypes = [ctypes.POINTER(_FILETIME)]

            created = _FILETIME()
            exited = _FILETIME()
            kernel_t = _FILETIME()
            user_t = _FILETIME()
            if not get_times(
                get_current(),
                ctypes.byref(created),
                ctypes.byref(exited),
                ctypes.byref(kernel_t),
                ctypes.byref(user_t),
            ):
                return None
            now = _FILETIME()
            get_now(ctypes.byref(now))

            def _quad(ft: _FILETIME) -> int:
                return (int(ft.dwHighDateTime) << 32) + int(ft.dwLowDateTime)

            return max(0.0, (_quad(now) - _quad(created)) / 10_000_000.0)
        except Exception:
            return None
    try:
        with open("/proc/self/stat", encoding="utf-8") as fh:
            fields = fh.read().split()
        start_ticks = int(fields[21])
        hz = float(os.sysconf("SC_CLK_TCK") or 100)
        with open("/proc/stat", encoding="utf-8") as fh:
            btime = next(
                int(line.split()[1])
                for line in fh
                if line.startswith("btime ")
            )
        return max(0.0, time.time() - (btime + start_ticks / hz))
    except Exception:
        return None


def uptime_s() -> float:
    mark_started()
    imported = max(0.0, time.monotonic() - float(_STARTED_MONO or 0.0))
    os_up = _os_process_uptime_s()
    if os_up is None:
        return imported
    # Prefer the larger stamp: OS create-time is honest if health imported late.
    return max(imported, os_up)


def health_payload(*, role: str | None = None) -> dict[str, Any]:
    """Cheap probe: pid / uptime / port. No ensure_schema, 60s sqlite, or CDP.

    ``ok`` is False when readiness is degraded (queue busy, worker stale,
    missing jobs.db). Liveness is still this process answering.
    """
    role_s = (role or os.environ.get("JOBHUNTER_ROLE") or "web").strip() or "web"
    db = jobs_db_path()
    try:
        queue = work_queue.queue_stats_probe()
    except Exception:
        queue = "busy"
    db_exists = db.is_file()
    port_bound = port_in_use(
        int(os.environ.get("JOBHUNTER_DASHBOARD_PORT") or "8787")
    )
    separate_worker = (os.environ.get("JOBHUNTER_SEPARATE_WORKER") or "").strip() in (
        "1",
        "true",
        "yes",
    )
    roles_snap = roles.snapshot()
    degraded_reasons: list[str] = []
    if not db_exists:
        degraded_reasons.append("jobs_db_missing")
    if queue == "busy":
        degraded_reasons.append("queue_busy")
    worker = roles_snap.get("worker") or {}
    if separate_worker and not bool(worker.get("alive")):
        degraded_reasons.append("worker_down")
    elif worker.get("updated_at") and not bool(worker.get("alive")):
        degraded_reasons.append("worker_stale")
    poll = roles_snap.get("poll") or {}
    try:
        from jobhunter.poll_pref import read_poll_enabled

        poll_wanted = bool(read_poll_enabled())
    except Exception:
        poll_wanted = False
    if poll_wanted and poll.get("updated_at") and not bool(poll.get("alive")):
        degraded_reasons.append("poll_stale")
    status = "degraded" if degraded_reasons else "ok"
    return {
        "ok": not degraded_reasons,
        "status": status,
        "degraded_reasons": degraded_reasons,
        "role": role_s,
        "pid": os.getpid(),
        "uptime_s": round(uptime_s(), 1),
        "started_at": _STARTED_AT if _STARTED_AT is not None else time.time(),
        "roles": roles_snap,
        "queue": queue,
        "jobs_store": (os.environ.get("JOBS_STORE") or "auto").strip() or "auto",
        "jobs_db_exists": db_exists,
        "web_port_bound": port_bound,
        "separate_worker": separate_worker,
    }
