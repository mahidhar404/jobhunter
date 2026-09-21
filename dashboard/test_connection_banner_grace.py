"""Connection banner must not flash on first paint / first slow /api/jobs."""

from __future__ import annotations

import re
from pathlib import Path

APP_JS = Path(__file__).resolve().parent / "static" / "app.js"


def test_app_js_connection_banner_grace_not_first_paint():
    src = APP_JS.read_text(encoding="utf-8")
    assert "showConnectionBanner" in src
    assert "connection-error-bar" in src
    assert "connection-retry-btn" in src
    assert "POLL_FAILS_BEFORE_BANNER" in src
    assert "POLL_BANNER_GRACE_MS" in src
    assert "_pollEverSucceeded" in src
    assert "_bannerGraceActive" in src
    assert "_armUnreachableGrace" in src
    assert "_notePollSuccess" in src
    grace = re.search(r"const POLL_BANNER_GRACE_MS = (\d+)", src)
    assert grace and 3000 <= int(grace.group(1)) <= 5000
    fails = re.search(r"const POLL_FAILS_BEFORE_BANNER = (\d+)", src)
    assert fails and 2 <= int(fails.group(1)) <= 3
    poll_fn = src.split("async function poll()", 1)[1].split(
        "\n// ------------------------------------------------------------ Main views", 1
    )[0]
    assert "_isSupersededPollAbort" in poll_fn
    assert "_jobsPollTimedOut" in poll_fn
    assert "_noteJobsUnreachable" in poll_fn
    assert "jhRetry" in poll_fn
    assert "_healthLooksReachable" in src
    assert "cancelInflightDashboardFetches" in src
    grace_fn = src.split("function _armUnreachableGrace()", 1)[1].split(
        "function _notePollSuccess(", 1
    )[0]
    assert "_pollInFlight" in grace_fn
    assert "_pollFailCount" in grace_fn
    assert 'setSyncState("error")' in grace_fn
    # Grace alone must not mark the server dead; only after confirmed fails.
    assert "if (_pollEverSucceeded) return;\n    setSyncState(\"error\")" not in grace_fn
    banner_fn = src.split("function showConnectionBanner(", 1)[1].split(
        "\nfunction renderSiblingPanel(", 1
    )[0]
    assert "_bannerGraceActive" in banner_fn
    render_fn = src.split("function render()", 1)[1].split(
        "\nfunction bindOpsChrome(", 1
    )[0]
    assert 'setSyncState("error")' not in render_fn
    list_fn = src.split("function renderList()", 1)[1].split(
        "\nfunction selectJob(", 1
    )[0]
    assert "_pollEverSucceeded" in list_fn
    assert "Loading jobs" in list_fn


def test_app_js_defers_activity_until_first_jobs_success():
    src = APP_JS.read_text(encoding="utf-8")
    act_fn = src.split("async function loadContinuousPollActivity()", 1)[1].split(
        "async function loadContinuousPoll()", 1
    )[0]
    assert "if (!_pollEverSucceeded) return;" in act_fn
    poll_fn = src.split("async function poll()", 1)[1].split(
        "\n// ------------------------------------------------------------ Main views", 1
    )[0]
    assert "_jobsPollAbort && _pollEverSucceeded" in poll_fn
    note = src.split("function _notePollSuccess()", 1)[1].split(
        "function _isSupersededPollAbort(", 1
    )[0]
    assert "loadContinuousPollActivity" in note


if __name__ == "__main__":
    test_app_js_connection_banner_grace_not_first_paint()
    test_app_js_defers_activity_until_first_jobs_success()
    print("OK test_connection_banner_grace")
