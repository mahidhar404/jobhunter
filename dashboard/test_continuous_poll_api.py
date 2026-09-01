#!/usr/bin/env python3
"""Tests: dashboard continuous poll supervised start/stop/status API."""
from __future__ import annotations

import json
import os
import signal
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "scripts"))

import server as srv  # noqa: E402


def _isolated_poll_paths():
    td = tempfile.TemporaryDirectory()
    base = Path(td.name)
    pid_file = base / "continuous_poll_supervised.pid"
    lock_file = base / "continuous_poll_supervised.lock"
    log_file = base / "continuous_poll_supervised.out"
    script = base / "run_continuous_poll_supervised.sh"
    script.write_text(
        f"#!/bin/bash\necho $$ > \"{pid_file}\"\nsleep 60\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    patches = [
        mock.patch.object(srv, "CONTINUOUS_POLL_PID_FILE", pid_file),
        mock.patch.object(srv, "CONTINUOUS_POLL_LOCK_FILE", lock_file),
        mock.patch.object(srv, "CONTINUOUS_POLL_LOG", log_file),
        mock.patch.object(srv, "CONTINUOUS_POLL_SUPERVISED_SH", script),
        mock.patch.object(srv, "_find_orphan_continuous_poll_pid", return_value=None),
    ]
    return td, pid_file, script, patches


def test_continuous_poll_status_stopped_when_no_pid() -> None:
    td, _pid, _script, patches = _isolated_poll_paths()
    with td, patches[0], patches[1], patches[2], patches[3], patches[4]:
        assert srv.continuous_poll_status() == {"running": False, "pid": None}


def test_continuous_poll_status_running_when_pid_alive() -> None:
    td, pid_file, _script, patches = _isolated_poll_paths()
    with td, patches[0], patches[1], patches[2], patches[3], patches[4]:
        pid_file.write_text(str(os.getpid()), encoding="utf-8")
        status = srv.continuous_poll_status()
        assert status["running"] is True
        assert status["pid"] == os.getpid()


def test_continuous_poll_status_cleans_stale_pid() -> None:
    td, pid_file, _script, patches = _isolated_poll_paths()
    with td, patches[0], patches[1], patches[2], patches[3], patches[4]:
        pid_file.write_text("999999999", encoding="utf-8")
        status = srv.continuous_poll_status()
        assert status == {"running": False, "pid": None}
        assert not pid_file.exists()


def test_start_spawns_supervised_script() -> None:
    td, pid_file, _script, patches = _isolated_poll_paths()
    with td, patches[0], patches[1], patches[2], patches[3], patches[4]:
        body, code = srv._start_continuous_poll_supervised()
        assert code == 200, body
        assert body["running"] is True
        pid = body["pid"]
        assert pid is not None
        assert pid_file.read_text().strip() == str(pid)
        srv._stop_continuous_poll_supervised()


def test_start_already_running_returns_409() -> None:
    td, pid_file, _script, patches = _isolated_poll_paths()
    with td, patches[0], patches[1], patches[2], patches[3], patches[4]:
        pid_file.write_text(str(os.getpid()), encoding="utf-8")
        body, code = srv._start_continuous_poll_supervised()
        assert code == 409
        assert body["error"] == "already running"


def test_start_and_stop_supervised_loop() -> None:
    td, pid_file, _script, patches = _isolated_poll_paths()
    alive = {"v": True}

    def fake_is_alive(pid: int) -> bool:
        if not alive["v"]:
            return False
        try:
            raw = pid_file.read_text(encoding="utf-8").strip()
            return raw == str(pid)
        except OSError:
            return False

    def fake_killpg(pgid: int, sig: int) -> None:
        if sig in (signal.SIGTERM, signal.SIGKILL):
            alive["v"] = False
            pid_file.unlink(missing_ok=True)

    with td, patches[0], patches[1], patches[2], patches[3], patches[4], \
            mock.patch.object(srv, "_pid_is_alive", side_effect=fake_is_alive), \
            mock.patch.object(srv.os, "getpgid", return_value=424242), \
            mock.patch.object(srv.os, "killpg", side_effect=fake_killpg):
        pid_file.write_text("424242", encoding="utf-8")
        body, code = srv._start_continuous_poll_supervised()
        assert code == 409
        assert body["error"] == "already running"
        pid_file.write_text("424242", encoding="utf-8")
        alive["v"] = True
        stop_body, stop_code = srv._stop_continuous_poll_supervised()
        assert stop_code == 200
        assert stop_body["running"] is False
        assert not pid_file.exists()


def test_stop_when_not_running_is_ok() -> None:
    td, _pid, _script, patches = _isolated_poll_paths()
    with td, patches[0], patches[1], patches[2], patches[3], patches[4]:
        body, code = srv._stop_continuous_poll_supervised()
        assert code == 200
        assert body["running"] is False


def test_continuous_poll_status_recovers_orphan_pid() -> None:
    td = tempfile.TemporaryDirectory()
    base = Path(td.name)
    pid_file = base / "continuous_poll_supervised.pid"
    with td, \
            mock.patch.object(srv, "CONTINUOUS_POLL_PID_FILE", pid_file), \
            mock.patch.object(srv, "_find_orphan_continuous_poll_pid", return_value=os.getpid()), \
            mock.patch.object(srv, "_pid_is_alive", return_value=True):
        status = srv.continuous_poll_status()
        assert status == {"running": True, "pid": os.getpid()}
        assert pid_file.read_text(encoding="utf-8").strip() == str(os.getpid())


def test_continuous_poll_activity_from_metrics_and_state() -> None:
    td = tempfile.TemporaryDirectory()
    base = Path(td.name)
    metrics = base / "poll_metrics.jsonl"
    state = base / "continuous_poll_state.json"
    pid_file = base / "continuous_poll_supervised.pid"
    lines = [
        {
            "type": "tick",
            "tick_ms": 1200,
            "units_scheduled": 3,
            "units_completed": 3,
            "discover_yielded": False,
            "ts": "2026-09-01T10:00:00+00:00",
        },
        {
            "type": "board",
            "platform": "greenhouse",
            "unit_id": "greenhouse:okta",
            "outcome": "changed",
            "relevant_new": 2,
            "new_urls": 5,
            "ts": "2026-09-01T10:00:01+00:00",
        },
        {
            "type": "request",
            "host": "boards.greenhouse.io",
            "status": 200,
            "source_id": "greenhouse",
            "was_304": False,
            "error_type": None,
            "ts": "2026-09-01T10:00:02+00:00",
        },
        {
            "type": "yield",
            "discover_status": "scraping",
            "ts": "2026-09-01T10:00:03+00:00",
        },
    ]
    metrics.write_text(
        "".join(json.dumps(r) + "\n" for r in lines),
        encoding="utf-8",
    )
    state.write_text(
        json.dumps({
            "updated_at": "2026-09-01T10:00:05+00:00",
            "units": {
                "lever:acme": {
                    "last_checked_at": "2026-09-01T10:00:04+00:00",
                    "outcome": "unchanged",
                    "tier": "HOT",
                    "runs": 2,
                }
            },
            "sources": {
                "adzuna_us": {
                    "last_checked_at": "2026-09-01T09:59:00+00:00",
                    "outcome": "changed",
                    "last_exit_code": 0,
                    "runs": 1,
                }
            },
        }),
        encoding="utf-8",
    )
    pid_file.write_text(str(os.getpid()), encoding="utf-8")
    with td, \
            mock.patch.object(srv, "POLL_METRICS_FILE", metrics), \
            mock.patch.object(srv, "CONTINUOUS_POLL_STATE_FILE", state), \
            mock.patch.object(srv, "CONTINUOUS_POLL_PID_FILE", pid_file), \
            mock.patch.object(srv, "_find_orphan_continuous_poll_pid", return_value=None):
        act = srv.continuous_poll_activity(limit=50)
        assert act["running"] is True
        assert act["pid"] == os.getpid()
        assert act["last_unit"] == "greenhouse:okta"
        assert act["last_outcome"] == "changed"
        assert act["relevant_new"] == 2
        assert act["new_urls"] == 5
        assert "greenhouse" in act["active_sources"]
        texts = [ln["text"] for ln in act["lines"]]
        assert any("tick" in t for t in texts)
        assert any("greenhouse/okta" in t and "changed" in t for t in texts)
        assert any("yield" in t.lower() for t in texts)
        assert any(u["unit_id"] == "lever:acme" for u in act["recent_units"])
        assert act["request_count_total"] >= 1
        assert "request_count_10m" in act
        assert isinstance(act["request_count_by_source"], dict)


def test_continuous_poll_activity_empty_files() -> None:
    td = tempfile.TemporaryDirectory()
    base = Path(td.name)
    with td, \
            mock.patch.object(srv, "POLL_METRICS_FILE", base / "missing.jsonl"), \
            mock.patch.object(srv, "CONTINUOUS_POLL_STATE_FILE", base / "missing_state.json"), \
            mock.patch.object(srv, "CONTINUOUS_POLL_PID_FILE", base / "missing.pid"), \
            mock.patch.object(srv, "_find_orphan_continuous_poll_pid", return_value=None):
        act = srv.continuous_poll_activity(limit=20)
        assert act["running"] is False
        assert act["pid"] is None
        assert act["lines"] == []
        assert act["events"] == []
        assert act["request_count_total"] == 0
        assert act["request_count_10m"] == 0
        assert act["request_count_by_source"] == {}
        assert act["request_count_by_source_10m"] == {}


def test_continuous_poll_activity_request_counts() -> None:
    """Activity API exposes total + 10m request counters from type=request lines."""
    td = tempfile.TemporaryDirectory()
    base = Path(td.name)
    metrics = base / "poll_metrics.jsonl"
    now = datetime.now(timezone.utc)
    old = (now - timedelta(minutes=30)).isoformat()
    recent = (now - timedelta(minutes=2)).isoformat()
    lines = [
        {
            "type": "request",
            "host": "boards.greenhouse.io",
            "status": 200,
            "source_id": "greenhouse",
            "ts": old,
        },
        {
            "type": "request",
            "host": "api.lever.co",
            "status": 200,
            "source_id": "lever",
            "ts": recent,
        },
        {
            "type": "request",
            "host": "api.lever.co",
            "status": 304,
            "source_id": "lever",
            "was_304": True,
            "ts": recent,
        },
        {
            "type": "tick",
            "units_scheduled": 1,
            "units_completed": 1,
            "ts": recent,
        },
    ]
    metrics.write_text(
        "".join(json.dumps(r) + "\n" for r in lines),
        encoding="utf-8",
    )
    with td, \
            mock.patch.object(srv, "POLL_METRICS_FILE", metrics), \
            mock.patch.object(srv, "CONTINUOUS_POLL_STATE_FILE", base / "missing_state.json"), \
            mock.patch.object(srv, "CONTINUOUS_POLL_PID_FILE", base / "missing.pid"), \
            mock.patch.object(srv, "_find_orphan_continuous_poll_pid", return_value=None):
        act = srv.continuous_poll_activity(limit=20)
        assert act["request_count_total"] == 3
        assert act["request_count_10m"] == 2
        assert act["request_count_by_source"]["greenhouse"] == 1
        assert act["request_count_by_source"]["lever"] == 2
        assert act["request_count_by_source_10m"]["lever"] == 2
        assert "greenhouse" not in act["request_count_by_source_10m"]


def test_ui_wires_continuous_poll_toggle() -> None:
    js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "dashboard" / "static" / "index.html").read_text(encoding="utf-8")
    pipeline = (ROOT / "dashboard" / "static" / "discovery-pipeline.js").read_text(
        encoding="utf-8"
    )
    assert "/api/continuous-poll" in js
    assert "/api/continuous-poll/activity" in js
    assert "/api/continuous-poll/sources" in js
    assert "toggleContinuousPoll" in js
    assert "togglePollSource" in js
    assert "loadContinuousPollActivity" in js
    assert "loadContinuousPollSources" in js
    assert "continuous-poll-live-strip" in js
    assert "continuous-poll-req-counts" in js
    assert "request_count_total" in js
    assert "request_count_10m" in js
    assert "req " in js and "/10m" in js
    assert "ios-switch" in html
    assert "continuous-poll-toggle" in js
    assert "dp-continuous-switch" in js
    assert "poll-src-switch" in js
    assert "Continuous poll sources" in js
    assert "positionDiscoveryFlyout" in js
    assert "toggleDiscoverySettings" in js
    assert "position: fixed" in html
    assert "overflow-x:auto" in html
    assert "ingestContinuousPoll" in pipeline
    assert "CONTINUOUS" in js
    assert "poll-log-host" in pipeline
    assert "dp-src-polling" in pipeline
    assert "continuous-poll-live-strip" in html
    assert "dp-poll-req-counts" in html
    server_src = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
    assert '["api", "continuous-poll", "sources"]' in server_src
    assert "def do_PATCH" in server_src


def test_poll_sources_api_roundtrip() -> None:
    td = tempfile.TemporaryDirectory()
    path = Path(td.name) / "continuous_poll_sources.json"
    import continuous_poll as cp
    with td, mock.patch.object(cp, "POLL_SOURCES_FILE", path):
        got = srv.continuous_poll_sources_payload()
        assert got["ok"] is True
        assert got["enabled"]["greenhouse"] is True
        assert got["enabled"]["indeed"] is False
        assert any(r["id"] == "greenhouse" for r in got["sources"])
        saved = srv.save_continuous_poll_sources({"id": "greenhouse", "enabled": False})
        assert saved["ok"] is True
        assert saved["enabled"]["greenhouse"] is False
        assert saved["enabled"]["lever"] is True
        reloaded = srv.continuous_poll_sources_payload()
        assert reloaded["enabled"]["greenhouse"] is False
        bulk = srv.save_continuous_poll_sources({
            "enabled": {"lever": False, "ashby": True},
        })
        assert bulk["enabled"]["lever"] is False
        assert bulk["enabled"]["ashby"] is True
        assert bulk["enabled"]["greenhouse"] is False


def test_poll_sources_api_rejects_unknown() -> None:
    td = tempfile.TemporaryDirectory()
    path = Path(td.name) / "continuous_poll_sources.json"
    import continuous_poll as cp
    with td, mock.patch.object(cp, "POLL_SOURCES_FILE", path):
        try:
            srv.save_continuous_poll_sources({"id": "not-a-source", "enabled": False})
        except ValueError as e:
            assert "unknown" in str(e).lower()
        else:
            raise AssertionError("unknown source should be rejected")


if __name__ == "__main__":
    test_continuous_poll_status_stopped_when_no_pid()
    test_continuous_poll_status_running_when_pid_alive()
    test_continuous_poll_status_cleans_stale_pid()
    test_continuous_poll_status_recovers_orphan_pid()
    test_start_spawns_supervised_script()
    test_start_already_running_returns_409()
    test_start_and_stop_supervised_loop()
    test_stop_when_not_running_is_ok()
    test_continuous_poll_activity_from_metrics_and_state()
    test_continuous_poll_activity_empty_files()
    test_continuous_poll_activity_request_counts()
    test_ui_wires_continuous_poll_toggle()
    test_poll_sources_api_roundtrip()
    test_poll_sources_api_rejects_unknown()
    print("ok")
