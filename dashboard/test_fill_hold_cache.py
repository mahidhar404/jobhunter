"""Fill-hold process snapshot + 15s memo — /api/jobs must not CIM every request."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SERVER_PATH = HERE / "server.py"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))


def _load_server():
    spec = importlib.util.spec_from_file_location("jh_dashboard_fill_hold_srv", SERVER_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jh_dashboard_fill_hold_srv"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_fill_hold_ttl_is_fifteen_seconds():
    srv = _load_server()
    assert srv._FILL_HOLD_MEMO_S == 15.0
    assert srv._PROCESS_SNAPSHOT_TTL_S == 15.0


def test_fill_hold_memo_skips_rescan_within_ttl():
    srv = _load_server()
    srv._reset_fill_hold_caches()
    scans = {"n": 0}

    def _scan():
        scans["n"] += 1
        return [(42, "python3 scripts/fastfill/fast_fill.py --headed")]

    with mock.patch.object(srv, "_scan_process_snapshot", side_effect=_scan), mock.patch.object(
        srv, "_captcha_hold_marker_active", return_value=False
    ):
        assert srv._fill_hold_browser_active() is True
        assert srv._fill_hold_browser_active() is True
        assert srv._fill_hold_browser_active() is True
    assert scans["n"] == 1, "warm memo must not rescan CIM/ps"


def test_fill_hold_memo_expires_and_rescans():
    srv = _load_server()
    srv._reset_fill_hold_caches()
    scans = {"n": 0}

    def _scan():
        scans["n"] += 1
        return [(42, "python3 scripts/fastfill/fast_fill.py --headed")]

    with mock.patch.object(srv, "_FILL_HOLD_MEMO_S", 0.02), mock.patch.object(
        srv, "_PROCESS_SNAPSHOT_TTL_S", 0.02
    ), mock.patch.object(
        srv, "_scan_process_snapshot", side_effect=_scan
    ), mock.patch.object(srv, "_captcha_hold_marker_active", return_value=False):
        assert srv._fill_hold_browser_active() is True
        time.sleep(0.05)
        assert srv._fill_hold_browser_active() is True
    assert scans["n"] == 2


def test_process_snapshot_reused_for_pgrep_and_cft():
    srv = _load_server()
    srv._reset_fill_hold_caches()
    scans = {"n": 0}

    def _scan():
        scans["n"] += 1
        return [
            (10, "/path/MacOS/Google Chrome for Testing --remote-debugging-pipe"),
            (11, "python3 hybrid_fill.py"),
        ]

    with mock.patch.object(srv, "_scan_process_snapshot", side_effect=_scan):
        assert srv._chrome_for_testing_main_pids() == [10]
        assert srv._pgrep_f_pids("hybrid_fill.py") == [11]
        assert srv._pgrep_f_pids("remote-debugging-pipe") == [10]
    assert scans["n"] == 1, "one snapshot must serve every pattern match"


def test_partyrock_alone_is_not_fill_hold():
    srv = _load_server()
    srv._reset_fill_hold_caches()
    openclaw = srv.OPENCLAW_BROWSER_USER_DATA
    port = srv.OPENCLAW_BROWSER_CDP_PORT
    rows = [
        (
            111,
            f"/path/MacOS/Google Chrome for Testing "
            f"--user-data-dir={openclaw} --remote-debugging-port={port}",
        )
    ]
    with mock.patch.object(srv, "_scan_process_snapshot", return_value=rows), mock.patch.object(
        srv, "_captcha_hold_marker_active", return_value=False
    ):
        assert srv._chrome_for_testing_main_pids() == []
        assert srv._fill_hold_browser_active() is False


def test_captcha_marker_bypasses_false_memo():
    srv = _load_server()
    srv._reset_fill_hold_caches()
    with mock.patch.object(srv, "_scan_process_snapshot", return_value=[]), mock.patch.object(
        srv, "_captcha_hold_marker_active", return_value=False
    ):
        assert srv._fill_hold_browser_active() is False
    with mock.patch.object(srv, "_captcha_hold_marker_active", return_value=True):
        assert srv._fill_hold_browser_active() is True


def test_kill_path_forces_fresh_snapshot():
    srv = _load_server()
    srv._reset_fill_hold_caches()
    scans = {"n": 0}

    def _scan():
        scans["n"] += 1
        return []

    with mock.patch.object(srv, "_scan_process_snapshot", side_effect=_scan):
        srv._list_process_snapshot()
        assert scans["n"] == 1
        srv._chrome_for_testing_main_pids(fresh=True)
        assert scans["n"] == 2


def test_parse_cim_process_json():
    srv = _load_server()
    raw = json.dumps(
        [
            {"ProcessId": 44, "CommandLine": "python.exe fast_fill.py"},
            {"ProcessId": 45, "CommandLine": None},
        ]
    )
    rows = {pid: cmd for pid, cmd in srv._parse_cim_process_json(raw)}
    assert rows[44] == "python.exe fast_fill.py"
    assert rows[45] == ""
    single = srv._parse_cim_process_json(
        json.dumps({"ProcessId": 9, "CommandLine": "chrome.exe --headed"})
    )
    assert single == [(9, "chrome.exe --headed")]


def test_windows_chrome_exe_counts_as_cft_main():
    srv = _load_server()
    srv._reset_fill_hold_caches()
    rows = [
        (50, r"C:\cf\chrome-win64\chrome.exe --remote-debugging-pipe"),
        (
            51,
            f"C:\\cf\\chrome.exe --user-data-dir={srv.DASHBOARD_UI_PROFILE} "
            "--app=http://127.0.0.1:8787",
        ),
    ]
    with mock.patch.object(srv, "_scan_process_snapshot", return_value=rows):
        assert srv._chrome_for_testing_main_pids() == [50]


def test_jobs_list_warm_path_does_not_rescan_fill_hold():
    """GET /api/jobs calls fill_hold before the stamp cache — memo must keep it cheap."""
    import jobs_list as jl

    srv = _load_server()
    srv._reset_fill_hold_caches()
    scans = {"n": 0}

    def _scan():
        scans["n"] += 1
        return []

    def _read():
        return {"revision": 3, "jobs": [{"id": "a", "status": "discovered"}]}

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.db"
        jobs_file.write_bytes(b"x")
        cache: dict = {
            "mtime": None,
            "revision": None,
            "body_bytes": None,
            "etag": None,
            "fill_hold": None,
        }
        with mock.patch.object(srv, "_scan_process_snapshot", side_effect=_scan), mock.patch.object(
            srv, "_captcha_hold_marker_active", return_value=False
        ):
            kwargs = dict(
                jobs_file=jobs_file,
                read_jobs=_read,
                fill_hold_active=srv._fill_hold_browser_active,
                build_response=lambda data, fh: {
                    "jobs": data.get("jobs") or [],
                    "fill_hold_active": fh,
                },
                cache=cache,
                get_revision=lambda: 3,
            )
            jl.cached_jobs_list_response(**kwargs)
            jl.cached_jobs_list_response(**kwargs)
    assert scans["n"] == 1


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok {name}")
    print("OK test_fill_hold_cache")
