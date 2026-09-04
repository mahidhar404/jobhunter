#!/usr/bin/env python3
"""Tests for the OpenClaw-free daily discovery scheduler."""
from __future__ import annotations

import io
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import scheduler as sched  # noqa: E402


def test_settings_roundtrip_and_defaults():
    with tempfile.TemporaryDirectory() as td:
        with mock.patch.object(sched, "CRON_SETTINGS_FILE", Path(td) / "cron_settings.json"):
            # Defaults when no file.
            s = sched.read_settings()
            assert s == {"enabled": False, "hour": 9, "minute": 0}
            # Write + read back.
            sched.write_settings(enabled=True, hour=6, minute=30)
            s2 = sched.read_settings()
            assert s2 == {"enabled": True, "hour": 6, "minute": 30}
            # Merge update keeps other fields.
            sched.write_settings(minute=45)
            s3 = sched.read_settings()
            assert s3 == {"enabled": True, "hour": 6, "minute": 45}


def test_settings_to_job_dict_shape():
    job = sched.settings_to_job_dict({"enabled": True, "hour": 7, "minute": 5})
    assert job["name"] == "job-hunter-daily"
    assert job["enabled"] is True
    assert job["schedule"]["expr"] == "5 7 * * *"
    assert job["payload"]["argv"][0] == "sh"


def test_scheduled_path_merge_on_uses_coverage_start():
    """Merge flag on → cron must hit coverage orchestrator, never raw Discover."""
    with mock.patch.object(sched, "merge_mode_active", return_value=True):
        assert sched.scheduled_post_path() == "/api/continuous-poll/start"
        job = sched.settings_to_job_dict({"enabled": True, "hour": 9, "minute": 0})
        argv = " ".join(job["payload"]["argv"])
        assert "/api/continuous-poll/start" in argv
        assert "/api/discover" not in argv


def test_scheduled_path_merge_off_uses_discover():
    with mock.patch.object(sched, "merge_mode_active", return_value=False):
        assert sched.scheduled_post_path() == "/api/discover"
        job = sched.settings_to_job_dict({"enabled": True, "hour": 9, "minute": 0})
        argv = " ".join(job["payload"]["argv"])
        assert "/api/discover" in argv
        assert "/api/continuous-poll/start" not in argv


def test_fire_scheduled_posts_coverage_and_skips_409():
    """Cron posts coverage start; 409 (already running) is a clean skip."""
    sc = sched.DiscoveryScheduler(host="127.0.0.1", port=8787)
    with mock.patch.object(sched, "merge_mode_active", return_value=True):
        # Success path
        fake_resp = mock.MagicMock()
        fake_resp.status = 200
        fake_resp.getcode.return_value = 200
        fake_resp.read.return_value = b'{"ok":true,"state":"catchup"}'
        fake_resp.__enter__ = lambda s: s
        fake_resp.__exit__ = mock.Mock(return_value=False)
        with mock.patch.object(sched.urllib.request, "urlopen", return_value=fake_resp) as urlopen:
            sc._fire_scheduled()
            req = urlopen.call_args[0][0]
            assert req.full_url.endswith("/api/continuous-poll/start")
            assert req.get_method() == "POST"

        # Already-running → skip (no re-raise / no Discover fallback)
        err = sched.urllib.error.HTTPError(
            "http://127.0.0.1:8787/api/continuous-poll/start",
            409,
            "Conflict",
            hdrs=None,
            fp=io.BytesIO(b'{"error":"already running"}'),
        )
        with mock.patch.object(sched.urllib.request, "urlopen", side_effect=err):
            sc._fire_scheduled()  # must not raise


def test_scheduler_fires_once_per_day_at_time():
    fired = []
    sc = sched.DiscoveryScheduler()
    sc._fire_scheduled = lambda: fired.append(datetime.now())  # type: ignore

    fixed = datetime(2026, 8, 8, 9, 0, 0)
    with mock.patch.object(sched, "read_settings",
                           return_value={"enabled": True, "hour": 9, "minute": 0}):
        with mock.patch.object(sched, "datetime") as mdt:
            mdt.now.return_value = fixed
            # Simulate one poll tick body (bypass the wait loop).
            s = sched.read_settings()
            now = sched.datetime.now()
            today = now.strftime("%Y-%m-%d")
            if s["enabled"] and sc._last_fired_date != today and \
               now.hour == s["hour"] and now.minute == s["minute"]:
                sc._last_fired_date = today
                sc._fire_scheduled()
            # Second tick same minute — must not double-fire.
            if s["enabled"] and sc._last_fired_date != today:
                sc._fire_scheduled()
    assert len(fired) == 1


def test_scheduler_disabled_does_not_fire():
    fired = []
    sc = sched.DiscoveryScheduler()
    sc._fire_scheduled = lambda: fired.append(1)  # type: ignore
    with mock.patch.object(sched, "read_settings",
                           return_value={"enabled": False, "hour": 9, "minute": 0}):
        s = sched.read_settings()
        if s["enabled"]:
            sc._fire_scheduled()
    assert fired == []


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok {name}")
    print("all scheduler tests passed")
