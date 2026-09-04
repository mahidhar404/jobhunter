"""jd_incomplete on the slim jobs-list payload — stamp-only, no jd_full I/O.

Dummy JDs only — no applicant PII.
"""
from __future__ import annotations

import importlib.util
import sys
import tempfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SERVER_PATH = HERE / "server.py"

TRUNCATED_INTRO = (
    "NextGen Federal Systems, LLC (NextGen) is seeking a Senior "
    "Statistician to work on our Operational Analysis Support "
    "contract in the 618th Air Operations Center at Scott AFB. "
    "Successful candidates will employ modern statistical tools."
)
COMPLETE_JD = (
    TRUNCATED_INTRO
    + "\n\nPosition Requirements\n"
    + ("Experience with SAS and R. " * 80)
)


def _load_server():
    spec = importlib.util.spec_from_file_location("jh_dashboard_jd_incomplete", SERVER_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jh_dashboard_jd_incomplete"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_empty_jd_is_incomplete():
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        srv.RESUMES_DIR = Path(td)
        with mock.patch.object(
            srv, "load_raw_job_description", side_effect=AssertionError("jd read")
        ):
            slim = srv.slim_job_for_list({"id": "empty-jd", "job_description": ""})
    assert slim["jd_incomplete"] is True
    assert "job_description" not in slim


def test_stamped_incomplete_without_jd_read():
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        srv.RESUMES_DIR = root
        job_dir = root / "trunc-jd"
        job_dir.mkdir()
        (job_dir / "jd_full.txt").write_text(TRUNCATED_INTRO, encoding="utf-8")
        with mock.patch.object(
            srv, "load_raw_job_description", side_effect=AssertionError("jd read")
        ):
            slim = srv.slim_job_for_list(
                {
                    "id": "trunc-jd",
                    "job_description": TRUNCATED_INTRO,
                    "jd_incomplete": True,
                    "work_mode": "unknown",
                    "clearance": False,
                    "us_person": False,
                }
            )
    assert slim["jd_incomplete"] is True


def test_stamped_complete_short_preview_skips_jd_full():
    srv = _load_server()
    preview = srv._trim_job_description_preview(COMPLETE_JD)
    assert len(preview) < 600
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        srv.RESUMES_DIR = root
        job_dir = root / "full-jd"
        job_dir.mkdir()
        (job_dir / "jd_full.txt").write_text(COMPLETE_JD, encoding="utf-8")
        with mock.patch.object(
            srv, "load_raw_job_description", side_effect=AssertionError("jd read")
        ):
            slim = srv.slim_job_for_list(
                {
                    "id": "full-jd",
                    "job_description": preview,
                    "jd_incomplete": False,
                    "work_mode": "remote",
                    "clearance": False,
                    "us_person": False,
                }
            )
    assert slim["has_description"] is True
    assert slim["jd_incomplete"] is False
    assert "job_description" not in slim


def test_complete_stamp_survives_truncated_looking_preview():
    """Real JDs: long intro before Requirements → trimmed preview looks thin.

    Stamp False + jd_full pointer must stay complete (the old OR misclassified
    nearly every complete JD).
    """
    srv = _load_server()
    long_intro = (
        "Acme Corp is seeking a Data Engineer to join our platform team. "
        "We build reliable pipelines and care about data quality. "
    ) * 8
    full = (
        long_intro
        + "\n\nResponsibilities\n"
        + ("Own batch and streaming pipelines. " * 40)
        + "\n\nRequirements\n"
        + ("Python and SQL experience required. " * 40)
    )
    preview = srv._trim_job_description_preview(full)
    assert "… [full text in resumes/<id>/jd_full.txt]" in preview
    from jd_quality import looks_truncated_jd

    assert looks_truncated_jd(preview) is True  # preview alone looks thin
    assert looks_truncated_jd(full) is False
    with tempfile.TemporaryDirectory() as td:
        srv.RESUMES_DIR = Path(td)
        with mock.patch.object(
            srv, "load_raw_job_description", side_effect=AssertionError("jd read")
        ):
            slim = srv.slim_job_for_list(
                {
                    "id": "intro-heavy",
                    "job_description": preview,
                    "jd_incomplete": False,
                }
            )
    assert slim["jd_incomplete"] is False


def test_stale_false_stamp_on_truncated_preview():
    """Thin intro-only preview with jd_incomplete=False still lists incomplete."""
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        srv.RESUMES_DIR = Path(td)
        with mock.patch.object(
            srv, "load_raw_job_description", side_effect=AssertionError("jd read")
        ):
            slim = srv.slim_job_for_list(
                {
                    "id": "stale-stamp",
                    "job_description": TRUNCATED_INTRO,
                    "jd_incomplete": False,
                }
            )
    assert slim["has_description"] is True
    assert slim["jd_incomplete"] is True


def test_empty_description_incomplete():
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        srv.RESUMES_DIR = Path(td)
        with mock.patch.object(
            srv, "load_raw_job_description", side_effect=AssertionError("jd read")
        ):
            slim = srv.slim_job_for_list({"id": "no-desc"})
    assert slim["jd_incomplete"] is True
    assert slim["has_description"] is False


def test_stamp_jd_incomplete_reads_outside_write_lock():
    """jd_full I/O must not run while holding locked_jobs_for_write (EX)."""
    srv = _load_server()
    events: list[str] = []

    class _FakeCtx:
        def __enter__(self):
            events.append("ex_enter")
            return {"revision": 1, "jobs": [{"id": "need-stamp", "job_description": "x"}]}

        def __exit__(self, *args):
            events.append("ex_exit")
            return False

    def _load(job):
        events.append("jd_read")
        return COMPLETE_JD, "jd_full"

    with mock.patch.object(srv, "read_jobs", return_value={
        "revision": 1,
        "jobs": [{"id": "need-stamp", "job_description": "x"}],
    }), mock.patch.object(
        srv, "locked_jobs_for_write", side_effect=lambda **kw: _FakeCtx()
    ), mock.patch.object(
        srv, "load_raw_job_description", side_effect=_load
    ), mock.patch.object(srv, "_invalidate_jobs_list_cache"):
        n = srv._stamp_jd_incomplete_into_jobs()
    assert n == 1
    assert events[0] == "jd_read"
    assert events.index("jd_read") < events.index("ex_enter")


def test_stamp_refreshes_stale_true_when_full_jd_complete():
    """Startup restamp: jd_incomplete=True but jd_full complete → False."""
    srv = _load_server()
    events: list[str] = []

    class _FakeCtx:
        def __enter__(self):
            events.append("ex_enter")
            return {
                "revision": 1,
                "jobs": [{
                    "id": "stale-true",
                    "job_description": "x",
                    "jd_incomplete": True,
                }],
            }

        def __exit__(self, *args):
            events.append("ex_exit")
            return False

    with mock.patch.object(srv, "read_jobs", return_value={
        "revision": 1,
        "jobs": [{
            "id": "stale-true",
            "job_description": "x",
            "jd_incomplete": True,
        }],
    }), mock.patch.object(
        srv, "locked_jobs_for_write", side_effect=lambda **kw: _FakeCtx()
    ), mock.patch.object(
        srv, "load_raw_job_description", return_value=(COMPLETE_JD, "jd_full")
    ), mock.patch.object(srv, "_invalidate_jobs_list_cache"):
        n = srv._stamp_jd_incomplete_into_jobs()
    assert n == 1


def test_index_html_jh_port_meta_uses_bound_port():
    srv = _load_server()
    srv._dashboard_bound_port = 8799
    handler = srv.Handler.__new__(srv.Handler)
    captured: dict = {}

    class _W:
        def write(self, b):
            captured["body"] = b

    handler.wfile = _W()  # type: ignore[attr-defined]
    handler.send_response = lambda *a, **k: None  # type: ignore[method-assign]
    handler.send_header = lambda *a, **k: None  # type: ignore[method-assign]
    handler.end_headers = lambda: None  # type: ignore[method-assign]
    handler._send_file(HERE / "static" / "index.html", "text/html")
    body = captured["body"]
    assert b'name="jh-port" content="8799"' in body
    assert b'name="jh-port" content="8787"' not in body


def test_index_html_cache_busts_scripts_with_build_id():
    """Shell must stamp ?v=<build_id> on all ops scripts so soft-reload fetches new JS."""
    srv = _load_server()
    stamp = srv.DASHBOARD_BUILD_ID.encode("ascii", "ignore")
    handler = srv.Handler.__new__(srv.Handler)
    captured: dict = {}

    class _W:
        def write(self, b):
            captured["body"] = b

    handler.wfile = _W()  # type: ignore[attr-defined]
    handler.send_response = lambda *a, **k: None  # type: ignore[method-assign]
    handler.send_header = lambda *a, **k: None  # type: ignore[method-assign]
    handler.end_headers = lambda: None  # type: ignore[method-assign]
    handler._send_file(HERE / "static" / "index.html", "text/html")
    body = captured["body"]
    assert b'name="jh-build" content="' + stamp + b'"' in body
    for name in (b"job_sort.js", b"discovery-pipeline.js", b"app.js"):
        stamped = b'src="/' + name + b"?v=" + stamp + b'"'
        assert stamped in body
        # Bare src="/name" (no ?v=) must be gone — substring check is wrong
        # because stamped URL starts with that prefix.
        assert body.count(b'src="/' + name) == 1
        assert stamped in body


APP_JS = HERE / "static" / "app.js"


class _EnrichFakeHandler:
    _handle_enrich = None  # set after load

    def __init__(self):
        self.responses = []

    def _send_json(self, payload, status=200, **_kwargs):
        self.responses.append((status, payload))

    @property
    def last(self):
        return self.responses[-1]

    def _locked_job(self, job_id):
        lock_ctx = mock.MagicMock()
        lock_ctx.__enter__.return_value = ({"jobs": []}, None)
        lock_ctx.__exit__.return_value = False
        return lock_ctx


def test_enrich_is_posted_job_action():
    srv = _load_server()
    assert "enrich" in srv.Handler._JOB_ACTION_POST
    method, takes_payload = srv.Handler._JOB_ACTION_POST["enrich"]
    assert method == "_handle_enrich"
    assert takes_payload is True


def test_handle_enrich_resolves_then_fetches_jd():
    srv = _load_server()
    handler = _EnrichFakeHandler()
    handler._handle_enrich = srv.Handler._handle_enrich.__get__(handler, _EnrichFakeHandler)
    job = {
        "id": "li-enrich-1",
        "status": "discovered",
        "apply_url": "https://www.linkedin.com/jobs/view/123",
        "job_description": "",
    }
    resolve_out = {
        "ok": True,
        "id": "li-enrich-1",
        "confidence": "high",
        "url": "https://boards.greenhouse.io/acme/jobs/1",
        "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
        "method": "linkedin_session",
    }
    jd_out = {
        "ok": True,
        "method": "api",
        "chars": 1500,
        "text": "Senior ML Engineer\n\nRequirements\n" + ("Python. " * 200),
    }
    updated_job = {**job, "apply_url": resolve_out["apply_url"]}
    lock_ctx = mock.MagicMock()
    lock_ctx.__enter__.return_value = ({"jobs": [updated_job]}, updated_job)
    lock_ctx.__exit__.return_value = False
    handler._locked_job = mock.Mock(return_value=lock_ctx)
    with mock.patch.object(srv, "read_jobs", return_value={"jobs": [job]}), mock.patch(
        "resolve_apply_urls.resolve_job_id", return_value=resolve_out
    ) as rfn, mock.patch(
        "backfill_missing_jds.needs_jd", side_effect=[True, False]
    ), mock.patch(
        "backfill_missing_jds.fetch_jd_for_job_record", return_value=jd_out
    ) as jfn, mock.patch(
        "backfill_missing_jds.write_full_description"
    ) as wwrite, mock.patch(
        "backfill_missing_jds.apply_jd_fields", return_value=None
    ), mock.patch.object(srv, "_invalidate_jobs_list_cache"), mock.patch.object(
        srv, "slim_job_for_list", side_effect=lambda j: dict(j)
    ), mock.patch.object(
        srv, "sanitize_job_description_for_display", side_effect=lambda t: t
    ):
        handler._handle_enrich("li-enrich-1", {})
    rfn.assert_called_once()
    jfn.assert_called_once()
    wwrite.assert_called_once()
    status, payload = handler.last
    assert status == 200
    assert payload["resolved"] is True
    assert payload["jd_filled"] is True
    assert payload["resolve_method"] == "linkedin_session"
    assert payload["jd_method"] == "api"


def test_handle_enrich_keeps_existing_jd_when_extract_not_fuller():
    srv = _load_server()
    handler = _EnrichFakeHandler()
    handler._handle_enrich = srv.Handler._handle_enrich.__get__(handler, _EnrichFakeHandler)
    job = {
        "id": "adz-enrich-1",
        "status": "discovered",
        "apply_url": "https://www.adzuna.com/details/5870516267",
        "job_description": "Required Technical Skills\n" + ("Python Azure RAG. " * 40),
        "jd_incomplete": False,
    }
    resolve_out = {
        "ok": True,
        "id": "adz-enrich-1",
        "confidence": "low",
        "url": None,
        "reason": "no_ats_host",
        "message": "Search did not find a company/ATS apply URL.",
        "method": "public_search",
    }
    jd_out = {
        "ok": False,
        "reason": "no_upgrade",
        "method": "extract",
        "message": "Extract ran but did not find a fuller description.",
    }
    with mock.patch.object(srv, "read_jobs", return_value={"jobs": [job]}), mock.patch(
        "resolve_apply_urls.resolve_job_id", return_value=resolve_out
    ), mock.patch(
        "backfill_missing_jds.needs_jd", return_value=True
    ), mock.patch(
        "backfill_missing_jds.fetch_jd_for_job_record", return_value=jd_out
    ), mock.patch.object(srv, "_invalidate_jobs_list_cache"):
        handler._handle_enrich("adz-enrich-1", {"force": True})
    status, payload = handler.last
    assert status == 200
    assert payload["ok"] is True
    assert payload["resolved"] is False
    assert payload["jd_filled"] is False
    assert "fuller description" not in str(payload.get("error") or "").lower()


def test_handle_enrich_skips_when_complete():
    srv = _load_server()
    handler = _EnrichFakeHandler()
    handler._handle_enrich = srv.Handler._handle_enrich.__get__(handler, _EnrichFakeHandler)
    job = {
        "id": "gh-complete",
        "apply_url": "https://boards.greenhouse.io/acme/jobs/9",
        "job_description": "Complete JD " + ("x" * 1200),
        "jd_incomplete": False,
    }
    with mock.patch.object(srv, "read_jobs", return_value={"jobs": [job]}), mock.patch(
        "resolve_apply_urls.needs_apply_resolution", return_value=False
    ), mock.patch(
        "resolve_apply_urls.apply_url_still_linkedin", return_value=False
    ), mock.patch(
        "resolve_apply_urls.is_easy_apply_job", return_value=False
    ), mock.patch(
        "backfill_missing_jds.needs_jd", return_value=False
    ):
        handler._handle_enrich("gh-complete", {})
    status, payload = handler.last
    assert status == 200
    assert payload["resolved"] is False
    assert payload["jd_filled"] is False
    assert "complete" in (payload.get("message") or "").lower()


def test_ui_exposes_enrich_action():
    src = APP_JS.read_text(encoding="utf-8")
    assert "enrichJob" in src
    assert "/enrich" in src
    assert "Resolve & Fetch" in src
    assert "enrichInflight" in src
    assert "jobEnrichNeedsAttention" in src
    assert 'placement: "action"' in src
    action_block = src[src.index("function renderDossier"):src.index("function renderCopyKitPanel")]
    assert "resolveApplyButtonHtml" not in action_block


if __name__ == "__main__":
    test_empty_jd_is_incomplete()
    test_stamped_incomplete_without_jd_read()
    test_stamped_complete_short_preview_skips_jd_full()
    test_complete_stamp_survives_truncated_looking_preview()
    test_stale_false_stamp_on_truncated_preview()
    test_empty_description_incomplete()
    test_stamp_jd_incomplete_reads_outside_write_lock()
    test_stamp_refreshes_stale_true_when_full_jd_complete()
    test_index_html_jh_port_meta_uses_bound_port()
    test_index_html_cache_busts_scripts_with_build_id()
    test_enrich_is_posted_job_action()
    test_handle_enrich_resolves_then_fetches_jd()
    test_handle_enrich_keeps_existing_jd_when_extract_not_fuller()
    test_handle_enrich_skips_when_complete()
    test_ui_exposes_enrich_action()
    print("OK test_jd_incomplete")
