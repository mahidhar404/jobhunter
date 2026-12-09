"""Continuous-poll supervisor (non-HTTP). Adopted into server.py.

Owns start/stop/heal/activity internals. HTTP stays in http_poll.py.
No fcntl.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_LOGS = _ROOT / "logs"
# Standalone callers (e.g. system_health → _continuous_poll_health_snapshot) must
# not NameError when server adoption has not injected globals. Adopted server
# copies rebind LOAD_GLOBAL to server.py paths for tests/patches.
CONTINUOUS_POLL_SUPERVISED_SH = _ROOT / "scripts" / "run_continuous_poll_supervised.sh"
CONTINUOUS_POLL_PID_FILE = _LOGS / "continuous_poll_supervised.pid"
CONTINUOUS_POLL_LOCK_FILE = _LOGS / "continuous_poll_supervised.lock"
CONTINUOUS_POLL_LOG = _LOGS / "continuous_poll_supervised.out"
CONTINUOUS_POLL_STATE_FILE = _LOGS / "continuous_poll_state.json"
CONTINUOUS_POLL_DISCOVERY_PAUSE_FILE = _LOGS / "continuous_poll_discovery_pause.json"
CONTINUOUS_POLL_ORCHESTRATOR_FILE = _LOGS / "continuous_poll_orchestrator.json"
POLL_METRICS_FILE = _LOGS / "poll_metrics.jsonl"

import poll_discovery_pause as _poll_discovery_pause  # noqa: E402
import poll_orchestrator as _poll_orchestrator  # noqa: E402

DISCOVERY_SESSION_KEY = "agent:job-hunter:discovery"
_catchup_active = False
_catchup_lookback_override_days: int | None = None


def _pid_is_alive(pid: int) -> bool:
    """True if *pid* is a live (non-zombie) process (standalone + adopted)."""
    from jobhunter.platform.process import pid_alive

    if not pid_alive(int(pid or 0)):
        return False
    if os.name == "nt":
        return True
    try:
        state = subprocess.check_output(
            ["ps", "-p", str(pid), "-o", "state="],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if state.upper().startswith("Z"):
            return False
    except (OSError, subprocess.SubprocessError):
        pass
    return True


def _discovery_running_blocks_poll() -> bool:
    """True while Discover owns the pipeline (in-process state or live session)."""
    try:
        import server as _srv  # noqa: WPS433 — optional adoption path

        fn = getattr(_srv, "_discovery_running_blocks_poll", None)
        if callable(fn):
            return bool(fn())
    except Exception:
        pass
    try:
        from fill_engine import is_session_running

        if is_session_running(DISCOVERY_SESSION_KEY):
            return True
    except Exception:
        pass
    return False


def is_session_running(session_key: str) -> bool:
    """Thin delegate for heal paths when server has not adopted this module."""
    try:
        import server as _srv  # noqa: WPS433

        fn = getattr(_srv, "is_session_running", None)
        if callable(fn):
            return bool(fn(session_key))
    except Exception:
        pass
    try:
        from fill_engine import is_session_running as _ise

        return bool(_ise(session_key))
    except Exception:
        return False


def now_iso() -> str:
    try:
        from jobs_store import now_iso as _ni

        return _ni()
    except Exception:
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _read_continuous_poll_pid() -> int | None:
    try:
        raw = CONTINUOUS_POLL_PID_FILE.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        pid = int(raw)
        return pid if pid > 0 else None
    except (OSError, ValueError):
        return None


def _supervisor_owns_poll() -> bool:
    """True when ``python -m jobhunter start`` is parent of web+poll+worker.

    Native Windows prod: supervisor respawns ``continuous_poll.py`` only while
    sticky user pref is ON (``logs/continuous_poll_enabled.json``). OmniDex Off
    writes enabled=false so Recover / ``jobhunter start`` will not bring poll
    back. Dashboard must never bash-start when supervisor owns poll; Discover
    pause uses the pause-file mutex (no sticky Off flip).
    """
    raw = (os.environ.get("JOBHUNTER_SUPERVISOR") or "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def _external_poll_owner() -> str | None:
    """Who owns the poll process, if not the dashboard bash helper."""
    if _supervisor_owns_poll():
        return "supervisor"
    if _systemd_jobhunter_poll_pid() is not None or _systemd_jobhunter_poll_enabled():
        return "systemd"
    return None


def _systemd_jobhunter_poll_enabled() -> bool:
    """True when the WSL system unit is enabled (canonical poller)."""
    try:
        r = subprocess.run(
            ["systemctl", "is-enabled", "--quiet", "jobhunter-poll.service"],
            timeout=2,
        )
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _systemd_jobhunter_poll_pid() -> int | None:
    """PID of system ``jobhunter-poll.service`` if active (canonical WSL poller)."""
    try:
        out = subprocess.check_output(
            ["systemctl", "show", "-p", "MainPID", "--value", "jobhunter-poll.service"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
        pid = int((out or "0").strip() or 0)
    except (OSError, ValueError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None
    if pid > 0 and _pid_is_alive(pid):
        return pid
    return None


def _supervisor_poll_heartbeat() -> tuple[int | None, bool]:
    """Return ``(pid, alive)`` from the supervisor poll role heartbeat.

    Native Windows prod: supervisor writes ``logs/roles/poll.json``. The old
    bash pid-file is often missing, so dashboard status must not depend on it.
    """
    try:
        from jobhunter import roles
    except ImportError:
        return None, False
    data = roles.read_role("poll")
    if not data:
        return None, False
    try:
        pid = int(data.get("pid") or 0)
    except (TypeError, ValueError):
        pid = 0
    alive = roles.is_alive("poll")
    return (pid if pid > 0 else None), bool(alive)


def _poll_really_alive() -> bool:
    """True only when a real continuous_poll PID / fresh heartbeat exists.

    Used by start/stop so we never claim "already running" from sticky pref,
    owner env, or a stale pid file alone.
    """
    if _systemd_jobhunter_poll_pid() is not None:
        return True
    pid = _read_continuous_poll_pid()
    if pid is not None and _pid_is_alive(pid):
        return True
    if _supervisor_owns_poll():
        hb_pid, hb_alive = _supervisor_poll_heartbeat()
        if hb_alive and hb_pid:
            return True
    try:
        from jobhunter.poll_singleton import live_poll_holder

        # Flock/pidfile only — no extra CIM walk (status is polled often).
        if live_poll_holder(scan_processes=False) is not None:
            return True
    except Exception:
        pass
    return _find_orphan_continuous_poll_pid() is not None


def _clear_stale_poll_runtime_files() -> None:
    """Drop pid + role heartbeat when no live poll process remains."""
    try:
        CONTINUOUS_POLL_PID_FILE.unlink(missing_ok=True)
    except OSError:
        pass
    try:
        from jobhunter import roles

        hb_pid, hb_alive = _supervisor_poll_heartbeat()
        if not hb_alive:
            roles.clear_role("poll")
        elif hb_pid and not _pid_is_alive(hb_pid):
            roles.clear_role("poll")
    except Exception:
        pass


def _find_orphan_continuous_poll_pid() -> int | None:
    """Locate a live continuous_poll.py when the supervised pid file is missing.

    Never returns the systemd ``jobhunter-poll`` MainPID — that process is owned
    by systemctl and must not be adopted/killed by the dashboard helper.
    """
    systemd_pid = _systemd_jobhunter_poll_pid()
    from jobhunter.platform.process import pids_matching

    # Windows cmdlines use backslashes; also match bare script name.
    patterns = (
        "scripts/continuous_poll.py",
        "scripts\\continuous_poll.py",
        "continuous_poll.py",
    )
    seen: set[int] = set()
    for pattern in patterns:
        for pid in pids_matching(pattern):
            if pid in seen:
                continue
            seen.add(pid)
            if systemd_pid is not None and pid == systemd_pid:
                continue
            if pid > 0 and _pid_is_alive(pid):
                return pid
    return None


def _cleanup_continuous_poll_stale_files() -> None:
    """Remove pid file when the supervised loop is not alive."""
    pid = _read_continuous_poll_pid()
    if pid is not None and _pid_is_alive(pid):
        return
    # Recover if poller survived a dashboard restart without rewriting the pid file.
    orphan = _find_orphan_continuous_poll_pid()
    if orphan is None and _supervisor_owns_poll():
        hb_pid, hb_alive = _supervisor_poll_heartbeat()
        if hb_alive and hb_pid:
            orphan = hb_pid
    if orphan is not None:
        try:
            CONTINUOUS_POLL_PID_FILE.parent.mkdir(parents=True, exist_ok=True)
            CONTINUOUS_POLL_PID_FILE.write_text(str(orphan), encoding="utf-8")
        except OSError:
            pass
        return
    try:
        CONTINUOUS_POLL_PID_FILE.unlink(missing_ok=True)
    except OSError:
        pass


def _poll_pid_uptime_s(pid: int | None) -> float | None:
    """Elapsed seconds for a live poll PID (POSIX ``ps`` or Windows GetProcessTimes)."""
    import os
    import time

    try:
        pid_i = int(pid) if pid is not None else 0
    except (TypeError, ValueError):
        return None
    if pid_i <= 0:
        return None
    if os.name == "nt":
        return _windows_pid_uptime_s(pid_i)
    try:
        out = subprocess.check_output(
            ["ps", "-p", str(pid_i), "-o", "etimes="],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if not out:
            return None
        return float(out.split()[0])
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return None


def _windows_pid_uptime_s(pid: int) -> float | None:
    """Best-effort process age via ``GetProcessTimes`` (no psutil)."""
    import time

    try:
        import ctypes
        from ctypes import wintypes
    except ImportError:
        return None
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return None

    class FILETIME(ctypes.Structure):
        _fields_ = [
            ("dwLowDateTime", wintypes.DWORD),
            ("dwHighDateTime", wintypes.DWORD),
        ]

    creation = FILETIME()
    exit_t = FILETIME()
    kernel_t = FILETIME()
    user_t = FILETIME()
    try:
        ok = kernel32.GetProcessTimes(
            handle,
            ctypes.byref(creation),
            ctypes.byref(exit_t),
            ctypes.byref(kernel_t),
            ctypes.byref(user_t),
        )
        if not ok:
            return None
        created_100ns = (int(creation.dwHighDateTime) << 32) | int(
            creation.dwLowDateTime
        )
        # FILETIME epoch 1601-01-01 → Unix epoch offset in 100ns ticks.
        unix_s = (created_100ns - 116444736000000000) / 10_000_000.0
        return max(0.0, float(time.time()) - float(unix_s))
    except (OSError, ValueError, TypeError, OverflowError):
        return None
    finally:
        try:
            kernel32.CloseHandle(handle)
        except Exception:
            pass


def _continuous_poll_health_snapshot() -> dict:
    """Cheap state-file snapshot for POLL hover (no due-scheduler work)."""
    out: dict = {
        "poll_started_at": None,
        "state_updated_at": None,
        "unit_count": 0,
        "source_count": 0,
        "open_circuits": [],
        "adzuna_us": None,
        "adzuna": None,
        "ats_due_count": None,
    }
    try:
        if not CONTINUOUS_POLL_STATE_FILE.is_file():
            return out
        # Multi-MB state JSON holds the web GIL for tens of seconds and stalls
        # Resolve & Fetch. Peek the header only.
        try:
            if CONTINUOUS_POLL_STATE_FILE.stat().st_size >= 350_000:
                with CONTINUOUS_POLL_STATE_FILE.open("r", encoding="utf-8", errors="replace") as fh:
                    head = fh.read(4096)
                import re as _re_peek

                for key in ("updated_at", "started_at"):
                    m = _re_peek.search(rf'"{key}"\s*:\s*"([^"]+)"', head)
                    if m:
                        out["state_updated_at" if key == "updated_at" else "poll_started_at"] = m.group(1)
                return out
        except OSError:
            return out
        raw = json.loads(CONTINUOUS_POLL_STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return out
        out["poll_started_at"] = raw.get("started_at")
        out["state_updated_at"] = raw.get("updated_at")
        units = raw.get("units") if isinstance(raw.get("units"), dict) else {}
        sources = raw.get("sources") if isinstance(raw.get("sources"), dict) else {}
        out["unit_count"] = len(units)
        out["source_count"] = len(sources)
        now = datetime.now(timezone.utc)
        due = 0
        circuits: list[dict] = []
        for uid, rec in units.items():
            if not isinstance(rec, dict):
                continue
            nd = _parse_poll_ts(rec.get("next_due_at"))
            if nd is not None and nd <= now:
                due += 1
            cu = _parse_poll_ts(rec.get("circuit_open_until"))
            if cu is not None and cu > now:
                circuits.append({
                    "id": str(uid),
                    "kind": "unit",
                    "reason": rec.get("circuit_reason"),
                    "until": rec.get("circuit_open_until"),
                })
        for sid, rec in sources.items():
            if not isinstance(rec, dict):
                continue
            nd = _parse_poll_ts(rec.get("next_due_at") or rec.get("due_at"))
            if nd is not None and nd <= now:
                due += 1
            cu = _parse_poll_ts(rec.get("circuit_open_until"))
            if cu is not None and cu > now:
                circuits.append({
                    "id": str(sid),
                    "kind": "source",
                    "reason": rec.get("circuit_reason"),
                    "until": rec.get("circuit_open_until"),
                })
            if sid in ("adzuna_us", "adzuna"):
                out[sid] = {
                    "last_checked_at": rec.get("last_checked_at"),
                    "last_exit_code": rec.get("last_exit_code"),
                    "runs": rec.get("runs"),
                    "circuit_open_until": rec.get("circuit_open_until"),
                    "circuit_reason": rec.get("circuit_reason"),
                    "outcome": rec.get("outcome"),
                }
        out["ats_due_count"] = due
        out["open_circuits"] = circuits[:12]
        out["adzuna_term_idx"] = raw.get("adzuna_term_idx")
    except Exception as e:
        print(f"warn: continuous poll health snapshot failed: {e}")
    return out


def continuous_poll_status(*, schedule_heal: bool = True) -> dict:
    """Return supervised continuous poll process state for the dashboard."""
    if schedule_heal:
        try:
            _schedule_stale_catchup_heal_if_needed()
        except Exception as e:
            print(f"warn: stale catch-up heal schedule failed: {e}")
        try:
            _schedule_poll_wedge_heal_if_needed()
        except Exception as e:
            print(f"warn: poll wedge heal schedule failed: {e}")
    _cleanup_continuous_poll_stale_files()
    systemd_pid = _systemd_jobhunter_poll_pid()
    pid = _read_continuous_poll_pid()
    hb_pid, hb_alive = (None, False)
    if _supervisor_owns_poll():
        hb_pid, hb_alive = _supervisor_poll_heartbeat()
    file_alive = pid is not None and _pid_is_alive(pid)
    # Honest process liveness (diagnostics) — independent of sticky pref.
    process_alive = bool(hb_alive or file_alive or systemd_pid is not None)
    pause = _read_continuous_poll_discovery_pause()
    discovery_running = _discovery_running_blocks_poll()
    orch = _poll_orchestrator.read_orchestrator(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
    fields = _poll_orchestrator.status_fields(orch)
    catchup = bool(fields.get("catchup")) or (_catchup_active and discovery_running)
    user_enabled = True
    try:
        from jobhunter.poll_pref import read_poll_enabled

        user_enabled = bool(read_poll_enabled())
    except Exception as e:
        print(f"warn: poll user pref read failed: {e}")
    # Sticky OmniDex Off: process may still be winding down under supervisor —
    # never report running=true when the user has poll disabled (except catch-up
    # which is an explicit On path that re-enables the pref).
    running = bool(catchup) if not user_enabled else (process_alive or catchup)
    live_pid = None
    if process_alive:
        if hb_alive and hb_pid:
            live_pid = hb_pid
        elif systemd_pid is not None:
            live_pid = systemd_pid
        elif file_alive:
            live_pid = pid
    # While sticky Off, do not advertise a pid as "the running poll".
    if not user_enabled and not catchup:
        live_pid = None
    health = _continuous_poll_health_snapshot()
    return {
        "running": running,
        "user_poll_enabled": user_enabled,
        "process_alive": process_alive,
        "pid": live_pid,
        "uptime_s": _poll_pid_uptime_s(live_pid) if live_pid else None,
        # True only when Discover forced poll OFF (restore intent on disk).
        "paused_for_discovery": bool(pause.get("active")) and not catchup,
        "restore_after_discovery": bool(pause.get("restore")) if pause.get("active") else False,
        # True while any discovery session is running (blocks poll start).
        "discovery_running": discovery_running,
        **fields,
        "catchup": catchup,
        "state_updated_at": health.get("state_updated_at"),
        "poll_started_at": health.get("poll_started_at"),
        "ats_due_count": health.get("ats_due_count"),
        "open_circuits": health.get("open_circuits") or [],
    }


def _read_continuous_poll_discovery_pause() -> dict:
    """Load Discover↔poll pause intent from disk (survives dashboard restart)."""
    return _poll_discovery_pause.read_pause_file(CONTINUOUS_POLL_DISCOVERY_PAUSE_FILE)


def _write_continuous_poll_discovery_pause(*, active: bool, restore: bool) -> dict:
    return _poll_discovery_pause.write_pause_file(
        CONTINUOUS_POLL_DISCOVERY_PAUSE_FILE,
        active=active,
        restore=restore,
        now_iso=now_iso,
        warn=print,
    )


def _pause_continuous_poll_for_discovery() -> dict:
    """Force continuous poll OFF for Discover; remember prior ON/OFF for restore.

    Idempotent: if already paused for Discover, keep the existing restore flag
    (do not treat the already-stopped process as "was off").
    Does **not** flip sticky user Off — only yields the poll process.
    """
    existing = _read_continuous_poll_discovery_pause()
    if existing.get("active"):
        status = continuous_poll_status(schedule_heal=False)
        if status.get("process_alive") or status.get("running"):
            _stop_continuous_poll_supervised(persist_user_off=False)
        return existing
    try:
        from jobhunter.poll_pref import read_poll_enabled

        was_enabled = bool(read_poll_enabled())
    except Exception:
        was_enabled = bool(continuous_poll_status(schedule_heal=False).get("running"))
    status = continuous_poll_status(schedule_heal=False)
    if status.get("process_alive") or status.get("running"):
        body, code = _stop_continuous_poll_supervised(persist_user_off=False)
        if code >= 400:
            print(f"warn: stop continuous poll for Discover failed: {body}")
    return _write_continuous_poll_discovery_pause(active=True, restore=was_enabled)


def _restore_continuous_poll_after_discovery() -> dict:
    """After Discover finishes, turn continuous poll back ON only if it was ON."""
    pause = _read_continuous_poll_discovery_pause()
    if not pause.get("active"):
        return {"ok": True, "restored": False, "reason": "not paused"}
    restore = bool(pause.get("restore"))
    _write_continuous_poll_discovery_pause(active=False, restore=False)
    if not restore:
        return {"ok": True, "restored": False, "reason": "was off"}
    if _discovery_running_blocks_poll():
        # Another Discover started before we restored — re-arm pause as ON.
        _write_continuous_poll_discovery_pause(active=True, restore=True)
        return {"ok": True, "restored": False, "reason": "discovery still running"}
    body, code = _start_continuous_poll_supervised()
    if code < 400:
        return {
            **body,
            "ok": True,
            "restored": True,
            "already_running": bool(body.get("already_running")),
        }
    if code == 409 and body.get("error") == "already running":
        return {**body, "ok": True, "restored": True, "already_running": True}
    if code >= 400:
        print(f"warn: restore continuous poll after Discover failed: {body}")
        return {**body, "ok": False, "restored": False, "error": body.get("error")}
    return {"ok": True, "restored": True, **body}


def _reconcile_continuous_poll_discovery_pause() -> None:
    """If pause file is orphaned (Discover not running), restore or clear it."""
    pause = _read_continuous_poll_discovery_pause()
    if not pause.get("active"):
        return
    if _discovery_running_blocks_poll() or is_session_running(DISCOVERY_SESSION_KEY):
        # Ensure poll stays off while Discover owns the pipeline.
        if continuous_poll_status().get("running") or continuous_poll_status().get("process_alive"):
            _stop_continuous_poll_supervised(persist_user_off=False)
        return
    try:
        _restore_continuous_poll_after_discovery()
    except Exception as e:
        print(f"warn: reconcile continuous poll discovery pause failed: {e}")


def _continuous_poll_mod():
    import continuous_poll as cp  # noqa: E402
    return cp


def continuous_poll_sources_payload() -> dict:
    """GET /api/continuous-poll/sources — current per-source ON/OFF map."""
    return _continuous_poll_mod().poll_sources_api_get()


def save_continuous_poll_sources(payload: dict | None) -> dict:
    """POST/PATCH /api/continuous-poll/sources — set one or all sources."""
    return _continuous_poll_mod().poll_sources_api_save(payload)


def _poll_hhmm(ts: str | None) -> str:
    """Format ISO ts as local HH:MM for compact activity lines."""
    if not ts:
        return "--:--"
    try:
        raw = str(ts).strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local = dt.astimezone()
        return local.strftime("%H:%M")
    except Exception:
        return str(ts)[11:16] if len(str(ts)) >= 16 else "--:--"


def _poll_source_from_unit(unit_id: str | None, platform: str | None = None) -> str | None:
    if platform:
        return str(platform).strip() or None
    uid = str(unit_id or "").strip()
    if not uid:
        return None
    if ":" in uid:
        return uid.split(":", 1)[0] or None
    return uid or None


def _parse_poll_ts(ts: str | None) -> datetime | None:
    """Parse poll metrics ISO timestamp to aware UTC datetime."""
    if not ts:
        return None
    try:
        raw = str(ts).strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _count_poll_requests(
    metrics_rows: list[dict],
    *,
    now: datetime | None = None,
    window_s: float = 600.0,
) -> dict:
    """Count ``type=request`` lines: total in rows + last ``window_s`` seconds.

    Also returns a per-source breakdown for future UI use.
    """
    now_dt = now or datetime.now(timezone.utc)
    cutoff = now_dt - timedelta(seconds=window_s)
    total = 0
    recent = 0
    by_source: dict[str, int] = {}
    by_source_10m: dict[str, int] = {}
    for row in metrics_rows:
        if row.get("type") != "request":
            continue
        total += 1
        src = _poll_source_from_unit(
            row.get("unit_id"), row.get("platform") or row.get("source_id")
        ) or row.get("host") or "unknown"
        src = str(src)
        by_source[src] = by_source.get(src, 0) + 1
        ts = _parse_poll_ts(row.get("ts"))
        if ts is not None and ts >= cutoff:
            recent += 1
            by_source_10m[src] = by_source_10m.get(src, 0) + 1
    return {
        "request_count_total": total,
        "request_count_10m": recent,
        "request_count_by_source": by_source,
        "request_count_by_source_10m": by_source_10m,
    }


def _poll_day_lane_for_source(source_id: str) -> str:
    """Map poll source id → discovery graph lane (scout / feeds / ats)."""
    sid = str(source_id or "").strip().lower()
    if sid in ("indeed", "linkedin"):
        return "scout"
    ats = {
        "greenhouse", "lever", "ashby", "recruitee", "personio",
        "smartrecruiters", "workable", "rippling", "breezy", "bamboohr",
        "teamtailor", "jazzhr", "pinpoint", "workday", "icims", "jobvite",
    }
    if sid in ats:
        return "ats"
    return "feeds"


def _empty_pipeline_module_row() -> dict[str, int]:
    return {"in": 0, "fwd": 0, "drop": 0, "waiting": 0, "completed": 0}


def _poll_daily_log_path(day_iso: str, *, logs_dir: Path | None = None) -> Path:
    """``logs/poll_daily_YYYY-MM-DD.json`` — one file per local calendar day."""
    base = logs_dir
    if base is None:
        try:
            base = Path(POLL_METRICS_FILE).parent
        except Exception:
            base = Path("logs")
    return Path(base) / f"poll_daily_{day_iso}.json"


# Throttle disk writes from frequent /activity polls (same day, unchanged).
_last_poll_daily_write_fp: str | None = None
_last_poll_daily_write_mono: float = 0.0
_POLL_DAILY_WRITE_MIN_INTERVAL_S = 30.0

# Activity response TTL / cache / lock are defined on server.py (adopted
# LOAD_GLOBAL). Do not construct threading.Lock here — this module has no
# import threading and is imported before server binds names.


def _source_day_bucket() -> dict[str, int]:
    return {
        "changed": 0,
        "unchanged": 0,
        "failed": 0,
        "relevant_new": 0,
        "boards": 0,
    }


def _aggregate_poll_day_totals(
    metrics_rows: list[dict],
    *,
    now: datetime | None = None,
    open_pulled_today: int | None = None,
) -> dict:
    """Midnight→midnight poll activity for the discovery graph (poll TZ).

    Uses ``JOBHUNTER_POLL_TZ`` / America/New_York. Counts ``type=board``
    checks and ``relevant_new`` merges from ``poll_metrics.jsonl`` for today's
    local calendar date only — not the current idle Discover tick.

    Canonical logged shape (also nested under the richer UI payload)::

        {date, tz, sources: {sid: {changed, unchanged, failed, relevant_new}},
         nodes: {merge: {in,fwd,...}, ...}}
    """
    try:
        from poll_units import poll_tz
        tz = poll_tz()
        tz_name = getattr(tz, "key", None) or str(tz)
    except Exception:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("America/New_York")
        tz_name = "America/New_York"

    now_dt = now or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    today = now_dt.astimezone(tz).date()
    today_iso = today.isoformat()

    sources: dict[str, dict[str, int]] = {}
    boards_total = 0
    boards_changed = 0
    boards_unchanged = 0
    boards_failed = 0
    relevant_new = 0
    ticks = 0
    rows_today = 0

    # Prefer newest→oldest so a truncated metrics window still covers "today"
    # until we cross midnight, then stop (older days not needed).
    for row in reversed(metrics_rows or []):
        if not isinstance(row, dict):
            continue
        ts = _parse_poll_ts(row.get("ts"))
        if ts is None:
            continue
        local_day = ts.astimezone(tz).date()
        if local_day > today:
            continue
        if local_day < today:
            break
        rows_today += 1
        rtype = row.get("type")
        if rtype == "tick":
            ticks += 1
            continue
        if rtype != "board":
            continue
        boards_total += 1
        outcome = str(row.get("outcome") or "unknown")
        src = _poll_source_from_unit(
            row.get("unit_id"), row.get("platform") or row.get("source_id")
        ) or "unknown"
        src = str(src)
        bucket = sources.setdefault(src, _source_day_bucket())
        bucket["boards"] += 1
        if outcome == "changed":
            boards_changed += 1
            bucket["changed"] += 1
        elif outcome == "unchanged":
            boards_unchanged += 1
            bucket["unchanged"] += 1
        elif outcome == "failed":
            boards_failed += 1
            bucket["failed"] += 1
        try:
            rn = int(row.get("relevant_new") or 0)
        except (TypeError, ValueError):
            rn = 0
        if rn:
            relevant_new += rn
            bucket["relevant_new"] += rn

    by_source = {sid: int(b["boards"]) for sid, b in sources.items()}
    by_source_changed = {
        sid: int(b["changed"]) for sid, b in sources.items() if b["changed"]
    }

    lane_boards = {"scout": 0, "feeds": 0, "ats": 0}
    lane_by_source: dict[str, dict[str, int]] = {
        "scout": {}, "feeds": {}, "ats": {},
    }
    for sid, n in by_source.items():
        lane = _poll_day_lane_for_source(sid)
        lane_boards[lane] = lane_boards.get(lane, 0) + int(n)
        lane_by_source.setdefault(lane, {})[sid] = int(n)

    pulled = 0
    try:
        if open_pulled_today is not None:
            pulled = max(0, int(open_pulled_today))
    except (TypeError, ValueError):
        pulled = 0
    # Prefer honest Open ingest count when metrics relevant_new is zero
    # (common when merge attribution lagged) but boards still ran.
    jobs_new = max(relevant_new, pulled)

    def _row(inn: int, fwd: int | None = None, *, completed: int | None = None) -> dict:
        out = _empty_pipeline_module_row()
        inn_i = max(0, int(inn or 0))
        fwd_i = inn_i if fwd is None else max(0, int(fwd))
        out["in"] = inn_i
        out["fwd"] = fwd_i
        out["completed"] = inn_i if completed is None else max(0, int(completed))
        return out

    scout_n = lane_boards["scout"]
    feeds_n = lane_boards["feeds"]
    ats_n = lane_boards["ats"]
    pre_n = scout_n + feeds_n
    nodes = {
        "tracker": _row(0),
        "scout": _row(scout_n),
        "feeds": _row(feeds_n),
        "ats": _row(ats_n),
        "pre_ats": _row(pre_n),
        "ats_pool": _row(ats_n),
        # Board checks in → jobs newly opened (when known) forwarded.
        "merge": _row(boards_total, jobs_new, completed=jobs_new),
        "dedup_jobs": _row(jobs_new),
        "backfill_jd": _row(0),
        "resolve": _row(0),
        # Tag/prune/dropped stay 0 unless a separate event stream exists —
        # do not invent from board checks.
        "tag": _row(0),
        "prune": _row(0),
        # Open.completed left 0 so UI keeps store-wide Open queue size.
        "open": _row(jobs_new, jobs_new, completed=0),
        "dropped": _row(0),
    }
    for lane, lane_sources in lane_by_source.items():
        if lane in nodes and lane_sources:
            nodes[lane]["by_source"] = {
                sid: {"in": n, "fwd": n, "drop": 0, "waiting": 0, "completed": n}
                for sid, n in lane_sources.items()
            }
    if lane_by_source.get("scout") or lane_by_source.get("feeds"):
        pre_bs: dict[str, dict] = {}
        for sid, n in {
            **lane_by_source.get("scout", {}),
            **lane_by_source.get("feeds", {}),
        }.items():
            pre_bs[sid] = {"in": n, "fwd": n, "drop": 0, "waiting": 0, "completed": n}
        nodes["pre_ats"]["by_source"] = pre_bs
    if lane_by_source.get("ats"):
        nodes["ats_pool"]["by_source"] = {
            sid: {"in": n, "fwd": n, "drop": 0, "waiting": 0, "completed": n}
            for sid, n in lane_by_source["ats"].items()
        }

    # Compact sources map for the on-disk schema (no listing bodies / PII).
    sources_out = {
        sid: {
            "changed": int(b["changed"]),
            "unchanged": int(b["unchanged"]),
            "failed": int(b["failed"]),
            "relevant_new": int(b["relevant_new"]),
            "boards": int(b["boards"]),
        }
        for sid, b in sorted(sources.items())
    }

    return {
        # Canonical logged fields (preferred shared schema).
        "date": today_iso,
        "tz": tz_name,
        "sources": sources_out,
        "nodes": nodes,
        # UI / activity extras (same midnight window).
        "day": today_iso,
        "rows_today": rows_today,
        "ticks": ticks,
        "boards_total": boards_total,
        "boards_changed": boards_changed,
        "boards_unchanged": boards_unchanged,
        "boards_failed": boards_failed,
        "relevant_new": relevant_new,
        "jobs_new": jobs_new,
        "open_pulled_today": pulled,
        "by_source": by_source,
        "by_source_changed": by_source_changed,
        "lane_boards": lane_boards,
        "pipeline_counts": nodes,
    }


def _persist_poll_day_totals(
    day_totals: dict,
    *,
    force: bool = False,
    logs_dir: Path | None = None,
) -> Path | None:
    """Write ``logs/poll_daily_YYYY-MM-DD.json`` (atomic replace). Keep prior days.

    Throttled so frequent /activity polls do not hammer disk; midnight rollover
    always creates a new file via the date in the filename.
    """
    global _last_poll_daily_write_fp, _last_poll_daily_write_mono
    if not isinstance(day_totals, dict):
        return None
    day_iso = str(day_totals.get("date") or day_totals.get("day") or "").strip()
    if not day_iso:
        return None
    path = _poll_daily_log_path(day_iso, logs_dir=logs_dir)
    sources = day_totals.get("sources") if isinstance(day_totals.get("sources"), dict) else {}
    nodes = day_totals.get("nodes") or day_totals.get("pipeline_counts") or {}
    if not isinstance(nodes, dict):
        nodes = {}
    # Fingerprint for throttle (counts only — no secrets).
    fp = "|".join([
        day_iso,
        str(day_totals.get("boards_total") or 0),
        str(day_totals.get("relevant_new") or 0),
        str(day_totals.get("jobs_new") or 0),
        str(day_totals.get("open_pulled_today") or 0),
        str(len(sources)),
        str(sum(int((s or {}).get("boards") or 0) for s in sources.values())),
    ])
    now_mono = time.monotonic()
    if (
        not force
        and fp == _last_poll_daily_write_fp
        and (now_mono - _last_poll_daily_write_mono) < _POLL_DAILY_WRITE_MIN_INTERVAL_S
    ):
        return path if path.is_file() else None

    payload = {
        "date": day_iso,
        "tz": day_totals.get("tz") or "America/New_York",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "sources": sources,
        "nodes": {
            nid: {
                "in": int((nrow or {}).get("in") or 0),
                "fwd": int((nrow or {}).get("fwd") or 0),
                "drop": int((nrow or {}).get("drop") or 0),
                "completed": int((nrow or {}).get("completed") or 0),
            }
            for nid, nrow in nodes.items()
            if isinstance(nrow, dict)
        },
        "boards_total": int(day_totals.get("boards_total") or 0),
        "boards_changed": int(day_totals.get("boards_changed") or 0),
        "boards_unchanged": int(day_totals.get("boards_unchanged") or 0),
        "boards_failed": int(day_totals.get("boards_failed") or 0),
        "ticks": int(day_totals.get("ticks") or 0),
        "relevant_new": int(day_totals.get("relevant_new") or 0),
        "jobs_new": int(day_totals.get("jobs_new") or 0),
        "open_pulled_today": int(day_totals.get("open_pulled_today") or 0),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        tmp.replace(path)
        _last_poll_daily_write_fp = fp
        _last_poll_daily_write_mono = now_mono
        return path
    except OSError as e:
        print(f"warn: poll_daily log write failed: {e}")
        return None


def _open_pulled_today_count(*, now: datetime | None = None) -> int | None:
    """Best-effort Open-ingest count for today (ET). None if jobs unavailable.

    Never ``load_all_as_dict`` / ``read_jobs()`` — /activity is on the first
    paint path and must not hydrate 5k payloads on the HTTP thread.
    """
    try:
        from stats_aggregate import count_open_pulled_today
    except Exception:
        return None
    data = None
    try:
        with _jobs_snapshot_lock:
            cached = _jobs_snapshot.get("data")
        if isinstance(cached, dict):
            data = cached
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    try:
        jobs = list(data.get("jobs") or [])
        return int(count_open_pulled_today(jobs, now=now))
    except Exception:
        return None


def _enrich_day_totals_jobs_new(day_totals: dict, *, now: datetime | None = None) -> dict:
    """Fold Coverage ``open_pulled_today`` into day totals when metrics relevant_new is thin."""
    if not isinstance(day_totals, dict):
        return day_totals
    pulled = _open_pulled_today_count(now=now)
    if pulled is None:
        return day_totals
    day_totals["open_pulled_today"] = int(pulled)
    jobs_new = max(int(day_totals.get("relevant_new") or 0), int(pulled))
    day_totals["jobs_new"] = jobs_new
    nodes = day_totals.get("nodes")
    if isinstance(nodes, dict):
        for key in ("merge", "dedup_jobs", "open"):
            row = nodes.get(key)
            if not isinstance(row, dict):
                continue
            if key == "merge":
                row["fwd"] = jobs_new
                row["completed"] = jobs_new
            elif key == "dedup_jobs":
                row["in"] = jobs_new
                row["fwd"] = jobs_new
                row["completed"] = jobs_new
            elif key == "open":
                row["in"] = jobs_new
                row["fwd"] = jobs_new
                # completed stays 0 — UI keeps store-wide Open size
    if day_totals.get("pipeline_counts") is not nodes and isinstance(nodes, dict):
        day_totals["pipeline_counts"] = nodes
    return day_totals


def _format_poll_activity_line(row: dict) -> str | None:
    """Human-readable one-liner for the continuous-poll log window."""
    rtype = row.get("type")
    hhmm = _poll_hhmm(row.get("ts"))
    if rtype == "tick":
        scheduled = row.get("units_scheduled")
        if scheduled is None:
            scheduled = row.get("units_planned")
        completed = row.get("units_completed")
        if completed is None:
            completed = row.get("units_run")
        new_urls = row.get("new_urls")
        relevant = row.get("relevant_new")
        parts = [f"tick {scheduled if scheduled is not None else '?'} units"]
        if completed is not None:
            parts[0] = f"tick {completed}/{scheduled if scheduled is not None else '?'} units"
        extras = []
        if new_urls is not None:
            extras.append(f"{new_urls} new")
        if relevant is not None:
            extras.append(f"{relevant} relevant")
        if extras:
            parts.append(", ".join(extras))
        if row.get("discover_yielded"):
            parts.append("(yielded to Discover)")
        return f"{hhmm} {' · '.join(parts)}"
    if rtype == "board":
        src = _poll_source_from_unit(row.get("unit_id"), row.get("platform") or row.get("source_id"))
        unit = row.get("unit_id") or src or "?"
        # Prefer short label: greenhouse/okta over greenhouse:okta
        label = str(unit).replace(":", "/", 1) if unit else "?"
        outcome = row.get("outcome") or "unknown"
        bits = [f"{hhmm} {label} → {outcome}"]
        new_urls = row.get("new_urls")
        relevant = row.get("relevant_new")
        if outcome == "changed" and (new_urls is not None or relevant is not None):
            detail = []
            if new_urls is not None:
                detail.append(f"+{new_urls} new")
            if relevant is not None:
                detail.append(f"{relevant} relevant")
            if detail:
                bits.append(f"({', '.join(detail)})")
        return " ".join(bits)
    if rtype == "yield":
        status = row.get("discover_status") or "running"
        return f"{hhmm} yield → Discover ({status})"
    if rtype == "request":
        src = row.get("source_id") or row.get("platform") or row.get("host") or "request"
        status = row.get("status")
        err = row.get("error_type")
        if row.get("was_304"):
            return f"{hhmm} {src} → unchanged (304)"
        if err:
            return f"{hhmm} {src} → failed ({err})"
        if status:
            return f"{hhmm} {src} → HTTP {status}"
        return f"{hhmm} {src} → request"
    return None


def _compact_poll_event(row: dict) -> dict:
    """Strip bulky fields; keep UI-relevant keys only (no secrets)."""
    keep = (
        "type", "ts", "platform", "unit_id", "source_id", "outcome",
        "new_urls", "relevant_new", "urls_seen", "last_change_at",
        "tick_ms", "units_scheduled", "units_completed", "units_planned",
        "units_run", "discover_yielded", "discover_status", "host",
        "status", "was_304", "error_type", "url_class",
    )
    out = {k: row[k] for k in keep if k in row and row[k] is not None}
    return out


def _activity_jsonl_tail(path, *, max_lines: int = 400, max_bytes: int = 262144) -> list:
    """Last JSONL rows without reading a multi-MB file into the web process."""
    import json as _json

    try:
        size = path.stat().st_size
    except OSError:
        return []
    try:
        with path.open("rb") as fh:
            fh.seek(max(0, size - max_bytes))
            blob = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    lines = [ln for ln in blob.splitlines() if ln.strip()]
    if size > max_bytes and lines:
        lines = lines[1:]
    rows = []
    for ln in lines[-max_lines:]:
        try:
            row = _json.loads(ln)
        except _json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _day_totals_from_daily_file() -> dict | None:
    """Small poll_daily JSON instead of re-aggregating multi-MB metrics."""
    import json as _json
    from datetime import datetime as _dt
    from datetime import timezone as _tz

    try:
        day = _dt.now(_tz.utc).strftime("%Y-%m-%d")
    except Exception:
        return None
    path = _poll_daily_log_path(day)
    if not path.is_file():
        return None
    try:
        raw = _json.loads(path.read_text(encoding="utf-8"))
    except (OSError, _json.JSONDecodeError, UnicodeError):
        return None
    return raw if isinstance(raw, dict) else None


def continuous_poll_activity(*, limit: int = 80) -> dict:
    """Recent continuous-poll activity for the live dashboard panel.

    Combines ``logs/poll_metrics.jsonl`` (tick/board/yield + request summary)
    with recent unit/source updates from ``logs/continuous_poll_state.json``.
    """
    limit = max(10, min(int(limit or 80), 200))
    now_mono = time.monotonic()
    try:
        lock = _activity_response_lock
        cached = _activity_response_cache
        ttl = float(_ACTIVITY_RESPONSE_TTL_S)
        with lock:
            if (
                cached.get("payload") is not None
                and cached.get("limit") == limit
                and (now_mono - float(cached.get("mono") or 0.0)) < ttl
            ):
                return cached["payload"]
    except Exception:
        pass

    status = continuous_poll_status()

    metrics_rows: list[dict] = []
    # Large tail so request totals / 10m window stay accurate (file rotates ~10MB).
    metrics_scan_rows: list[dict] = []
    activity_heavy = False
    try:
        state_n = (
            CONTINUOUS_POLL_STATE_FILE.stat().st_size
            if CONTINUOUS_POLL_STATE_FILE.is_file()
            else 0
        )
    except OSError:
        state_n = 0
    try:
        metrics_n = POLL_METRICS_FILE.stat().st_size if POLL_METRICS_FILE.is_file() else 0
    except OSError:
        metrics_n = 0
    activity_heavy = state_n >= 350_000 or metrics_n >= 350_000
    try:
        if activity_heavy:
            # Do not json-parse rotated multi-MB logs on the HTTP thread.
            metrics_scan_rows = _activity_jsonl_tail(POLL_METRICS_FILE, max_lines=400)
            metrics_rows = metrics_scan_rows
        else:
            from poll_log import read_rotated_metrics

            metrics_scan_rows = read_rotated_metrics(POLL_METRICS_FILE)
            metrics_rows = metrics_scan_rows[-max(limit * 4, 200):] if metrics_scan_rows else []
    except Exception:
        metrics_rows = []
        metrics_scan_rows = []

    request_counts = _count_poll_requests(metrics_scan_rows or metrics_rows)
    if activity_heavy:
        day_totals = _day_totals_from_daily_file() or _aggregate_poll_day_totals(
            metrics_scan_rows or metrics_rows
        )
    else:
        day_totals = _aggregate_poll_day_totals(metrics_scan_rows or metrics_rows)
        try:
            day_totals = _enrich_day_totals_jobs_new(day_totals)
        except Exception as e:
            print(f"warn: poll day open_pulled enrich skipped: {e}")
        try:
            _persist_poll_day_totals(day_totals)
        except Exception as e:
            print(f"warn: poll_daily persist skipped: {e}")

    preferred: list[dict] = []
    request_summary: list[dict] = []
    for row in metrics_rows:
        rtype = row.get("type")
        if rtype in ("tick", "board", "yield", "scheduler_decision", "circuit"):
            preferred.append(row)
        elif rtype == "request":
            request_summary.append(row)

    # Prefer tick/board; fill remaining slots with a thin request sample.
    selected = preferred[-limit:]
    if len(selected) < limit and request_summary:
        need = limit - len(selected)
        # Keep only one request per host/status to avoid noise.
        seen_req: set[tuple] = set()
        thin: list[dict] = []
        for row in reversed(request_summary):
            key = (row.get("host"), row.get("status"), row.get("error_type"), row.get("source_id"))
            if key in seen_req:
                continue
            seen_req.add(key)
            thin.append(row)
            if len(thin) >= need:
                break
        selected = list(reversed(thin)) + selected
        selected = selected[-limit:]

    # Recent units/sources from state (board events may not be emitted yet).
    recent_units: list[dict] = []
    recent_sources: list[dict] = []
    state_updated_at = None
    try:
        if (not activity_heavy) and CONTINUOUS_POLL_STATE_FILE.is_file():
            raw_state = json.loads(
                CONTINUOUS_POLL_STATE_FILE.read_text(encoding="utf-8")
            )
            if isinstance(raw_state, dict):
                state_updated_at = raw_state.get("updated_at")
                units = raw_state.get("units") or {}
                if isinstance(units, dict):
                    scored: list[tuple[str, str, dict]] = []
                    for uid, rec in units.items():
                        if not isinstance(rec, dict):
                            continue
                        ts = rec.get("last_checked_at") or ""
                        if not ts:
                            continue
                        scored.append((str(ts), str(uid), rec))
                    scored.sort(key=lambda x: x[0], reverse=True)
                    for ts, uid, rec in scored[:40]:
                        platform = _poll_source_from_unit(uid)
                        recent_units.append({
                            "unit_id": uid,
                            "platform": platform,
                            "outcome": rec.get("outcome"),
                            "ts": ts,
                            "tier": rec.get("tier"),
                            "runs": rec.get("runs"),
                        })
                sources = raw_state.get("sources") or {}
                if isinstance(sources, dict):
                    src_scored: list[tuple[str, str, dict]] = []
                    for sid, rec in sources.items():
                        if not isinstance(rec, dict):
                            continue
                        ts = rec.get("last_checked_at") or ""
                        if not ts:
                            continue
                        src_scored.append((str(ts), str(sid), rec))
                    src_scored.sort(key=lambda x: x[0], reverse=True)
                    for ts, sid, rec in src_scored[:20]:
                        recent_sources.append({
                            "source_id": sid,
                            "outcome": rec.get("outcome"),
                            "ts": ts,
                            "last_exit_code": rec.get("last_exit_code"),
                            "runs": rec.get("runs"),
                        })
    except Exception:
        pass

    # Synthesize board-like lines from state when metrics lack board events.
    has_board = any(r.get("type") == "board" for r in selected)
    synthetic_boards: list[dict] = []
    if not has_board:
        for u in recent_units[:25]:
            synthetic_boards.append({
                "type": "board",
                "ts": u.get("ts"),
                "unit_id": u.get("unit_id"),
                "platform": u.get("platform"),
                "outcome": u.get("outcome") or "unknown",
                "relevant_new": None,
                "synthetic": True,
            })
        for s in recent_sources[:10]:
            synthetic_boards.append({
                "type": "board",
                "ts": s.get("ts"),
                "unit_id": s.get("source_id"),
                "platform": s.get("source_id"),
                "source_id": s.get("source_id"),
                "outcome": s.get("outcome") or (
                    "changed" if s.get("last_exit_code") == 0 else "unknown"
                ),
                "relevant_new": None,
                "synthetic": True,
            })

    display_rows = list(selected)
    if synthetic_boards:
        # Merge + sort by ts, keep last `limit`
        display_rows = sorted(
            display_rows + synthetic_boards,
            key=lambda r: str(r.get("ts") or ""),
        )[-limit:]

    lines: list[dict] = []
    for row in display_rows:
        text = _format_poll_activity_line(row)
        if not text:
            continue
        lines.append({
            "ts": row.get("ts"),
            "kind": row.get("type") or "event",
            "text": text,
            "source_id": _poll_source_from_unit(
                row.get("unit_id"), row.get("platform") or row.get("source_id")
            ),
            "outcome": row.get("outcome"),
            "synthetic": bool(row.get("synthetic")),
        })

    by_source: dict[str, int] = {}
    for row in display_rows:
        if row.get("type") not in ("board", "request") and not row.get("synthetic"):
            continue
        src = _poll_source_from_unit(
            row.get("unit_id"), row.get("platform") or row.get("source_id")
        )
        if not src:
            continue
        by_source[src] = by_source.get(src, 0) + 1
    for u in recent_units[:20]:
        src = u.get("platform")
        if src:
            by_source[src] = by_source.get(src, 0) + 1

    # Last outcome / unit / tick from newest preferred data.
    last_tick_at = None
    last_unit = None
    last_source = None
    last_outcome = None
    new_urls = None
    relevant_new = None
    for row in reversed(display_rows):
        if row.get("type") == "tick" and last_tick_at is None:
            last_tick_at = row.get("ts")
        if row.get("type") == "board" and last_unit is None:
            last_unit = row.get("unit_id")
            last_source = _poll_source_from_unit(
                row.get("unit_id"), row.get("platform") or row.get("source_id")
            )
            last_outcome = row.get("outcome")
            if row.get("new_urls") is not None:
                new_urls = row.get("new_urls")
            if row.get("relevant_new") is not None:
                relevant_new = row.get("relevant_new")
        if last_tick_at and last_unit:
            break
    if last_tick_at is None and state_updated_at:
        last_tick_at = state_updated_at
    if last_unit is None and recent_units:
        last_unit = recent_units[0].get("unit_id")
        last_source = recent_units[0].get("platform")
        last_outcome = recent_units[0].get("outcome")

    active_sources = sorted(by_source.keys(), key=lambda s: (-by_source[s], s))[:12]

    health = _continuous_poll_health_snapshot()
    # Prefer activity-derived state_updated_at when present.
    if state_updated_at and not health.get("state_updated_at"):
        health["state_updated_at"] = state_updated_at

    out = {
        **status,
        "last_tick_at": last_tick_at,
        "last_source": last_source,
        "last_unit": last_unit,
        "last_outcome": last_outcome,
        "new_urls": new_urls,
        "relevant_new": relevant_new,
        "by_source": by_source,
        "active_sources": active_sources,
        "lines": lines[-limit:],
        "events": [_compact_poll_event(r) for r in selected[-min(40, limit):]],
        "recent_units": recent_units[:25],
        "state_updated_at": state_updated_at or health.get("state_updated_at"),
        "request_count_total": request_counts["request_count_total"],
        "request_count_10m": request_counts["request_count_10m"],
        "request_count_by_source": request_counts["request_count_by_source"],
        "request_count_by_source_10m": request_counts["request_count_by_source_10m"],
        "day_totals": day_totals,
        "poll_started_at": health.get("poll_started_at"),
        "unit_count": health.get("unit_count"),
        "source_count": health.get("source_count"),
        "ats_due_count": health.get("ats_due_count"),
        "open_circuits": health.get("open_circuits") or [],
        "adzuna_us": health.get("adzuna_us"),
        "adzuna": health.get("adzuna"),
        "adzuna_term_idx": health.get("adzuna_term_idx"),
    }
    try:
        with _activity_response_lock:
            _activity_response_cache["limit"] = limit
            _activity_response_cache["mono"] = time.monotonic()
            _activity_response_cache["payload"] = out
    except Exception:
        pass
    return out


def _schedule_stale_catchup_heal_if_needed(*, force: bool = False) -> None:
    """Kick timer heal on a daemon thread — never block status/activity GET."""
    global _stale_catchup_heal_thread
    if _stale_catchup_heal_active:
        return
    now_mono = time.monotonic()
    if not force and (now_mono - _last_stale_catchup_heal_check_mono) < _STALE_CATCHUP_HEAL_CHECK_INTERVAL_S:
        return
    with _stale_catchup_heal_schedule_lock:
        if _stale_catchup_heal_active:
            return
        t = _stale_catchup_heal_thread
        if t is not None and t.is_alive():
            return

        def _run() -> None:
            try:
                _heal_stale_catchup_if_needed(force=force)
            except Exception as e:
                print(f"warn: stale catch-up heal thread failed: {e}")

        _stale_catchup_heal_thread = threading.Thread(
            target=_run,
            daemon=True,
            name="stale-catchup-heal",
        )
        _stale_catchup_heal_thread.start()


def _poll_state_stale_seconds() -> float | None:
    """Seconds since continuous_poll_state.json updated_at (None if unknown)."""
    try:
        if not CONTINUOUS_POLL_STATE_FILE.is_file():
            return None
        raw = json.loads(CONTINUOUS_POLL_STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return None
        ts = _parse_poll_ts(raw.get("updated_at"))
        if ts is None:
            return None
        return max(0.0, (datetime.now(timezone.utc) - ts).total_seconds())
    except Exception:
        return None


def _heal_wedged_poll_if_needed(*, force: bool = False) -> dict | None:
    """Restart poll when PID is alive but state file stopped updating."""
    global _last_poll_wedge_heal_check_mono, _poll_wedge_heal_active
    if _poll_wedge_heal_active:
        return None
    now_mono = time.monotonic()
    if not force and (now_mono - _last_poll_wedge_heal_check_mono) < _POLL_WEDGE_HEAL_CHECK_INTERVAL_S:
        return None
    _last_poll_wedge_heal_check_mono = now_mono

    try:
        from jobhunter.poll_pref import read_poll_enabled

        if not read_poll_enabled():
            return None
    except Exception:
        pass

    pause = _read_continuous_poll_discovery_pause()
    if pause.get("active"):
        return None
    if _discovery_running_blocks_poll():
        return None
    orch = _poll_orchestrator.read_orchestrator(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
    if str(orch.get("intent") or "").lower() != "on":
        return None
    pid = _read_continuous_poll_pid()
    if pid is None or not _pid_is_alive(pid):
        return None
    if _catchup_active or bool(orch.get("state") == "catchup"):
        return None
    stale_s = _poll_state_stale_seconds()
    if stale_s is None or stale_s < _POLL_WEDGE_STALE_S:
        return None

    if _supervisor_owns_poll():
        print(
            f"coverage: wedged poll heal skipped (supervisor owns poll, "
            f"state stale {int(stale_s)}s) — yield only"
        )
        return {
            "ok": True,
            "reason": "wedged_poll_yield_only",
            "stale_s": int(stale_s),
            "skipped_supervisor": True,
        }
    print(f"coverage: wedged poll heal (state stale {int(stale_s)}s) — restarting")
    _poll_wedge_heal_active = True
    try:
        stop_body, stop_code = _stop_continuous_poll_supervised(persist_user_off=False)
        start_body, start_code = _start_continuous_poll_supervised(
            persist_user_on=False,
        )
        return {
            "ok": start_code < 400,
            "reason": "wedged_poll",
            "stale_s": int(stale_s),
            "stop": stop_body,
            "start": start_body,
            "start_code": start_code,
        }
    finally:
        _poll_wedge_heal_active = False


def _schedule_poll_wedge_heal_if_needed(*, force: bool = False) -> None:
    """Kick wedged-poll heal on a daemon thread — never block status GET."""
    global _poll_wedge_heal_thread
    if _poll_wedge_heal_active:
        return
    now_mono = time.monotonic()
    if not force and (now_mono - _last_poll_wedge_heal_check_mono) < _POLL_WEDGE_HEAL_CHECK_INTERVAL_S:
        return
    with _poll_wedge_heal_schedule_lock:
        if _poll_wedge_heal_active:
            return
        t = _poll_wedge_heal_thread
        if t is not None and t.is_alive():
            return

        def _run() -> None:
            try:
                _heal_wedged_poll_if_needed(force=force)
            except Exception as e:
                print(f"warn: poll wedge heal thread failed: {e}")

        _poll_wedge_heal_thread = threading.Thread(
            target=_run,
            daemon=True,
            name="poll-wedge-heal",
        )
        _poll_wedge_heal_thread.start()


def _heal_stale_catchup_if_needed(*, force: bool = False) -> dict | None:
    """Timeout heal: stranded catch-up / incomplete merge → force polling.

    Soft timer (default 45m): when Discover is *not* live. Hard timer
    (default 360m): also force-finishes a live hung catch-up. Runs at most
    every ~30s from status polls (or immediately when ``force``).
    """
    global _last_stale_catchup_heal_check_mono, _catchup_lookback_override_days
    global _catchup_active, _stale_catchup_heal_active
    if _stale_catchup_heal_active:
        return None
    now_mono = time.monotonic()
    if not force and (now_mono - _last_stale_catchup_heal_check_mono) < _STALE_CATCHUP_HEAL_CHECK_INTERVAL_S:
        return None
    _last_stale_catchup_heal_check_mono = now_mono

    if not _poll_orchestrator.merge_enabled():
        return None
    try:
        from jobhunter.poll_pref import read_poll_enabled

        if not read_poll_enabled():
            return None
    except Exception:
        pass
    discovery_running = bool(
        _discovery_running_blocks_poll() or is_session_running(DISCOVERY_SESSION_KEY)
    )
    orch = _poll_orchestrator.read_orchestrator(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
    checkpoint = None
    try:
        checkpoint = _load_discovery_checkpoint()
    except Exception:
        checkpoint = None
    should, reason = _poll_orchestrator.should_force_polling_heal(
        orch,
        checkpoint,
        discovery_running=discovery_running,
    )
    if not should:
        return None

    print(f"coverage: stale catch-up/incomplete heal ({reason}) — forcing polling")
    _stale_catchup_heal_active = True
    try:
        _catchup_lookback_override_days = None
        _catchup_active = False
        # Hard timeout while Discover is live: force-finish the hung catch-up.
        if reason == "hard_timeout_live_catchup" and discovery_running:
            try:
                _force_finish_stuck_discovery_abort(
                    detail=f"Aborted — catch-up hard timeout ({reason})",
                )
            except Exception as e:
                print(f"warn: force-finish hung catch-up failed: {e}")
        # Merge any listing files from this run *before* clearing checkpoint /
        # marking polling — timeout must never mean "success with orphans".
        merge_result: dict = {"ok": True, "merged": 0, "reason": "skipped"}
        try:
            merge_result = _ingest_stranded_listings(reason=f"timeout_{reason}")
        except Exception as e:
            merge_result = {"ok": False, "error": str(e), "merged": 0}
            print(f"warn: timeout heal merge failed: {e}")
        backup = None
        try:
            backup = _backup_discovery_checkpoint(suffix=f"stale-{reason}")
        except Exception:
            backup = None
        heal = {"ok": True, "reason": reason, "backup": backup}
        try:
            heal = _heal_stranded_discovery_checkpoint(reason=f"stale_{reason}")
            if backup and not heal.get("backup"):
                heal["backup"] = backup
        except Exception as e:
            heal = {"ok": False, "error": str(e), "reason": reason, "backup": backup}
        try:
            _write_continuous_poll_discovery_pause(active=False, restore=False)
        except Exception:
            pass
        try:
            orch_out = _poll_orchestrator.mark_catchup_timed_out_polling(
                CONTINUOUS_POLL_ORCHESTRATOR_FILE,
                reason=reason,
            )
        except Exception:
            try:
                orch_out = _poll_orchestrator.mark_catchup_done_polling(
                    CONTINUOUS_POLL_ORCHESTRATOR_FILE
                )
            except Exception as e:
                orch_out = {"error": str(e)}
                try:
                    orch_out = _poll_orchestrator.mark_polling(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
                except Exception as e2:
                    orch_out = {"error": str(e2)}
        poll_body: dict = {}
        try:
            # Re-check sticky Off — user may have toggled Off while heal ran.
            from jobhunter.poll_pref import read_poll_enabled

            if not read_poll_enabled():
                poll_body = {"ok": True, "skipped_user_off": True}
            else:
                pid = _read_continuous_poll_pid()
                if pid is None or not _pid_is_alive(pid):
                    poll_body, code = _start_continuous_poll_supervised(
                        persist_user_on=False,
                    )
                    poll_body = {**poll_body, "start_code": code}
                else:
                    poll_body = {"ok": True, "already_running": True, "pid": pid}
        except Exception as e:
            poll_body = {"ok": False, "error": str(e)}
        return {
            "ok": bool(heal.get("ok")),
            "reason": reason,
            "merge": merge_result,
            "checkpoint_heal": heal,
            "orchestrator": {
                "state": (orch_out or {}).get("state") if isinstance(orch_out, dict) else None,
                "intent": (orch_out or {}).get("intent") if isinstance(orch_out, dict) else None,
            },
            "poll": poll_body,
        }
    finally:
        _stale_catchup_heal_active = False


def _seed_poll_after_catchup() -> None:
    try:
        import continuous_poll as cp
        cp.seed_poll_freshness_after_catchup()
    except Exception as e:
        print(f"warn: seed poll freshness after catch-up failed: {e}")


def _catchup_gap_history() -> dict:
    """Alternate stamps when orchestrator lacks ``last_poll_stopped_at``.

    Prefer poll tick / discover finished over inventing Discover-max lookback.
    """
    tick_candidates: list[str | None] = []
    try:
        if CONTINUOUS_POLL_STATE_FILE.is_file():
            raw = json.loads(CONTINUOUS_POLL_STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                tick_candidates.append(raw.get("updated_at"))
                sources = raw.get("sources") or {}
                if isinstance(sources, dict):
                    for rec in sources.values():
                        if not isinstance(rec, dict):
                            continue
                        tick_candidates.append(rec.get("last_ok_at"))
                        tick_candidates.append(rec.get("last_checked_at"))
                units = raw.get("units") or {}
                if isinstance(units, dict):
                    for rec in units.values():
                        if not isinstance(rec, dict):
                            continue
                        tick_candidates.append(rec.get("last_ok_at"))
                        tick_candidates.append(rec.get("last_checked_at"))
    except Exception as e:
        print(f"warn: catch-up gap history from poll state failed: {e}")

    discover_candidates: list[str | None] = []
    try:
        ck = _load_discovery_checkpoint()
        if isinstance(ck, dict):
            discover_candidates.extend([
                ck.get("finished_at"),
                ck.get("last_finished_at"),
                ck.get("updated_at"),
            ])
    except Exception:
        pass
    try:
        if DISCOVERY_LAST_RUN_FILE.is_file():
            data = json.loads(DISCOVERY_LAST_RUN_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                discover_candidates.extend([
                    data.get("last_successful_discover_at"),
                    data.get("finished_at"),
                    data.get("last_finished_at"),
                ])
    except Exception as e:
        print(f"warn: catch-up gap history from discovery_last_run failed: {e}")
    try:
        discover_candidates.append(_last_successful_discover_at())
    except Exception:
        pass
    try:
        discover_candidates.extend([
            _discovery_state.get("last_finished_at"),
            _discovery_state.get("finished_at"),
        ])
    except Exception:
        pass

    return {
        "last_poll_tick_at": _poll_orchestrator.latest_iso(*tick_candidates),
        "last_discover_finished_at": _poll_orchestrator.latest_iso(*discover_candidates),
    }


def _start_coverage_with_catchup() -> tuple[dict, int]:
    """CONTINUOUS ON: catch-up for off-duration, then lean poll (merge flag)."""
    global _catchup_lookback_override_days, _catchup_active
    try:
        from jobhunter.poll_pref import write_poll_enabled

        write_poll_enabled(True)
    except Exception as e:
        print(f"warn: poll user pref enable failed: {e}")
    if not _poll_orchestrator.merge_enabled():
        return _start_continuous_poll_supervised()

    orch = _poll_orchestrator.read_orchestrator(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
    incomplete = False
    try:
        ck = _load_discovery_checkpoint()
        incomplete = bool(ck and ck.get("status") in ("incomplete", "completing"))
    except Exception:
        incomplete = False
    history = _catchup_gap_history()
    plan = _poll_orchestrator.plan_start(
        orch,
        incomplete_checkpoint=incomplete,
        history=history,
    )

    if plan.get("action") != "catchup":
        _poll_orchestrator.mark_polling(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
        return _start_continuous_poll_supervised()

    lookback = int(plan["catchup_lookback_days"])
    gap = float(plan["gap_hours"] or 0)
    if _discovery_running_blocks_poll():
        status = continuous_poll_status()
        return {
            "ok": False,
            **status,
            "error": "catch-up already running",
        }, 409

    # Force restore=True so finish starts lean poll even if poll was off.
    _write_continuous_poll_discovery_pause(active=True, restore=True)
    _catchup_lookback_override_days = lookback
    _catchup_active = True
    enabled = enabled_sources_from_settings()
    regions = enabled_discovery_regions()
    if "india" not in regions:
        enabled = {sid for sid in enabled if sid not in INDIA_ONLY_SOURCE_IDS}
    # Scout stays off unless already in enabled settings / poll scout on.
    if not continuous_poll_status().get("running"):
        try:
            import continuous_poll as cp
            if not cp.continuous_poll_scout_enabled():
                enabled = {sid for sid in enabled if sid not in ("indeed", "linkedin")}
        except Exception:
            enabled = {sid for sid in enabled if sid not in ("indeed", "linkedin")}

    if not enabled:
        _catchup_lookback_override_days = None
        _catchup_active = False
        _write_continuous_poll_discovery_pause(active=False, restore=False)
        return {"ok": False, "error": "no catch-up sources enabled"}, 400

    if not _begin_discovery(enabled, fresh=False):
        # If already running, surface status
        _catchup_lookback_override_days = None
        _catchup_active = False
        return {"ok": False, "error": "discovery is already running", **continuous_poll_status()}, 409

    with _discovery_lock:
        _discovery_state["mode"] = "catchup"
        _discovery_state["phase_label"] = (
            f"Catching up ({lookback}d off-window)…"
        )
        run_id = _discovery_state.get("run_id")

    _poll_orchestrator.mark_intent_on_catchup(
        CONTINUOUS_POLL_ORCHESTRATOR_FILE,
        gap_hours=gap,
        lookback_days=lookback,
        run_id=run_id,
    )
    threading.Thread(target=run_scout_scrape_then_dedup, daemon=True).start()
    body = {
        "ok": True,
        "started": True,
        "state": "catchup",
        "gap_hours": gap,
        "catchup_lookback_days": lookback,
        "gap_anchor": plan.get("gap_anchor"),
        **continuous_poll_status(),
    }
    return body, 200


def _start_continuous_poll_supervised(
    *, persist_user_on: bool = True,
) -> tuple[dict, int]:
    # Discover owns the pipeline: refuse start until Discover finishes (API
    # clients cannot race the UI toggle back on mid-run).
    # Catch-up path uses _start_coverage_with_catchup instead.
    # Heal/restore may pass persist_user_on=False so a sticky OmniDex Off is
    # never flipped back on by a background heal race.
    if persist_user_on:
        try:
            from jobhunter.poll_pref import write_poll_enabled

            write_poll_enabled(True)
        except Exception as e:
            print(f"warn: poll user pref enable failed: {e}")
    else:
        try:
            from jobhunter.poll_pref import read_poll_enabled

            if not read_poll_enabled():
                status = continuous_poll_status(schedule_heal=False)
                return {
                    "ok": True,
                    "started": False,
                    "skipped_user_off": True,
                    **status,
                }, 200
        except Exception as e:
            print(f"warn: poll user pref read failed: {e}")
    if _discovery_running_blocks_poll() and not _catchup_active:
        status = continuous_poll_status()
        return {
            "ok": False,
            **status,
            "paused_for_discovery": True,
            "error": "discovery is running — continuous poll stays off until Discover finishes",
        }, 409
    with _continuous_poll_lock:
        if _discovery_running_blocks_poll() and not _catchup_active:
            status = continuous_poll_status(schedule_heal=False)
            return {
                "ok": False,
                **status,
                "paused_for_discovery": True,
                "error": "discovery is running — continuous poll stays off until Discover finishes",
            }, 409

        # Drop dead pid/heartbeat before deciding "already running".
        _cleanup_continuous_poll_stale_files()
        if not _poll_really_alive():
            _clear_stale_poll_runtime_files()

        owner = _external_poll_owner()

        # Idempotent success when a real poll PID / fresh heartbeat is alive.
        # Never 409 "already running" from owner env alone (that was the OmniDex
        # Off→On bug under JOBHUNTER_SUPERVISOR=1).
        if _poll_really_alive():
            _poll_orchestrator.mark_polling(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
            status = continuous_poll_status(schedule_heal=False)
            return {
                "ok": True,
                "already_running": True,
                "started": False,
                "via": owner or "dashboard",
                "state": "polling",
                **status,
            }, 200

        if owner == "supervisor":
            # Sticky pref is ON; supervisor's 1s loop spawns the poll child.
            # Never bash-start — wait briefly for heartbeat/pid.
            deadline = time.monotonic() + 6.0
            while time.monotonic() < deadline:
                if _poll_really_alive():
                    _poll_orchestrator.mark_polling(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
                    status = continuous_poll_status(schedule_heal=False)
                    return {
                        "ok": True,
                        "started": True,
                        "via": "supervisor",
                        "state": "polling",
                        **status,
                    }, 200
                time.sleep(0.2)
            # Pref enabled; supervisor will spawn on next reap even if we timed out.
            _poll_orchestrator.mark_polling(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
            status = continuous_poll_status(schedule_heal=False)
            return {
                "ok": True,
                "started": True,
                "pending_supervisor": True,
                "via": "supervisor",
                "state": "polling",
                **status,
            }, 200

        if owner == "systemd":
            # Unit owns poll — ask systemd to start; never bash-start.
            try:
                subprocess.run(
                    ["systemctl", "start", "jobhunter-poll.service"],
                    timeout=10,
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except (OSError, subprocess.TimeoutExpired) as e:
                status = continuous_poll_status(schedule_heal=False)
                return {
                    "ok": False,
                    "error": f"systemd start failed: {e}",
                    "via": "systemd",
                    **status,
                }, 500
            deadline = time.monotonic() + 6.0
            while time.monotonic() < deadline:
                if _poll_really_alive():
                    _poll_orchestrator.mark_polling(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
                    status = continuous_poll_status(schedule_heal=False)
                    return {
                        "ok": True,
                        "started": True,
                        "via": "systemd",
                        "state": "polling",
                        **status,
                    }, 200
                time.sleep(0.2)
            status = continuous_poll_status(schedule_heal=False)
            return {
                "ok": False,
                "error": "systemd jobhunter-poll did not become active",
                "via": "systemd",
                **status,
            }, 500

        # Dashboard-owned bash supervised helper (non-supervisor hosts).
        if not CONTINUOUS_POLL_SUPERVISED_SH.is_file():
            return {"ok": False, "error": "supervised script missing"}, 500
        CONTINUOUS_POLL_LOG.parent.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env["JOBHUNTER_CONTINUOUS_POLL"] = "1"
        from jobhunter.supervisor import apply_poll_child_env

        apply_poll_child_env(env)
        # Modest ATS drain budget (overridable); keeps --status/unit batches moving.
        env.setdefault("JOBHUNTER_UNITS_PER_TICK", "64")
        log_f = None
        try:
            log_f = open(CONTINUOUS_POLL_LOG, "a", encoding="utf-8")
            subprocess.Popen(
                ["/bin/bash", str(CONTINUOUS_POLL_SUPERVISED_SH)],
                cwd=str(ROOT),
                stdout=log_f,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                env=env,
            )
        except Exception as e:
            return {"ok": False, "error": str(e)}, 500
        finally:
            # The detached child inherits its descriptor; do not leak the
            # dashboard's copy on each fallback start.
            if log_f is not None:
                log_f.close()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            status = continuous_poll_status(schedule_heal=False)
            pid = _read_continuous_poll_pid()
            if pid is not None and _pid_is_alive(pid):
                _poll_orchestrator.mark_polling(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
                return {"ok": True, "state": "polling", **continuous_poll_status(schedule_heal=False)}, 200
            time.sleep(0.1)
        return {
            "ok": False,
            "error": "start timed out (check logs/continuous_poll_supervised.out)",
            **continuous_poll_status(schedule_heal=False),
        }, 500


def _stop_continuous_poll_supervised(
    *, persist_user_off: bool = True,
) -> tuple[dict, int]:
    with _continuous_poll_lock:
        if persist_user_off:
            try:
                from jobhunter.poll_pref import write_poll_enabled

                write_poll_enabled(False)
            except Exception as e:
                print(f"warn: poll user pref disable failed: {e}")
        systemd_pid = _systemd_jobhunter_poll_pid()
        pid = _read_continuous_poll_pid()
        # Supervisor owns poll: optionally persist Off + stop the poll child.
        # Discover pause passes persist_user_off=False so sticky Off is untouched.
        # SIGTERM is OK when persist_user_off — supervisor will not respawn.
        # Discover pause: stop child briefly; supervisor respawns unless user Off.
        if _supervisor_owns_poll():
            term_pid = None
            hb_pid, hb_alive = _supervisor_poll_heartbeat()
            if hb_alive and hb_pid:
                term_pid = hb_pid
            elif pid is not None and _pid_is_alive(pid):
                term_pid = pid
            else:
                term_pid = _find_orphan_continuous_poll_pid()
            if term_pid is not None and persist_user_off:
                from jobhunter.platform.spawn import terminate_pid

                try:
                    terminate_pid(term_pid)
                except Exception as e:
                    print(f"warn: stop supervisor poll child failed: {e}")
            elif term_pid is not None and not persist_user_off:
                # Discover pause: yield via pause file only — do not SIGTERM
                # (supervisor would respawn mid-Discover). Pause file is enough.
                pass
            if persist_user_off:
                _clear_stale_poll_runtime_files()
            status = continuous_poll_status(schedule_heal=False)
            # Explicit Off fields must win over status spread (heal races).
            return {
                **status,
                "ok": True,
                "user_poll_enabled": False if persist_user_off else bool(
                    status.get("user_poll_enabled", True)
                ),
                "running": False if persist_user_off else bool(status.get("running")),
                "yield_only": not persist_user_off,
                "stopped_supervisor_child": bool(persist_user_off and term_pid),
                "pid": None if persist_user_off else term_pid,
            }, 200
        # Never SIGTERM the system unit — Discover pause yields inside the poller.
        if pid is not None and systemd_pid is not None and pid == systemd_pid:
            try:
                CONTINUOUS_POLL_PID_FILE.unlink(missing_ok=True)
            except OSError:
                pass
            status = continuous_poll_status(schedule_heal=False)
            return {
                **status,
                "ok": True,
                "skipped_systemd": True,
                "pid": systemd_pid,
                "user_poll_enabled": False if persist_user_off else bool(
                    status.get("user_poll_enabled", True)
                ),
                "running": False if persist_user_off else bool(status.get("running")),
            }, 200
        if pid is None or not _pid_is_alive(pid):
            _cleanup_continuous_poll_stale_files()
            _clear_stale_poll_runtime_files()
            status = continuous_poll_status(schedule_heal=False)
            return {
                **status,
                "ok": True,
                "user_poll_enabled": False if persist_user_off else bool(
                    status.get("user_poll_enabled", True)
                ),
                "running": False if persist_user_off else bool(status.get("running")),
            }, 200
        from jobhunter.platform.spawn import terminate_process_group

        try:
            terminate_process_group(pid, force=False)
        except ProcessLookupError:
            _cleanup_continuous_poll_stale_files()
            status = continuous_poll_status(schedule_heal=False)
            return {
                **status,
                "ok": True,
                "user_poll_enabled": False if persist_user_off else bool(
                    status.get("user_poll_enabled", True)
                ),
                "running": False if persist_user_off else bool(status.get("running")),
            }, 200
        except OSError:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                _cleanup_continuous_poll_stale_files()
                status = continuous_poll_status(schedule_heal=False)
                return {
                    **status,
                    "ok": True,
                    "user_poll_enabled": False if persist_user_off else bool(
                        status.get("user_poll_enabled", True)
                    ),
                    "running": False if persist_user_off else bool(status.get("running")),
                }, 200
            except (OSError, AttributeError):
                pass
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            if not _pid_is_alive(pid):
                try:
                    os.waitpid(pid, os.WNOHANG)
                except (ChildProcessError, OSError, AttributeError):
                    pass
                _cleanup_continuous_poll_stale_files()
                status = continuous_poll_status(schedule_heal=False)
                return {
                    **status,
                    "ok": True,
                    "user_poll_enabled": False if persist_user_off else bool(
                        status.get("user_poll_enabled", True)
                    ),
                    "running": False if persist_user_off else bool(status.get("running")),
                }, 200
            time.sleep(0.1)
        try:
            terminate_process_group(pid, force=True)
        except (ProcessLookupError, OSError, AttributeError):
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, OSError, AttributeError):
                pass
        try:
            os.waitpid(pid, os.WNOHANG)
        except (ChildProcessError, OSError, AttributeError):
            pass
        _cleanup_continuous_poll_stale_files()
        status = continuous_poll_status(schedule_heal=False)
        return {
            **status,
            "ok": True,
            "forced": True,
            "user_poll_enabled": False if persist_user_off else bool(
                status.get("user_poll_enabled", True)
            ),
            "running": False if persist_user_off else bool(status.get("running")),
        }, 200

