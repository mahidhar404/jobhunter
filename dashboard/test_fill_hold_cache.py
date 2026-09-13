"""Fill-hold process snapshot + 15s memo — /api/jobs must not CIM every request."""

from __future__ import annotations

import importlib.util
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
    assert not hasattr(srv, "_fill_hold_memo_verdict") or srv._FILL_HOLD_MEMO_S != 3.0


def test_fill_hold_memo_skips_rescan_within_ttl():
    srv = _load_server()
    srv._reset_fill_hold_caches()
    scans = {"n": 0}

    def _snap(*, fresh=False):
        scans["n"] += 1
        return [(42, "python3 scripts/fastfill/fast_fill.py --headed")]

    with mock.patch(
        "jobhunter.platform.process.process_snapshot", side_effect=_snap
    ), mock.patch.object(srv, "_captcha_hold_marker_active", return_value=False):
        assert srv._fill_hold_browser_active() is True
        assert srv._fill_hold_browser_active() is True
        assert srv._fill_hold_browser_active() is True
    assert scans["n"] == 1, "warm memo must not rescan CIM/ps"


def test_fill_hold_memo_stamps_after_scan():
    srv = _load_server()
    srv._reset_fill_hold_caches()

    def _slow_snap(*, fresh=False):
        time.sleep(0.03)
        return [(1, "python3 hybrid_fill.py")]

    with mock.patch.object(srv, "_FILL_HOLD_MEMO_S", 0.05), mock.patch(
        "jobhunter.platform.process.process_snapshot", side_effect=_slow_snap
    ), mock.patch.object(srv, "_captcha_hold_marker_active", return_value=False):
        assert srv._fill_hold_browser_active() is True
        # If we stamped before the scan, the 50ms TTL would already be dead.
        assert srv._fill_hold_browser_active() is True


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
        ),
        (
            112,
            r"C:\Users\yoges\JobHunter\ChromePartyRock\chrome.exe "
            "--remote-debugging-port=18800",
        ),
    ]
    with mock.patch(
        "jobhunter.platform.process.process_snapshot", return_value=rows
    ), mock.patch.object(srv, "_captcha_hold_marker_active", return_value=False):
        assert srv._chrome_for_testing_main_pids() == []
        assert srv._fill_hold_browser_active() is False


def test_captcha_marker_bypasses_false_memo():
    srv = _load_server()
    srv._reset_fill_hold_caches()
    with mock.patch(
        "jobhunter.platform.process.process_snapshot", return_value=[]
    ), mock.patch.object(srv, "_captcha_hold_marker_active", return_value=False):
        assert srv._fill_hold_browser_active() is False
    with mock.patch.object(srv, "_captcha_hold_marker_active", return_value=True):
        assert srv._fill_hold_browser_active() is True


def test_jobs_list_warm_path_does_not_call_fill_hold():
    import jobs_list as jl

    holds = {"n": 0}

    def _hold():
        holds["n"] += 1
        return False

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.db"
        jobs_file.write_bytes(b"x")
        cache = {
            "mtime": None,
            "revision": None,
            "body_bytes": None,
            "etag": None,
            "fill_hold": None,
        }
        kwargs = dict(
            jobs_file=jobs_file,
            read_jobs=lambda: {"revision": 3, "jobs": [{"id": "a"}]},
            fill_hold_active=_hold,
            build_response=lambda data, fh: {
                "jobs": data.get("jobs") or [],
                "fill_hold_active": fh,
            },
            cache=cache,
            get_revision=lambda: 3,
        )
        jl.cached_jobs_list_response(**kwargs)
        jl.cached_jobs_list_response(**kwargs)
    assert holds["n"] == 1


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok {name}")
    print("OK test_fill_hold_cache")
