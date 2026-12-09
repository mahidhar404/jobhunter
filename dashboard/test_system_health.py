#!/usr/bin/env python3
"""Unit tests for GET /api/system-health collector (no PII, no full hydrate)."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import http_system_health  # noqa: E402
import system_health  # noqa: E402

system_health._INTEGRITY_BG_ENABLED = False
system_health._INTEGRITY_DISK_PATH = Path(tempfile.mkdtemp(prefix="jh-integrity-")) / "cache.json"


class _H:
    def __init__(self):
        self.sent: list[tuple] = []
        self._guest = False
        self._auth = False

    def _reject_if_unauthenticated(self):
        return not self._auth

    def _reject_if_guest(self):
        return self._guest

    def _send_json(self, body, code=200):
        self.sent.append((code, body))


def test_system_health_route_auth():
    h = _H()
    h._auth = False
    assert http_system_health.try_handle_get(h, ["api", "system-health"]) is True
    assert not h.sent

    h = _H()
    h._auth = True
    h._guest = True
    fake = {"ok": True, "status": "green", "sections": {}}
    with mock.patch("system_health.collect_system_health", return_value=fake):
        assert http_system_health.try_handle_get(h, ["api", "system-health"]) is True
    assert not h.sent


def test_system_health_route_returns_payload():
    h = _H()
    h._auth = True
    fake = {
        "ok": True,
        "status": "green",
        "collect_ms": 12.3,
        "sections": {
            "service": {},
            "database": {"total_rows": 1},
            "polling": {"sources": []},
            "ingest": {},
            "dedup": {},
            "resolve": {},
            "web": {},
        },
    }
    with mock.patch("system_health.collect_system_health", return_value=fake):
        assert http_system_health.try_handle_get(h, ["api", "system-health"]) is True
    assert h.sent[0][0] == 200
    assert h.sent[0][1]["status"] == "green"


def test_poll_supervisor_defines_continuous_poll_state_path():
    import poll_supervisor as ps

    path = ps.CONTINUOUS_POLL_STATE_FILE
    assert path is not None
    assert path.name == "continuous_poll_state.json"
    assert str(path).endswith("logs/continuous_poll_state.json")


def test_continuous_poll_health_snapshot_without_server_adoption():
    """system_health imports poll_supervisor directly — no server globals."""
    import json
    import subprocess

    code = """
import json
import sys
import tempfile
from pathlib import Path

import poll_supervisor as ps

assert getattr(ps, "CONTINUOUS_POLL_STATE_FILE", None) is not None

with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as fh:
    json.dump(
        {
            "started_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-01T01:00:00+00:00",
            "units": {},
            "sources": {},
        },
        fh,
    )
    state_path = Path(fh.name)

old = ps.CONTINUOUS_POLL_STATE_FILE
try:
    ps.CONTINUOUS_POLL_STATE_FILE = state_path
    snap = ps._continuous_poll_health_snapshot()
except Exception as exc:
    print(f"FAIL {exc}", file=sys.stderr)
    sys.exit(1)
finally:
    ps.CONTINUOUS_POLL_STATE_FILE = old
    state_path.unlink(missing_ok=True)

if snap.get("poll_started_at") != "2026-01-01T00:00:00+00:00":
    print(f"FAIL bad snap {snap!r}", file=sys.stderr)
    sys.exit(1)
print("ok")
"""
    import os

    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(HERE), str(ROOT), str(SCRIPTS)])
    r = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
    )
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "ok" in r.stdout


def test_discovery_settings_health_reads_flags(tmp_path, monkeypatch):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "discovery_settings.json").write_text(
        json.dumps({"discover_us": True, "discover_india": True}),
        encoding="utf-8",
    )
    (logs / "continuous_poll_sources.json").write_text(
        json.dumps(
            {
                "internshala": True,
                "expresskaam_in": True,
                "adzuna": True,
                "indeed": True,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(system_health, "ROOT", tmp_path)
    out = system_health._discovery_settings_health()
    assert out["discover_india"] is True
    assert "internshala" in out["india_poll_sources_enabled"]
    assert out["poll_sources_enabled"] == 4


def test_user_systemd_unit_marks_optional(monkeypatch):
    def _fake_run(cmd, **kwargs):
        class _P:
            returncode = 3
            stdout = "inactive\n"

        return _P()

    monkeypatch.setattr(system_health.subprocess, "run", _fake_run)
    u = system_health._user_systemd_unit("jobhunter-xvfb99.service")
    assert u["optional"] is True
    assert u["active"] == "inactive"


def test_resolve_pipelines_shape(monkeypatch):
    monkeypatch.setattr(
        system_health,
        "_socket_reachable",
        lambda *a, **k: False,
    )

    class _Drain:
        @staticmethod
        def drain_status_for_api():
            return {"enabled": True, "pending_estimate": 0, "session_ready": False}

    class _Desk:
        @staticmethod
        def desktop_chrome_enabled():
            return False

    import sys

    fake_li = type(sys)("jobhunter.linkedin_resolve_drain")
    fake_li.drain_status_for_api = _Drain.drain_status_for_api
    fake_dc = type(sys)("jobhunter.desktop_chrome")
    fake_dc.desktop_chrome_enabled = _Desk.desktop_chrome_enabled
    monkeypatch.setitem(sys.modules, "jobhunter.linkedin_resolve_drain", fake_li)
    monkeypatch.setitem(sys.modules, "jobhunter.desktop_chrome", fake_dc)
    out = system_health._resolve_pipelines_summary()
    assert out["linkedin_resolve_drain"]["enabled"] is True
    assert out["desktop_chrome"]["enabled"] is False


def test_http_cache_stats_counts_rows_without_row_factory(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    conn = sqlite3.connect(data / "http_cache.db")
    conn.execute(
        "CREATE TABLE http_cache (url TEXT PRIMARY KEY, pending_fingerprint TEXT)"
    )
    conn.executemany(
        "INSERT INTO http_cache VALUES (?, ?)",
        [("https://example.test/a", "fp"), ("https://example.test/b", None)],
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(system_health, "ROOT", tmp_path)
    out = system_health._http_cache_stats()
    assert out["rows"] == 2
    assert out["pending_fingerprint"] == 1
    assert "error" not in out


def test_http_cache_stats_missing_file():
    out = system_health._http_cache_stats()
    assert "path" in out
    assert out.get("rows") is None or isinstance(out.get("rows"), int)


def test_adzuna_us_alias_unchanged():
    assert system_health._POLL_ID_DB_SOURCE_ALIASES.get("adzuna_us") == "adzuna"


def test_continuous_poll_status_without_server_adoption():
    """system_health imports poll_supervisor.continuous_poll_status — no server globals."""
    import os
    import subprocess

    code = """
import sys

import poll_supervisor as ps

assert "server" not in sys.modules
out = ps.continuous_poll_status(schedule_heal=False)
blob = str(out)
if "_pid_is_alive" in blob:
    print(f"FAIL response mentions _pid_is_alive: {out!r}", file=sys.stderr)
    sys.exit(1)
if isinstance(out.get("error"), str) and out["error"].strip():
    print(f"FAIL error field: {out['error']!r}", file=sys.stderr)
    sys.exit(1)
if "running" not in out:
    print(f"FAIL missing running: {out!r}", file=sys.stderr)
    sys.exit(1)
print("ok")
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(HERE), str(ROOT), str(SCRIPTS)])
    r = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
    )
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "ok" in r.stdout


def test_collect_never_load_all_as_dict():
    with mock.patch("jobhunter.health.health_payload", return_value={"ok": True, "degraded_reasons": []}), mock.patch(
        "poll_supervisor.continuous_poll_status",
        return_value={"running": False},
    ), mock.patch("jobs_db.db_file_exists", return_value=False), mock.patch(
        "jobs_db.count_jobs_by_queue", return_value={}
    ), mock.patch(
        "continuous_poll.poll_sources_api_get",
        return_value={"enabled": {}, "sources": []},
    ), mock.patch(
        "poll_supervisor._continuous_poll_health_snapshot", return_value={}
    ), mock.patch(
        "system_health._poll_state_sources", return_value=({}, None)
    ), mock.patch(
        "jobs_list.jobs_list_cache_snapshot", return_value={}
    ), mock.patch(
        "poll_log.et_calendar_day", return_value="2099-01-01"
    ), mock.patch(
        "poll_log.daily_rollup_path", return_value=Path("/nonexistent/rollup.json")
    ):
        out = system_health.collect_system_health()
    assert "sections" in out
    assert "database" in out["sections"]
    assert out["collect_ms"] >= 0


def test_collect_json_serializable():
    with mock.patch("jobhunter.health.health_payload", return_value={"ok": True}), mock.patch(
        "poll_supervisor.continuous_poll_status",
        return_value={"running": False},
    ), mock.patch("jobs_db.db_file_exists", return_value=False), mock.patch(
        "continuous_poll.poll_sources_api_get",
        return_value={"enabled": {}, "sources": []},
    ), mock.patch(
        "poll_supervisor._continuous_poll_health_snapshot", return_value={}
    ), mock.patch(
        "system_health._poll_state_sources", return_value=({}, None)
    ), mock.patch(
        "jobs_list.jobs_list_cache_snapshot", return_value={}
    ), mock.patch(
        "poll_log.et_calendar_day", return_value="2099-01-01"
    ), mock.patch(
        "poll_log.daily_rollup_path", return_value=Path("/nonexistent/rollup.json")
    ):
        out = system_health.collect_system_health()
    json.dumps(out)


def test_watchdog_tail_ignores_historical_when_integrity_ok():
    lines = [
        "continuous_poll: merge writer src fail write_discovered: database disk image is malformed relevant_new=0",
        "continuous_poll: merge writer src fail write_discovered: database disk image is malformed relevant_new=0",
        "continuous_poll: merge writer ats_batch ok no qualified rows after dedup relevant_new=0",
        "continuous_poll: merge writer builtin ok relevant_new=5",
    ]
    tail = "\n".join(lines)
    wd_text, meta = system_health._watchdog_tail_text(tail, integrity_ok=True)
    stats = system_health._parse_poll_log_tail(wd_text)
    assert meta["watchdog_mode"] == "post_recovery"
    assert stats["malformed_errors"] == 0


def test_watchdog_tail_counts_active_incident():
    lines = [
        "continuous_poll: merge writer old ok relevant_new=0",
        "continuous_poll: merge writer src fail write_discovered: database disk image is malformed relevant_new=0",
    ]
    tail = "\n".join(lines)
    wd_text, meta = system_health._watchdog_tail_text(tail, integrity_ok=True)
    stats = system_health._parse_poll_log_tail(wd_text)
    assert meta["watchdog_mode"] == "active_incident"
    assert stats["malformed_errors"] == 1


def test_watchdog_tail_full_when_integrity_bad():
    tail = "database disk image is malformed\n"
    wd_text, meta = system_health._watchdog_tail_text(tail, integrity_ok=False)
    assert meta["watchdog_mode"] == "full_tail"
    assert wd_text == tail


def test_overall_rollup_ignores_historical_malformed_when_ok():
    sections = {
        "hardware": {"max_temp_c": 50, "mem": {"used_pct": 40}, "disk_staging": {"used_pct": 40}},
        "service": {"ok": True, "continuous_poll": {}},
        "polling": {"stale_enabled_no_circuit": 0, "open_circuits_count": 0, "sources": []},
        "database": {
            "file": {"exists": True},
            "integrity_ok": True,
            "integrity": {"message": "ok"},
            "fts": {"lag": 0},
        },
        "ingest": {
            "poll_log_tail": {"malformed_errors": 256, "merge_fail_lines": 0},
            "malformed_errors_watchdog": 0,
            "merge_fail_lines_watchdog": 0,
            "merge_writer_errors_watchdog": 0,
            "poll_log_watchdog": {"malformed_errors_tail": 256, "malformed_errors_recent": 0},
        },
        "resolve": {"work_queue": {"pending": 0, "error": 0}},
    }
    overall = system_health._overall_rollup(sections)
    assert overall["status"] != "critical" or not any(
        c["name"] == "db_malformed_log" for c in overall["checks"]
    )


def test_parse_poll_log_tail_merge_stats():
    tail = (
        "line\n"
        "done (total 2.34s)\n"
        "done (total 4.56s)\n"
        "slim-rev replay rev=1..2 n=3 0.12s\n"
        "url-keys replay gen=1..2 n=1 3.45ms\n"
        "url-keys scanned 8.90s\n"
        "continuous_poll: merge writer src ok\n"
        "database disk image is malformed\n"
        "merge_ok=false\n"
        "merge writer adzuna error: disk\n"
    )
    out = system_health._parse_poll_log_tail(tail)
    assert out["merge_done_count"] == 2
    assert out["merge_done_latest_s"] == 4.56
    assert out["slim_rev_replay_count"] == 1
    assert out["url_keys_replay_count"] == 1
    assert out["merge_writer_ok_lines"] >= 1
    assert out["malformed_errors"] == 1
    assert out["merge_fail_lines"] == 1
    assert out["merge_writer_error_lines"] == 1


def _reset_integrity_cache() -> None:
    system_health._INTEGRITY_CACHE.clear()
    system_health._INTEGRITY_CACHE.update(
        {"mono": 0.0, "wall": 0.0, "data": None, "fingerprint": None, "loaded": False}
    )


def _quick_check_conn(messages: list[str], calls: dict[str, int]):
    class _Conn:
        def execute(self, sql):
            assert "quick_check" in sql.lower()
            calls["n"] += 1
            msg = messages.pop(0)

            class _Row:
                def fetchone(self):
                    return (msg,)

            return _Row()

        def close(self):
            pass

    return _Conn()


def test_db_integrity_quick_check(monkeypatch, tmp_path):
    _reset_integrity_cache()
    calls = {"n": 0}
    monkeypatch.setattr(system_health, "_INTEGRITY_DISK_PATH", tmp_path / "integrity.json")
    monkeypatch.setattr(system_health, "_INTEGRITY_BG_ENABLED", False)
    monkeypatch.setattr(system_health, "_db_integrity_fingerprint", lambda: (1, 2, 0, 0))
    monkeypatch.setattr(
        system_health,
        "_db_connect",
        lambda: (_quick_check_conn(["ok", "ok"], calls), tmp_path / "x.db"),
    )
    a = system_health._db_integrity_quick_check()
    b = system_health._db_integrity_quick_check()
    assert a["ok"] is True
    assert a.get("cache_hit") is False
    assert b.get("cache_hit") is True
    assert calls["n"] == 1


def test_db_integrity_quick_check_lock_retries_then_skipped(monkeypatch):
    _reset_integrity_cache()
    sleeps: list[float] = []
    calls = {"n": 0}

    class _Row:
        def fetchone(self):
            return ("database is locked",)

    class _Conn:
        def execute(self, sql):
            calls["n"] += 1
            return _Row()

        def close(self):
            pass

    monkeypatch.setattr(system_health, "_db_connect", lambda: (_Conn(), Path("/tmp/x.db")))
    monkeypatch.setattr(system_health.time, "sleep", lambda s: sleeps.append(s))
    out = system_health._db_integrity_quick_check(force=True)
    assert calls["n"] == system_health._INTEGRITY_LOCK_ATTEMPTS
    assert len(sleeps) == system_health._INTEGRITY_LOCK_ATTEMPTS - 1
    assert out["ok"] is None
    assert out["status"] == "skipped"
    assert out.get("skip_reason") == "database_locked"


def test_integrity_fingerprint_tracks_db_and_wal(monkeypatch, tmp_path):
    db = tmp_path / "jobs.db"
    wal = tmp_path / "jobs.db-wal"
    db.write_bytes(b"abc")
    wal.write_bytes(b"")
    monkeypatch.setattr(system_health, "_integrity_db_path", lambda: db)
    first = system_health._db_integrity_fingerprint()
    os.utime(wal, (wal.stat().st_atime, wal.stat().st_mtime + 30))
    touched = system_health._db_integrity_fingerprint()
    assert touched == first
    assert touched[3] == 0
    wal.write_bytes(b"wal-grew")
    grown = system_health._db_integrity_fingerprint()
    assert first != grown
    assert first[2] == 0 and grown[2] == len(b"wal-grew")
    assert grown[3] != 0
    os.utime(db, (db.stat().st_atime, db.stat().st_mtime + 10))
    moved = system_health._db_integrity_fingerprint()
    assert moved[1] != grown[1]
    db.write_bytes(b"abcd")
    sized = system_health._db_integrity_fingerprint()
    assert sized[0] != moved[0]


def test_integrity_cold_memory_reuses_disk_when_file_unchanged(monkeypatch, tmp_path):
    _reset_integrity_cache()
    calls = {"n": 0}
    disk = tmp_path / "integrity.json"
    monkeypatch.setattr(system_health, "_INTEGRITY_DISK_PATH", disk)
    monkeypatch.setattr(system_health, "_INTEGRITY_BG_ENABLED", False)
    monkeypatch.setattr(system_health, "_db_integrity_fingerprint", lambda: (10, 20, 0, 30))
    monkeypatch.setattr(
        system_health,
        "_db_connect",
        lambda: (_quick_check_conn(["ok"], calls), tmp_path / "x.db"),
    )
    first = system_health._db_integrity_quick_check()
    assert first["ok"] is True and first["cache_hit"] is False
    assert disk.is_file()
    _reset_integrity_cache()
    second = system_health._db_integrity_quick_check()
    assert second["ok"] is True
    assert second["cache_hit"] is True
    assert calls["n"] == 1


def test_integrity_rechecks_when_wal_fingerprint_changes(monkeypatch, tmp_path):
    _reset_integrity_cache()
    calls = {"n": 0}
    fps = {"cur": (10, 20, 0, 30)}
    monkeypatch.setattr(system_health, "_INTEGRITY_DISK_PATH", tmp_path / "integrity.json")
    monkeypatch.setattr(system_health, "_INTEGRITY_BG_ENABLED", False)
    monkeypatch.setattr(system_health, "_db_integrity_fingerprint", lambda: fps["cur"])
    monkeypatch.setattr(
        system_health,
        "_db_connect",
        lambda: (_quick_check_conn(["ok", "ok"], calls), tmp_path / "x.db"),
    )
    system_health._db_integrity_quick_check()
    fps["cur"] = (10, 20, 4096, 99)
    out = system_health._db_integrity_quick_check()
    assert calls["n"] == 2
    assert out["cache_hit"] is False
    assert out["ok"] is True


def test_integrity_rechecks_when_previous_check_failed(monkeypatch, tmp_path):
    _reset_integrity_cache()
    calls = {"n": 0}
    monkeypatch.setattr(system_health, "_INTEGRITY_DISK_PATH", tmp_path / "integrity.json")
    monkeypatch.setattr(system_health, "_INTEGRITY_BG_ENABLED", False)
    monkeypatch.setattr(system_health, "_db_integrity_fingerprint", lambda: (10, 20, 0, 30))
    monkeypatch.setattr(
        system_health,
        "_db_connect",
        lambda: (_quick_check_conn(["btree error", "btree error"], calls), tmp_path / "x.db"),
    )
    first = system_health._db_integrity_quick_check()
    _reset_integrity_cache()
    second = system_health._db_integrity_quick_check()
    assert calls["n"] == 2
    assert first["ok"] is False and first["status"] == "failed"
    assert second["ok"] is False and second["cache_hit"] is False
    assert second["message"] == "btree error"


def test_integrity_valid_cache_schedules_refresh_without_pragma(monkeypatch, tmp_path):
    _reset_integrity_cache()
    calls = {"n": 0}
    started: dict[str, bool] = {}

    class _Thread:
        def __init__(self, *args, **kwargs):
            started["target"] = kwargs.get("target")

        def start(self):
            started["started"] = True

    monkeypatch.setattr(system_health, "_INTEGRITY_DISK_PATH", tmp_path / "integrity.json")
    monkeypatch.setattr(system_health, "_INTEGRITY_BG_ENABLED", True)
    monkeypatch.setattr(system_health, "_integrity_bg_started", False)
    monkeypatch.setattr(system_health.threading, "Thread", _Thread)
    monkeypatch.setattr(system_health, "_db_integrity_fingerprint", lambda: (7, 8, 0, 1))
    monkeypatch.setattr(
        system_health,
        "_db_connect",
        lambda: (_quick_check_conn(["ok", "ok"], calls), tmp_path / "x.db"),
    )
    system_health._db_integrity_quick_check()
    assert calls["n"] == 1
    assert started.get("started") is True
    again = system_health._db_integrity_quick_check()
    assert again["cache_hit"] is True
    assert calls["n"] == 1


def test_overall_integrity_locked_not_critical():
    sections = {
        "hardware": {"max_temp_c": 50, "mem": {"used_pct": 40}, "disk_staging": {"used_pct": 40}},
        "service": {"ok": True, "continuous_poll": {}},
        "polling": {"stale_enabled_no_circuit": 0, "open_circuits_count": 0, "sources": []},
        "database": {
            "file": {"exists": True},
            "integrity_ok": None,
            "integrity": {"ok": None, "message": "database is locked", "status": "skipped"},
            "fts": {"lag": 0},
        },
        "ingest": {"poll_log_tail": {"malformed_errors": 0, "merge_fail_lines": 0}},
        "resolve": {"work_queue": {"pending": 0, "error": 0}},
    }
    overall = system_health._overall_rollup(sections)
    assert not any(c["name"] == "db_integrity" for c in overall["checks"])
    assert overall["score"] >= 85


def test_attach_source_inflow():
    inflow = {
        "adzuna": {"db_total": 100, "db_24h": 5, "last_db_insert_age_s": 12.0},
    }
    rows = [{"id": "adzuna", "label": "Adzuna", "enabled": True}]
    system_health._attach_source_inflow(rows, inflow)
    assert rows[0]["db_24h"] == 5
    assert rows[0]["db_total"] == 100


def test_attach_source_inflow_adzuna_us_poll_id_maps_to_adzuna_db_source():
    inflow = {
        "adzuna": {
            "db_total": 10_662,
            "db_24h": 60,
            "db_6h": 24,
            "last_db_insert_age_s": 12.0,
        },
    }
    rows = [{"id": "adzuna_us", "label": "Adzuna (US)", "enabled": True}]
    system_health._attach_source_inflow(rows, inflow)
    assert rows[0]["db_6h"] == 24
    assert rows[0]["db_24h"] == 60
    assert rows[0]["db_total"] == 10_662


def test_overall_integrity_critical():
    sections = {
        "hardware": {"max_temp_c": 50, "mem": {"used_pct": 40}, "disk_staging": {"used_pct": 40}},
        "service": {"ok": True, "continuous_poll": {}},
        "polling": {"stale_enabled_no_circuit": 0, "open_circuits_count": 0, "sources": []},
        "database": {
            "file": {"exists": True},
            "integrity_ok": False,
            "integrity": {"message": "btree error"},
            "fts": {"lag": 0},
        },
        "ingest": {"poll_log_tail": {"malformed_errors": 2, "merge_fail_lines": 0}},
        "resolve": {"work_queue": {"pending": 0, "error": 0}},
    }
    overall = system_health._overall_rollup(sections)
    assert overall["status"] == "critical"
    assert any(c["name"] == "db_integrity" for c in overall["checks"])


def test_poll_state_cache_keyed(monkeypatch, tmp_path):
    state_path = tmp_path / "continuous_poll_state.json"
    payload = {
        "updated_at": "2026-01-01T00:00:00+00:00",
        "sources": {"src_a": {"enabled": True, "interval_s": 60, "last_ok_at": "2026-01-01T00:00:00+00:00"}},
    }
    state_path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(system_health, "ROOT", tmp_path)
    monkeypatch.setattr(system_health, "_file_stat", lambda p: {"exists": True, "bytes": 200, "mtime_iso": "x"})
    reads = {"n": 0}
    real_load = json.loads

    def counting_load(s, *a, **k):
        reads["n"] += 1
        return real_load(s, *a, **k)

    monkeypatch.setattr(system_health.json, "loads", counting_load)
    path = tmp_path / "logs" / "continuous_poll_state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    system_health._POLL_STATE_CACHE.clear()
    a, _ = system_health._poll_state_sources()
    b, meta = system_health._poll_state_sources()
    assert "src_a" in a and "src_a" in b
    assert meta.get("cache_hit") is True
    assert reads["n"] == 1


def test_poll_db_inflow_ignores_sparse_zeros():
    sources = []
    for sid, interval in (("workable", 14400), ("builtin", 3600)):
        sources.append(
            {
                "id": sid,
                "enabled": True,
                "status": "ok",
                "circuit_open": False,
                "interval_s": interval,
                "age_interval_ratio": 0.5,
                "db_24h": 0,
                "db_6h": 0 if sid == "workable" else 12,
                "last_ok_at": "2026-01-01T00:00:00+00:00",
            }
        )
    sections = {
        "polling": {"sources": sources},
        "ingest": {"rollup": {"source_metrics": {}}},
        "database": {"integrity_ok": True},
    }
    ok, warn, reason, meta = system_health._poll_db_inflow_assessment(sections)
    assert ok is True
    assert meta["sparse_ok_zero_db_24h"] == 1
    assert "merge_stall" not in reason


def test_poll_db_inflow_flags_high_volume_merge_stall():
    sections = {
        "polling": {
            "sources": [
                {
                    "id": "builtin",
                    "enabled": True,
                    "status": "ok",
                    "circuit_open": False,
                    "interval_s": 3600,
                    "age_interval_ratio": 0.2,
                    "db_24h": 0,
                    "db_6h": 0,
                }
            ]
        },
        "ingest": {
            "rollup": {
                "source_metrics": {
                    "builtin": {
                        "probes": 3,
                        "relevant_new": 5,
                        "merge_ok": 0,
                        "changed": 1,
                    }
                }
            }
        },
        "database": {"integrity_ok": True},
    }
    ok, _warn, reason, meta = system_health._poll_db_inflow_assessment(sections)
    assert ok is False
    assert "builtin" in meta["high_vol_merge_stalls"]
    assert "merge_stall_sources=builtin" in reason


def test_overall_rollup_work_queue_historical_errors_only():
    sections = {
        "hardware": {"max_temp_c": 50, "mem": {"used_pct": 40}, "disk_staging": {"used_pct": 40}},
        "service": {"ok": True, "continuous_poll": {}},
        "polling": {"stale_enabled_no_circuit": 0, "open_circuits_count": 0, "sources": []},
        "database": {
            "file": {"exists": True},
            "integrity_ok": True,
            "integrity": {"message": "ok"},
            "fts": {"lag": 0},
        },
        "ingest": {
            "poll_log_tail": {"malformed_errors": 0, "merge_fail_lines": 0},
            "malformed_errors_watchdog": 0,
            "merge_fail_lines_watchdog": 0,
            "merge_writer_errors_watchdog": 0,
        },
        "resolve": {
            "work_queue": {
                "pending": 0,
                "error": 254,
                "error_total": 254,
                "error_recent": 0,
                "error_window_h": 6,
            }
        },
    }
    overall = system_health._overall_rollup(sections)
    assert not any(c["name"] == "work_queue_errors" and c["level"] == "fail" for c in overall["checks"])
    assert overall["status"] != "critical"


def test_jobs_payload_probe_bounds_json_and_keeps_discovered_flags():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE jobs (
          id TEXT PRIMARY KEY,
          status TEXT,
          source TEXT,
          apply_url TEXT,
          job_url TEXT,
          payload_json TEXT NOT NULL
        )
        """
    )
    conn.executemany(
        "INSERT INTO jobs VALUES (?,?,?,?,?,?)",
        [
            (
                "d-url",
                "discovered",
                "greenhouse",
                "https://boards.example/apply",
                "https://boards.example/job",
                json.dumps({"region": "us", "jd_incomplete": True, "needs_url": True}),
            ),
            (
                "d-stub",
                "discovered",
                "recovered",
                "",
                "",
                json.dumps({"region": "india", "jd_incomplete": False, "needs_url": True}),
            ),
            (
                "d-plain",
                "discovered",
                "linkedin",
                "",
                "https://boards.example/j",
                json.dumps({"region": "us", "jd_incomplete": False, "needs_url": False}),
            ),
            (
                "del-stub",
                "deleted",
                "recovered",
                "",
                "",
                json.dumps({"needs_url": False, "region": "us"}),
            ),
            (
                "del-url",
                "deleted",
                "greenhouse",
                "https://boards.example/apply",
                "https://boards.example/job",
                json.dumps({"needs_url": True, "region": "us"}),
            ),
        ],
    )
    probe = system_health._jobs_payload_probe(conn)
    conn.close()
    # d-url is discovered with both URLs (outside the candidate set). del-url is
    # not an open stub and is not payload-scanned.
    assert probe["needs_url_total"] == 2
    assert probe["needs_url_open"] == 3
    assert probe["region_open"] == {"us": 2, "india": 1}
    assert probe["jd_incomplete_open"] == 1
    assert probe["stub_by_status"]["discovered"] == 2
    assert probe["stub_by_status"]["deleted"] == 1
    assert "del-url" not in str(probe["stub_by_status"])


def test_source_db_inflow_uses_created_at_index_window(monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE jobs (source TEXT, created_at TEXT, payload_json TEXT)"
    )
    now = datetime.now(timezone.utc)
    recent = (now - timedelta(hours=1)).isoformat()
    old = (now - timedelta(days=10)).isoformat()
    conn.executemany(
        "INSERT INTO jobs VALUES (?,?,?)",
        [("Indeed", recent, "{}"), ("OldBoard", old, "{}")],
    )
    monkeypatch.setattr(system_health, "_db_connect", lambda: (conn, ":memory:"))
    out = system_health._source_db_inflow()
    assert out["indeed"]["db_24h"] == 1
    assert out["indeed"]["db_6h"] == 1
    assert out["indeed"]["last_db_insert_at"] == recent
    assert "oldboard" not in out


def test_companion_units_one_systemctl_show(monkeypatch):
    sample = "\n".join(
        [
            "Id=jobhunter-prod.service",
            "ActiveState=active",
            "SubState=running",
            "MainPID=10",
            "",
            "Id=jobhunter-xvfb99.service",
            "ActiveState=inactive",
            "SubState=dead",
            "MainPID=0",
            "",
            "Id=jobhunter-x11vnc.service",
            "ActiveState=inactive",
            "SubState=dead",
            "MainPID=0",
            "",
            "Id=jobhunter-linkedin-chrome.service",
            "ActiveState=active",
            "SubState=running",
            "MainPID=11",
            "",
        ]
    )
    calls: list[list[str]] = []

    def _fake_run(cmd, **kwargs):
        calls.append(list(cmd))

        class _P:
            returncode = 0
            stdout = sample

        return _P()

    monkeypatch.setattr(system_health.subprocess, "run", _fake_run)
    units = system_health._companion_units()
    assert len(calls) == 1
    assert calls[0][0:3] == ["systemctl", "--user", "show"]
    assert "jobhunter-linkedin-chrome.service" in calls[0]
    assert len(units) == 4
    by_name = {u["unit"]: u for u in units}
    assert by_name["jobhunter-prod.service"]["active_ok"] is True
    assert by_name["jobhunter-prod.service"]["optional"] is False
    assert by_name["jobhunter-xvfb99.service"]["active_ok"] is False
    assert by_name["jobhunter-xvfb99.service"]["optional"] is True
    assert by_name["jobhunter-linkedin-chrome.service"]["main_pid"] == 11


def test_overall_rollup_thermal_warning():
    sections = {
        "hardware": {"max_temp_c": 78, "mem": {"used_pct": 40}, "disk_staging": {"used_pct": 50}},
        "service": {"ok": True, "continuous_poll": {}},
        "polling": {"stale_enabled_no_circuit": 0, "open_circuits_count": 0},
        "database": {"file": {"exists": True}, "fts": {"lag": 0}},
        "resolve": {"work_queue": {"pending": 0, "error": 0}},
    }
    overall = system_health._overall_rollup(sections)
    assert overall["status"] in ("degraded", "healthy", "critical")
    assert 0 <= overall["score"] <= 100
    assert any(c["name"] == "pi_thermal" for c in overall["checks"])


if __name__ == "__main__":
    import inspect

    mod = sys.modules[__name__]
    failures: list[str] = []
    for name, fn in sorted(inspect.getmembers(mod, inspect.isfunction)):
        if not name.startswith("test_"):
            continue
        sig = inspect.signature(fn)
        if any(p.default is inspect.Parameter.empty for p in sig.parameters.values()):
            continue  # pytest fixture tests (monkeypatch, tmp_path)
        try:
            fn()
        except Exception as exc:
            failures.append(f"{name}: {exc}")
    if failures:
        for line in failures:
            print(f"FAIL {line}", file=sys.stderr)
        sys.exit(1)
    print(f"OK test_system_health ({len([n for n, _ in inspect.getmembers(mod, inspect.isfunction) if n.startswith('test_')])} tests)")