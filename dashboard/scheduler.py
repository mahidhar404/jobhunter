#!/usr/bin/env python3
"""OpenClaw-free daily coverage scheduler.

Replaces the ``openclaw cron`` registration whose only job was, verbatim:

    sh -lc "curl -s -X POST http://127.0.0.1:8787/api/discover"

fired on a daily cron expr (``0 9 * * *`` by default). OpenClaw added nothing
here beyond being a cron daemon. This module is a tiny in-process scheduler
that fires at the configured wall-clock time while the dashboard is running.

When ``JOBHUNTER_POLL_DISCOVER_MERGE`` is on (default), the scheduled tick
must **not** start an independent Discover scrape. It POSTs
``/api/continuous-poll/start`` instead — the same coverage orchestrator as
CONTINUOUS ON (catch-up for off-duration, then lean poll). If coverage/poll
is already running, that endpoint returns 409 and we log a skip.

When the merge flag is off, behavior matches the legacy Discover cron
(``POST /api/discover``).

Settings persist in ``logs/cron_settings.json`` instead of the OpenClaw cron
store. ``settings_to_job_dict`` returns a job-shaped dict compatible with the
existing dashboard ``/api/cron`` UI (``id``/``name``/``enabled``/``schedule``),
so the frontend and ``_cron_job_public`` keep working unchanged.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CRON_SETTINGS_FILE = ROOT / "logs" / "cron_settings.json"
CRON_JOB_NAME = "job-hunter-daily"
CRON_JOB_ID = "job-hunter-daily-local"

DEFAULT_HOUR = 9
DEFAULT_MINUTE = 0


def merge_mode_active() -> bool:
    """True when Discover↔poll merge is on (default ON)."""
    try:
        from poll_orchestrator import merge_enabled

        return bool(merge_enabled())
    except Exception:
        raw = (os.environ.get("JOBHUNTER_POLL_DISCOVER_MERGE") or "1").strip().lower()
        return raw not in ("0", "false", "no", "off")


def scheduled_post_path() -> str:
    """HTTP path the daily cron should POST.

    Merge on → coverage orchestrator start (never raw Discover).
    Merge off → legacy independent Discover.
    """
    if merge_mode_active():
        return "/api/continuous-poll/start"
    return "/api/discover"


def read_settings() -> dict:
    """Load persisted schedule settings, filling defaults."""
    hour, minute, enabled = DEFAULT_HOUR, DEFAULT_MINUTE, False
    try:
        data = json.loads(CRON_SETTINGS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            enabled = bool(data.get("enabled", False))
            h = data.get("hour")
            m = data.get("minute")
            if isinstance(h, int) and 0 <= h <= 23:
                hour = h
            if isinstance(m, int) and 0 <= m <= 59:
                minute = m
    except (OSError, ValueError):
        pass
    return {"enabled": enabled, "hour": hour, "minute": minute}


def write_settings(*, enabled: bool | None = None, hour: int | None = None,
                   minute: int | None = None) -> dict:
    """Merge-update and persist schedule settings; returns the new settings."""
    cur = read_settings()
    if enabled is not None:
        cur["enabled"] = bool(enabled)
    if hour is not None:
        cur["hour"] = int(hour)
    if minute is not None:
        cur["minute"] = int(minute)
    CRON_SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    CRON_SETTINGS_FILE.write_text(json.dumps(cur, indent=2) + "\n", encoding="utf-8")
    return cur


def settings_to_job_dict(settings: dict | None = None) -> dict:
    """Shape settings like the OpenClaw cron job the dashboard UI expects."""
    s = settings or read_settings()
    hour = int(s.get("hour", DEFAULT_HOUR))
    minute = int(s.get("minute", DEFAULT_MINUTE))
    path = scheduled_post_path()
    return {
        "id": CRON_JOB_ID,
        "name": CRON_JOB_NAME,
        "enabled": bool(s.get("enabled", False)),
        "schedule": {"kind": "cron", "expr": f"{minute} {hour} * * *"},
        "payload": {
            "kind": "command",
            "argv": [
                "sh",
                "-lc",
                f"curl -s -X POST http://127.0.0.1:8787{path}",
            ],
        },
    }


class DiscoveryScheduler:
    """Background thread that fires the daily coverage (or legacy Discover) POST.

    Fires when ``enabled`` and the current local time matches HH:MM, at most
    once per calendar day. Re-reads settings each tick so toggles/reschedules
    from the dashboard take effect without a restart.
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 8787,
                 poll_interval_s: float = 20.0):
        self.host = host
        self.port = port
        self.poll_interval_s = poll_interval_s
        self._stop = threading.Event()
        self._last_fired_date: str | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="discovery-scheduler"
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _auth_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        # Mirror dashboard password auth for machine clients (Bearer).
        pw = (os.environ.get("JOBHUNTER_DASHBOARD_PASSWORD") or "").strip()
        if not pw:
            pw_file = (os.environ.get("JOBHUNTER_DASHBOARD_PASSWORD_FILE") or "").strip()
            path = Path(pw_file) if pw_file else ROOT / "logs" / "dashboard_password"
            try:
                if path.is_file():
                    pw = path.read_text(encoding="utf-8").strip()
            except OSError:
                pw = ""
        if pw:
            headers["Authorization"] = f"Bearer {pw}"
        return headers

    def _fire_scheduled(self) -> None:
        """POST coverage start (merge on) or Discover (merge off)."""
        path = scheduled_post_path()
        url = f"http://{self.host}:{self.port}{path}"
        merge_on = path.endswith("/continuous-poll/start")
        try:
            req = urllib.request.Request(
                url, data=b"{}", method="POST", headers=self._auth_headers()
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                code = getattr(resp, "status", None) or resp.getcode()
            if merge_on:
                print(
                    f"scheduler: fired coverage start POST {url} "
                    f"(status={code}; catch-up+poll orchestrator)"
                )
            else:
                print(f"scheduler: fired daily discovery POST {url} (status={code})")
            if body and len(body) < 500:
                print(f"scheduler: response {body}")
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                err_body = ""
            # Coverage already on / catch-up running → skip, do not fall back to Discover.
            if merge_on and e.code == 409:
                print(
                    f"scheduler: coverage/poll already running — skip cron "
                    f"({url}; {err_body[:200] or e})"
                )
                return
            print(f"warn: scheduler POST failed: {e} {err_body[:200]}")
        except Exception as e:
            print(f"warn: scheduler POST failed: {e}")

    # Back-compat alias used by older tests / call sites.
    def _post_discover(self) -> None:
        self._fire_scheduled()

    def _run(self) -> None:
        while not self._stop.wait(self.poll_interval_s):
            try:
                s = read_settings()
                if not s.get("enabled"):
                    continue
                now = datetime.now()
                today = now.strftime("%Y-%m-%d")
                if self._last_fired_date == today:
                    continue
                if now.hour == int(s["hour"]) and now.minute == int(s["minute"]):
                    self._last_fired_date = today
                    self._fire_scheduled()
            except Exception as e:
                print(f"warn: scheduler loop error: {e}")
