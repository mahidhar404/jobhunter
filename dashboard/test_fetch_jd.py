#!/usr/bin/env python3
"""Dashboard on-demand JD fetch (POST /api/jobs/{id}/fetch-jd).

Dummy fixtures only — no live HTTP, no applicant PII.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import server as srv  # noqa: E402

APP_JS = HERE / "static" / "app.js"


class _FakeHandler:
    _handle_fetch_jd = srv.Handler._handle_fetch_jd
    _handle_enrich = srv.Handler._handle_enrich
    _handle_resolve_apply = srv.Handler._handle_resolve_apply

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


def _force_inline_fetch():
    """Bypass live worker enqueue so inline 200/400/404/504 contracts run."""
    return mock.patch("server._try_enqueue_job_action", return_value=False)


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
    with _force_inline_fetch(), mock.patch("server.read_jobs", return_value={"jobs": [job]}), mock.patch(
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
    with _force_inline_fetch(), mock.patch("server.read_jobs", return_value={"jobs": [job]}), mock.patch(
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


def test_handle_fetch_jd_separate_worker_does_not_run_in_process():
    """JOBHUNTER_SEPARATE_WORKER=1: queue only — never extract/backfill here."""
    handler = _FakeHandler()
    job = {
        "id": "sep-1",
        "status": "discovered",
        "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
        "job_description": "",
    }
    os.environ["JOBHUNTER_SEPARATE_WORKER"] = "1"
    try:
        with mock.patch("jobhunter.roles.is_alive", return_value=False), mock.patch(
            "jobhunter.queue.enqueue", return_value=42
        ) as enq, mock.patch(
            "backfill_missing_jds.fetch_jd_for_job_record"
        ) as fetch, mock.patch(
            "server.read_jobs", return_value={"jobs": [job]}
        ):
            handler._handle_fetch_jd("sep-1", {"force": True})
        fetch.assert_not_called()
        enq.assert_called_once()
        status, payload = handler.last
        assert status in (202, 503)
        assert payload.get("queued") or payload.get("error")
        assert "text" not in payload or not payload.get("ok")
    finally:
        os.environ.pop("JOBHUNTER_SEPARATE_WORKER", None)


def test_handle_enrich_separate_worker_does_not_run_in_process():
    handler = _FakeHandler()
    job = {
        "id": "sep-e",
        "apply_url": "https://www.linkedin.com/jobs/view/9",
        "job_description": "",
    }
    os.environ["JOBHUNTER_SEPARATE_WORKER"] = "1"
    try:
        with mock.patch("jobhunter.roles.is_alive", return_value=False), mock.patch(
            "jobhunter.queue.enqueue", return_value=7
        ) as enq, mock.patch(
            "backfill_missing_jds.fetch_jd_for_job_record"
        ) as fetch, mock.patch(
            "resolve_apply_urls.resolve_job_id"
        ) as resolve, mock.patch(
            "server.read_jobs", return_value={"jobs": [job]}
        ):
            handler._handle_enrich("sep-e", {})
        fetch.assert_not_called()
        resolve.assert_not_called()
        enq.assert_called_once()
        status, payload = handler.last
        assert status in (202, 503)
        assert payload.get("queued") or payload.get("error")
    finally:
        os.environ.pop("JOBHUNTER_SEPARATE_WORKER", None)


def test_handle_resolve_apply_separate_worker_does_not_run_in_process():
    handler = _FakeHandler()
    os.environ["JOBHUNTER_SEPARATE_WORKER"] = "1"
    try:
        with mock.patch("jobhunter.roles.is_alive", return_value=False), mock.patch(
            "jobhunter.queue.enqueue", return_value=3
        ) as enq, mock.patch(
            "resolve_apply_urls.resolve_job_id"
        ) as resolve:
            handler._handle_resolve_apply("sep-r", {"write": True})
        resolve.assert_not_called()
        enq.assert_called_once()
        status, payload = handler.last
        assert status in (202, 503)
    finally:
        os.environ.pop("JOBHUNTER_SEPARATE_WORKER", None)


def test_handle_fetch_jd_missing_job_is_404():
    handler = _FakeHandler()
    with _force_inline_fetch(), mock.patch("server.read_jobs", return_value={"jobs": []}):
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

    with _force_inline_fetch(), mock.patch("server.read_jobs", return_value={"jobs": [job]}), mock.patch(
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
    assert "enrichJob" in src
    assert "/enrich" in src
    assert "Resolve & Fetch" in src
    assert "jobCanEnrich" in src
    assert "jobFetchJdNeedsAttention" in src
    assert "jobNeedsJdFetch" in src
    assert 'busy ? "Working…" : "Resolve & Fetch"' in src
    assert "ENRICH_TIMEOUT_MS =" in src
    assert 'jdFetchButtonHtml(job, { placement: "action" })' in src
    assert "enrich-act" in src
    assert "attention" in src[src.index("function jdFetchButtonHtml"):src.index("const ENRICH_TIMEOUT_MS")]
    enrich_fn = src.split("async function enrichJob(", 1)[1].split(
        "\nasync function ", 1
    )[0]
    assert "enrichInflight.add(jobId)" in enrich_fn
    assert "finally {" in enrich_fn
    assert "enrichInflight.delete(jobId)" in enrich_fn
    assert "AbortController" in enrich_fn
    assert "force" in enrich_fn
    assert "jobFetchJdNeedsAttention" in enrich_fn
    # Drop WORKING and paint JD before the jobs-list poll — overlay used to
    # show success while the pane still said Working / no description.
    success = enrich_fn.split("stampResolveApplyFields", 1)[1]
    cache_i = success.index("jdCache.set")
    delete_i = success.index("enrichInflight.delete(jobId)")
    paint_i = success.index("renderDossier()")
    poll_i = success.index("await poll()")
    assert cache_i < delete_i < paint_i < poll_i
    assert "loading: false" in success


def test_ui_clears_working_on_202_timeout_without_waiting_for_poll():
    """WORKING must drop on worker_down 202 / abort; accepted 202 polls the task."""
    src = APP_JS.read_text(encoding="utf-8")
    enrich_fn = src.split("async function enrichJob(", 1)[1].split(
        "\nasync function ", 1
    )[0]
    timeout_line = [
        ln for ln in src.splitlines() if ln.strip().startswith("const ENRICH_TIMEOUT_MS")
    ][0]
    timeout_ms = int(timeout_line.split("=")[1].strip().rstrip(";").replace("_", ""))
    assert timeout_ms <= 30_000
    assert "ENRICH_POLL_BUDGET_MS" in src
    assert "pollWorkQueueTask" in src
    assert "/api/work-queue/" in src
    assert "res.status === 202" in enrich_fn or "res.status == 202" in enrich_fn
    assert 'reason === "accepted"' in enrich_fn or "reason === 'accepted'" in enrich_fn
    # worker_down path still paints failure before the success-path poll.
    assert "Worker is down" in enrich_fn
    assert "enrichInflight.delete(jobId)" in enrich_fn.split("finally {", 1)[1]
    assert "AbortError" in enrich_fn
    assert "jdCache.set" in enrich_fn


def test_ui_fetch_jd_action_always_when_url():
    """Action-row Resolve & Fetch mirrors prior Fetch JD: available whenever a URL exists."""
    src = APP_JS.read_text(encoding="utf-8")
    can = src[src.index("function jobCanEnrich"):src.index("function jobCanFetchJd")]
    assert "isGuestRole()" in can
    assert "apply_url" in can
    assert "jobNeedsJdFetch" not in can
    btn = src[src.index("function jdFetchButtonHtml"):src.index("const ENRICH_TIMEOUT_MS")]
    assert 'placement === "action"' in btn
    assert "jobCanEnrich" in btn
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
