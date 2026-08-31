#!/usr/bin/env python3
"""Dashboard on-demand JD fetch (POST /api/jobs/{id}/fetch-jd).

Dummy fixtures only — no live HTTP, no applicant PII.
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import server as srv  # noqa: E402

APP_JS = HERE / "static" / "app.js"


class _FakeHandler:
    _handle_fetch_jd = srv.Handler._handle_fetch_jd

    def __init__(self):
        self.responses = []

    def _send_json(self, payload, status=200, **_kwargs):
        self.responses.append((status, payload))

    @property
    def last(self):
        return self.responses[-1]


def _mock_locked_job(handler: _FakeHandler, *, job=None, data=None):
    lock_ctx = mock.MagicMock()
    lock_ctx.__enter__.return_value = (
        data if data is not None else {"jobs": [job] if job else []},
        job,
    )
    lock_ctx.__exit__.return_value = False
    handler._locked_job = mock.Mock(return_value=lock_ctx)


def test_fetch_jd_is_posted_job_action():
    assert "fetch-jd" in srv.Handler._JOB_ACTION_POST
    method, takes_payload = srv.Handler._JOB_ACTION_POST["fetch-jd"]
    assert method == "_handle_fetch_jd"
    assert takes_payload is True


def test_handle_fetch_jd_writes_jd():
    handler = _FakeHandler()
    job = {
        "id": "gh-1",
        "status": "discovered",
        "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
        "job_description": "",
    }
    fake_fetch = {
        "ok": True,
        "method": "api",
        "chars": 1200,
        "text": "Senior ML Engineer\n\nRequirements\n" + ("Python. " * 200),
    }
    _mock_locked_job(handler, job=job)
    with mock.patch("server.read_jobs", return_value={"jobs": [job]}), mock.patch(
        "backfill_missing_jds.fetch_jd_for_job_record", return_value=fake_fetch
    ) as fn, mock.patch("backfill_missing_jds.write_full_description") as wwrite, mock.patch(
        "backfill_missing_jds.apply_jd_fields", return_value=None
    ):
        handler._handle_fetch_jd("gh-1", {})
    fn.assert_called_once()
    wwrite.assert_called_once()
    status, payload = handler.last
    assert status == 200
    assert payload["ok"] is True
    assert payload["method"] == "api"
    assert payload["chars"] == 1200
    assert "Requirements" in payload["job_description"]


def test_handle_fetch_jd_skip_linkedin_is_400():
    handler = _FakeHandler()
    job = {"id": "li-1", "apply_url": "https://www.linkedin.com/jobs/view/1"}
    with mock.patch("server.read_jobs", return_value={"jobs": [job]}), mock.patch(
        "backfill_missing_jds.fetch_jd_for_job_record",
        return_value={
            "ok": False,
            "reason": "linkedin",
            "message": "LinkedIn pages need login",
        },
    ):
        handler._handle_fetch_jd("li-1", {})
    status, payload = handler.last
    assert status == 400
    assert payload["reason"] == "linkedin"


def test_handle_fetch_jd_missing_job_is_404():
    handler = _FakeHandler()
    with mock.patch("server.read_jobs", return_value={"jobs": []}):
        handler._handle_fetch_jd("ghost", {})
    status, _payload = handler.last
    assert status == 404


def test_handle_fetch_jd_timeout_is_504():
    handler = _FakeHandler()
    job = {
        "id": "adz-1",
        "apply_url": "https://www.adzuna.com/land/ad/1",
        "job_description": "",
    }

    class _SlowPool:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def submit(self, _fn, *_args, **_kwargs):
            fut = mock.Mock()
            fut.result = mock.Mock(side_effect=srv.concurrent.futures.TimeoutError())
            return fut

    with mock.patch("server.read_jobs", return_value={"jobs": [job]}), mock.patch(
        "server.concurrent.futures.ThreadPoolExecutor", _SlowPool
    ):
        handler._handle_fetch_jd("adz-1", {})
    status, payload = handler.last
    assert status == 504
    assert payload.get("reason") == "timeout"


def test_apply_list_tag_stamps_staffing_from_jd():
    job = {
        "title": "ML Engineer",
        "company": "Acme Staffing LLC",
        "location": "Remote, US",
    }
    srv.apply_list_tag_stamps_from_jd(
        job,
        "We are a leading IT staffing agency placing candidates for our clients.",
    )
    assert job.get("staffing_agency") is True


def test_ui_exposes_fetch_jd_action():
    src = APP_JS.read_text(encoding="utf-8")
    assert "fetchJobJd" in src
    assert "/fetch-jd" in src
    assert "Fetch JD" in src
    assert "jobCanFetchJd" in src
    assert "jobFetchJdNeedsAttention" in src
    assert "jobNeedsJdFetch" in src
    assert 'busy ? "Fetching…" : "Fetch JD"' in src
    assert "FETCH_JD_TIMEOUT_MS = 90_000" in src
    assert 'jdFetchButtonHtml(job, { placement: "action" })' in src
    assert "fetch-jd-act" in src
    assert "attention" in src[src.index("function jdFetchButtonHtml"):src.index("const FETCH_JD_TIMEOUT_MS")]
    fetch_fn = src.split("async function fetchJobJd(", 1)[1].split(
        "\nasync function ", 1
    )[0]
    assert "fetchJdInflight.add(jobId)" in fetch_fn
    assert "finally {" in fetch_fn
    assert "fetchJdInflight.delete(jobId)" in fetch_fn
    assert "AbortController" in fetch_fn
    assert "force" in fetch_fn
    assert "jobFetchJdNeedsAttention" in fetch_fn


def test_ui_fetch_jd_action_always_when_url():
    """Action-row Fetch JD mirrors Resolve: available whenever a URL exists."""
    src = APP_JS.read_text(encoding="utf-8")
    can = src[src.index("function jobCanFetchJd"):src.index("function jobFetchJdNeedsAttention")]
    assert "isGuestRole()" in can
    assert "apply_url" in can
    assert "jobNeedsJdFetch" not in can
    btn = src[src.index("function jdFetchButtonHtml"):src.index("const FETCH_JD_TIMEOUT_MS")]
    assert 'placement === "action"' in btn
    assert "jobCanFetchJd" in btn
    assert "quiet" in btn


def test_ui_orphan_stuck_retry_buttons():
    src = APP_JS.read_text(encoding="utf-8")
    assert "isOrphanStuckJob" in src
    assert "submitOrphanAnswer" in src
    assert "Retry pipeline" in src
    assert "Skip to Open" in src
    assert "in-progress status was orphaned" in src


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok {name}")
    print("OK test_fetch_jd")
