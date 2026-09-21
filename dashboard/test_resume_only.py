#!/usr/bin/env python3
"""Generate-resume-only: Start payload + pipeline stops before fill.

Dummy fixtures only — never real applicant PII or tailored resumes.
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import server as srv  # noqa: E402

APP_JS = HERE / "static" / "app.js"
INDEX_HTML = HERE / "static" / "index.html"


class _FakeStartHandler:
    """Drives ``_handle_start`` without standing up HTTP."""

    _job = srv.Handler._job
    _locked_job = srv.Handler._locked_job
    _handle_start = srv.Handler._handle_start

    def __init__(self):
        self.responses = []

    def _send_json(self, payload, status=200, **_kwargs):
        self.responses.append((status, payload))

    @property
    def last(self):
        return self.responses[-1]


def _dummy_job(job_id="resume-only-1", **extra):
    job = {
        "id": job_id,
        "status": "discovered",
        "status_detail": "Open",
        "title": "Dummy ML Role",
        "company": "Fixture Corp",
        "location": "Remote",
        "apply_url": "https://example.test/apply/dummy",
        "session_key": f"agent:job-hunter:job-{job_id}",
        "job_description": "Dummy JD for generate-only tests — not real PII.",
    }
    job.update(extra)
    return job


def test_parse_resume_only_accepts_resume_only_and_skip_fill():
    assert srv._parse_resume_only({}) is False
    assert srv._parse_resume_only(None) is False
    assert srv._parse_resume_only({"resume_only": True}) is True
    assert srv._parse_resume_only({"resume_only": "true"}) is True
    assert srv._parse_resume_only({"resume_only": False}) is False
    assert srv._parse_resume_only({"skip_fill": True}) is True
    assert srv._parse_resume_only({"skip_fill": "1"}) is True
    assert srv._parse_resume_only({"skip_fill": False}) is False
    # resume_only wins when both are present
    assert srv._parse_resume_only({"resume_only": False, "skip_fill": True}) is False


def test_handle_start_resume_only_forces_tailor_and_skips_fill_handoff():
    job_id = "start-resume-only"
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        jobs_file = td_path / "jobs.json"
        lock_file = td_path / "jobs.json.lock"
        jobs_file.write_text(json.dumps({"revision": 1, "jobs": [_dummy_job(job_id)]}))
        lock_file.touch()
        captured = {}

        class _CaptureThread:
            def __init__(self, target=None, args=(), kwargs=None, daemon=None):
                captured["target"] = target
                captured["args"] = args
                captured["kwargs"] = dict(kwargs or {})

            def start(self):
                captured["started"] = True

        handler = _FakeStartHandler()
        with (
            mock.patch.object(srv, "JOBS_FILE", jobs_file),
            mock.patch.object(srv, "JOBS_LOCK_FILE", lock_file),
            mock.patch.object(srv._jobs_lock_mod, "JOBS_FILE", jobs_file),
            mock.patch.object(srv._jobs_lock_mod, "LOCK_FILE", lock_file),
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False),
            mock.patch.object(srv._jobs_lock_mod, "use_jobs_db", return_value=False),
            mock.patch.object(srv, "_session_running_local", return_value=False),
            mock.patch.object(srv, "_prewarm_openclaw_browser_async"),
            mock.patch.object(srv, "clear_fill_activity"),
            mock.patch.object(srv, "append_fill_activity"),
            mock.patch.object(
                srv, "partyrock_url", return_value="https://partyrock.example.test/"
            ),
            mock.patch.object(srv.threading, "Thread", _CaptureThread),
        ):
            handler._handle_start(
                job_id,
                {
                    "test_mode": True,
                    "resume_only": True,
                    "skip_partyrock": True,
                    "force_partyrock": False,
                },
            )

        try:
            status, payload = handler.last
            assert status == 200, payload
            assert payload.get("ok") is True
            assert payload.get("resume_only") is True
            assert payload.get("skip_partyrock") is False
            assert payload.get("force_partyrock") is True
            assert payload.get("fill_after_tailor") == "none"
            assert captured.get("started") is True
            kw = captured["kwargs"]
            assert kw.get("resume_only") is True
            assert kw.get("skip_partyrock") is False
            assert kw.get("force_partyrock") is True
            assert kw.get("test_mode") is True
            assert kw.get("preclaimed") is True

            saved = json.loads(jobs_file.read_text())["jobs"][0]
            assert saved["status"] == "tailoring"
            assert "fill" not in (saved.get("status_detail") or "").lower() or "no fill" in (
                saved.get("status_detail") or ""
            ).lower() or "resume only" in (saved.get("status_detail") or "").lower()
        finally:
            srv._release_fill_job(job_id)


def test_resume_only_reuses_on_disk_resume_without_partyrock():
    """Generate-only with an existing PDF skips PartyRock unless force_partyrock."""
    job = _dummy_job("j-skip")
    resume = srv.ROOT / "resumes" / "j-skip" / "resume.pdf"
    rec = {
        "read_jobs": mock.MagicMock(return_value={"jobs": [job]}),
        "write_jobs": mock.MagicMock(),
        "resolve_job_resume_file": mock.MagicMock(return_value=resume),
        "clear_fill_activity": mock.MagicMock(),
        "append_fill_activity": mock.MagicMock(),
        "pipeline_milestone": mock.MagicMock(),
        "run_hybrid_fill_dummy": mock.MagicMock(),
        "_fill_skipping_partyrock": mock.MagicMock(),
        "_ensure_openclaw_managed_browser": mock.MagicMock(return_value={"ok": True}),
        "_pipeline_stop_if_aborted": mock.MagicMock(return_value=True),
    }

    with mock.patch.multiple(srv, **rec):
        srv._run_tailor_then_fill_body(
            "j-skip",
            test_mode=True,
            skip_partyrock=True,
            force_partyrock=False,
            resume_only=True,
        )
    rec["_fill_skipping_partyrock"].assert_called_once()
    rec["run_hybrid_fill_dummy"].assert_not_called()
    skip_kw = rec["_fill_skipping_partyrock"].call_args.kwargs
    assert skip_kw.get("resume_only") is True
    assert skip_kw.get("existing_resume") == resume


def test_resume_only_forces_partyrock_despite_skip_flags():
    """Explicit force_partyrock still regenerates even when a PDF exists."""
    job = _dummy_job("j-force")
    resume = srv.ROOT / "resumes" / "j-force" / "resume.pdf"
    rec = {
        "read_jobs": mock.MagicMock(return_value={"jobs": [job]}),
        "write_jobs": mock.MagicMock(),
        "resolve_job_resume_file": mock.MagicMock(return_value=resume),
        "clear_fill_activity": mock.MagicMock(),
        "append_fill_activity": mock.MagicMock(),
        "pipeline_milestone": mock.MagicMock(),
        "run_hybrid_fill_dummy": mock.MagicMock(),
        "_fill_skipping_partyrock": mock.MagicMock(),
        "_ensure_openclaw_managed_browser": mock.MagicMock(return_value={"ok": True}),
        "_pipeline_stop_if_aborted": mock.MagicMock(return_value=True),
    }

    with mock.patch.multiple(srv, **rec):
        srv._run_tailor_then_fill_body(
            "j-force",
            test_mode=True,
            skip_partyrock=True,
            force_partyrock=True,
            resume_only=True,
        )
    rec["_fill_skipping_partyrock"].assert_not_called()
    rec["run_hybrid_fill_dummy"].assert_not_called()


def test_handle_start_resume_only_skips_partyrock_when_pdf_exists():
    """Start generate-only with on-disk PDF must not force PartyRock."""
    job_id = "start-resume-only-exists"
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        jobs_file = td_path / "jobs.json"
        lock_file = td_path / "jobs.json.lock"
        resumes = td_path / "resumes" / job_id
        resumes.mkdir(parents=True)
        pdf = resumes / "resume.pdf"
        pdf.write_bytes(
            b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
        )
        jobs_file.write_text(
            json.dumps(
                {
                    "revision": 1,
                    "jobs": [
                        _dummy_job(
                            job_id,
                            resume_path=f"resumes/{job_id}/resume.pdf",
                            resume_on_disk=False,  # stale stamp
                        )
                    ],
                }
            )
        )
        lock_file.touch()
        captured = {}

        class _CaptureThread:
            def __init__(self, target=None, args=(), kwargs=None, daemon=None):
                captured["target"] = target
                captured["args"] = args
                captured["kwargs"] = dict(kwargs or {})

            def start(self):
                captured["started"] = True

        handler = _FakeStartHandler()
        with (
            mock.patch.object(srv, "JOBS_FILE", jobs_file),
            mock.patch.object(srv, "JOBS_LOCK_FILE", lock_file),
            mock.patch.object(srv._jobs_lock_mod, "JOBS_FILE", jobs_file),
            mock.patch.object(srv._jobs_lock_mod, "LOCK_FILE", lock_file),
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False),
            mock.patch.object(srv._jobs_lock_mod, "use_jobs_db", return_value=False),
            mock.patch.object(srv, "ROOT", td_path),
            mock.patch.object(srv, "RESUMES_DIR", td_path / "resumes"),
            mock.patch.object(srv, "_session_running_local", return_value=False),
            mock.patch.object(srv, "_prewarm_openclaw_browser_async"),
            mock.patch.object(srv, "clear_fill_activity"),
            mock.patch.object(srv, "append_fill_activity"),
            mock.patch.object(srv.threading, "Thread", _CaptureThread),
        ):
            handler._handle_start(
                job_id,
                {
                    "test_mode": True,
                    "resume_only": True,
                    "skip_partyrock": True,
                    "force_partyrock": False,
                },
            )

        try:
            status, payload = handler.last
            assert status == 200, payload
            assert payload.get("ok") is True
            assert payload.get("resume_only") is True
            assert payload.get("force_partyrock") is False
            assert payload.get("skip_partyrock") is True
            assert payload.get("partyrock") is False
            assert payload.get("resume_on_disk") is True
            assert payload.get("fill_after_tailor") == "none"
            assert captured.get("started") is True
            kw = captured["kwargs"]
            assert kw.get("resume_only") is True
            assert kw.get("force_partyrock") is False
            assert kw.get("skip_partyrock") is True
        finally:
            srv._release_fill_job(job_id)

def test_pipeline_resume_only_stops_before_fill():
    """Stubbed PartyRock/tectonic: generate-only publishes PDF and does not fill."""
    job_id = "pipe-resume-only"
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        jobs_file = td_path / "jobs.json"
        lock_file = td_path / "jobs.json.lock"
        resumes = td_path / "resumes" / job_id
        resumes.mkdir(parents=True)
        (resumes / "jd_full.txt").write_text(
            "Dummy job description for generate-only pipeline test.\n",
            encoding="utf-8",
        )
        jobs_file.write_text(
            json.dumps(
                {
                    "revision": 1,
                    "jobs": [
                        _dummy_job(
                            job_id,
                            status="tailoring",
                            status_detail="Waiting on resume from PartyRock…",
                            fill_gen=1,
                        )
                    ],
                }
            )
        )
        lock_file.touch()

        def _fake_subprocess(cmd, log_name, timeout_s, **kwargs):
            log_path = td_path / "logs"
            log_path.mkdir(exist_ok=True)
            out = log_path / log_name
            out.write_text("ok\n", encoding="utf-8")
            cmd0 = " ".join(str(c) for c in cmd)
            if "tailor_resume" in cmd0 or "TAILOR" in cmd0.upper():
                (resumes / "resume.tex").write_text(
                    "\\documentclass{article}\\begin{document}Dummy\\end{document}\n",
                    encoding="utf-8",
                )
                return 0, out
            if "tectonic" in cmd0:
                (resumes / "resume.pdf").write_bytes(
                    b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\ntrailer<<>>\n%%EOF\n"
                )
                return 0, out
            if "fit_resume_pages" in cmd0:
                return 0, out
            return 0, out

        fill_calls: list[tuple] = []

        def _fake_fill(*args, **kwargs):
            fill_calls.append((args, kwargs))

        done = threading.Event()
        err: list[BaseException] = []

        def _run() -> None:
            patches = {
                "JOBS_FILE": jobs_file,
                "JOBS_LOCK_FILE": lock_file,
                "ROOT": td_path,
                "RESUMES_DIR": td_path / "resumes",
                "INBOUND_MEDIA_DIR": td_path / "inbound",
                "_jl_use_jobs_db": mock.MagicMock(return_value=False),
                "_run_subprocess_step": _fake_subprocess,
                "_ensure_openclaw_managed_browser": mock.MagicMock(return_value={}),
                "close_job_partyrock_tab": mock.MagicMock(return_value=None),
                "partyrock_url": mock.MagicMock(
                    return_value="https://partyrock.example.test/"
                ),
                "partyrock_mode_label": mock.MagicMock(return_value="Testing"),
                "run_hybrid_fill_dummy": _fake_fill,
                "_publish_resume_by_company": mock.MagicMock(return_value=None),
                "_cleanup_old_inbound_resumes": mock.MagicMock(),
                "run_agent_message": mock.MagicMock(),
            }
            try:
                with mock.patch.multiple(srv, **patches), mock.patch.object(
                    srv._jobs_lock_mod, "JOBS_FILE", jobs_file
                ), mock.patch.object(
                    srv._jobs_lock_mod, "LOCK_FILE", lock_file
                ), mock.patch.object(
                    srv._jobs_lock_mod, "use_jobs_db", return_value=False
                ):
                    tok = srv._bind_fill_run_ctx(job_id, 1)
                    try:
                        srv._run_tailor_then_fill_body(
                            job_id,
                            test_mode=True,
                            skip_partyrock=False,
                            force_partyrock=True,
                            restore_status="discovered",
                            fill_run_gen=1,
                            resume_only=True,
                        )
                    finally:
                        srv._fill_run_ctx.reset(tok)
            except BaseException as e:
                err.append(e)
            finally:
                done.set()

        t = threading.Thread(target=_run, name="resume-only-pipe", daemon=True)
        t.start()
        if not done.wait(15.0):
            raise AssertionError("generate-only pipeline hung (>15s)")
        t.join(timeout=1.0)
        if err:
            raise err[0]

        saved = json.loads(jobs_file.read_text(encoding="utf-8"))
        job = next(j for j in saved["jobs"] if j["id"] == job_id)
        assert not fill_calls, f"fill must not start on generate-only: {fill_calls}"
        assert job.get("resume_path"), job
        assert job.get("resume_on_disk") is True, job
        assert job["status"] == "resume_ready", job
        assert job["status"] not in srv.IN_PROGRESS_STATUSES, job
        assert job["status"] != "discovered", job
        from stats_aggregate import queue_bucket

        assert queue_bucket(job["status"]) == "progress", job
        detail = (job.get("status_detail") or "").lower()
        assert "fill when you want" in detail or "resume ready" in detail, job
        assert job["status"] not in ("navigating", "filling", "tailoring")


def test_persist_compiled_resume_only_does_not_prepare_fill():
    job_id = "persist-resume-only"
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        jobs_file = td_path / "jobs.json"
        lock_file = td_path / "jobs.json.lock"
        resumes = td_path / "resumes" / job_id
        resumes.mkdir(parents=True)
        resume_pdf = resumes / "resume.pdf"
        resume_pdf.write_bytes(
            b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
        )
        jobs_file.write_text(
            json.dumps(
                {
                    "revision": 1,
                    "jobs": [
                        _dummy_job(
                            job_id,
                            status="tailoring",
                            fill_gen=2,
                        )
                    ],
                }
            )
        )
        lock_file.touch()
        with (
            mock.patch.object(srv, "JOBS_FILE", jobs_file),
            mock.patch.object(srv, "JOBS_LOCK_FILE", lock_file),
            mock.patch.object(srv, "ROOT", td_path),
            mock.patch.object(srv._jobs_lock_mod, "JOBS_FILE", jobs_file),
            mock.patch.object(srv._jobs_lock_mod, "LOCK_FILE", lock_file),
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False),
            mock.patch.object(srv._jobs_lock_mod, "use_jobs_db", return_value=False),
        ):
            tok = srv._fill_run_ctx.set((job_id, 2))
            try:
                srv._persist_compiled_resume_after_tectonic(
                    job_id,
                    resume_pdf=resume_pdf,
                    compile_ok=True,
                    compile_exit=0,
                    compile_log=td_path / "tectonic_dummy.log",
                    resume_only=True,
                )
            finally:
                srv._fill_run_ctx.reset(tok)
        saved = json.loads(jobs_file.read_text(encoding="utf-8"))
        job = next(j for j in saved["jobs"] if j["id"] == job_id)
        assert job["status"] == "tailoring", job
        assert "Preparing fill" not in (job.get("status_detail") or "")
        assert job.get("resume_path")


def test_app_js_generate_resume_only_menu_and_payload():
    src = APP_JS.read_text(encoding="utf-8")
    popover = src.split("function renderFillPopover", 1)[1].split(
        "function renderResumePopover", 1
    )[0]
    assert "Generate resume only" in popover
    assert "Tailor + Fill" in popover
    assert ">Fill</button>" in popover or ">Fill<" in popover
    assert "no form fill" in popover.lower() or "then stop" in popover.lower()
    assert "Fill with resume" not in popover
    assert 'name="fill-mode"' not in popover
    assert 'id="fill-menu-btn"' in src
    assert "toggleFillMenu" in src
    assert "executeFillMenuOption" in src
    start_mode = src.split("async function startJobFillMode", 1)[1].split(
        "\nfunction timelineKind", 1
    )[0]
    assert "resume-only" in start_mode
    assert "resumeOnly: true" in start_mode or "resumeOnly:true" in start_mode
    assert "forceRegenerate" in start_mode
    start_fn = src.split("async function startJob(jobId", 1)[1].split(
        "\nfunction toggleTestMode(", 1
    )[0]
    assert "resume_only:" in start_fn
    exec_only = src.split("function executeResumeOnly", 1)[1].split(
        "function toggleTreatResumeOnFile", 1
    )[0]
    assert "showToast" in exec_only
    assert "Generate resume" in exec_only
    assert "jobHasDiskResume(job)" in exec_only
    assert "Regenerate with PartyRock" in exec_only
    assert "forceRegenerate" in exec_only
    assert "previewJobResume" in exec_only
    # Leftover tailoring/navigating after web restart / failed Play is
    # reclaimable; only live fill/resuming (and CAPTCHA hold) hard-blocks.
    assert 'job.status === "filling"' in exec_only
    assert 'job.status === "resuming"' in exec_only
    assert "ACTIVE_PROGRESS_STATUSES.has(job.status)" not in exec_only
    assert "refreshJobResumeFromServer" in src
    select_fn = src.split("function selectJob", 1)[1].split("\nfunction ", 1)[0]
    assert "refreshJobResumeFromServer(id)" in select_fn
    pop_handlers = src.split("function bindDossierPopoverHandlers", 1)[1].split(
        "const _fillFaceBusyJobs", 1
    )[0]
    assert "Click-pinned (.open)" in pop_handlers
    assert "setDossierActionPopoverOpen(wrapId, false)" not in pop_handlers.split("mouseleave")[1].split("focusout")[0]
    assert "e.relatedTarget" in pop_handlers
    exec_menu = src.split("function executeFillMenuOption", 1)[1].split(
        "function executeResumeOnly", 1
    )[0]
    assert 'setDossierActionPopoverOpen("fill-wrap", false)' in exec_menu
    assert "resume-only" in exec_menu
    # Face click keeps Fill / Tailor + Fill; generate-only is a menu action.
    face = src.split("function fillModeLabel", 1)[1].split("function fillFaceLabel", 1)[0]
    assert "Generate resume only" not in face
    html = INDEX_HTML.read_text(encoding="utf-8")
    assert "fill-menu-btn" in html
    assert "#fill-wrap > #fill-btn" in html
    assert "fill-pop-actions" in html
    assert "#fill-wrap.open .dossier-popover" in html


def test_orphan_stuck_retry_requeues_pipeline_not_agent():
    job_id = "orphan-resume-only"
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        jobs_file = td_path / "jobs.json"
        lock_file = td_path / "jobs.json.lock"
        jobs_file.write_text(
            json.dumps(
                {
                    "revision": 1,
                    "jobs": [
                        _dummy_job(
                            job_id,
                            status="stuck",
                            status_detail=(
                                "No running fill/tailor process — in-progress status was orphaned "
                                "(server restart or crashed worker). Use Retry or Skip."
                            ),
                            question="Retry?",
                            last_start_options={
                                "test_mode": False,
                                "resume_only": True,
                                "force_partyrock": True,
                                "skip_partyrock": False,
                            },
                            timeline=[
                                {
                                    "event": "start",
                                    "detail": "Start queued (real) — generate resume only (no fill).",
                                }
                            ],
                        )
                    ],
                }
            )
        )
        lock_file.touch()
        captured = {}

        class _CaptureThread:
            def __init__(self, target=None, args=(), kwargs=None, daemon=None):
                captured["target"] = target
                captured["args"] = args
                captured["kwargs"] = dict(kwargs or {})

            def start(self):
                captured["started"] = True

        with (
            mock.patch.object(srv, "JOBS_FILE", jobs_file),
            mock.patch.object(srv, "JOBS_LOCK_FILE", lock_file),
            mock.patch.object(srv._jobs_lock_mod, "JOBS_FILE", jobs_file),
            mock.patch.object(srv._jobs_lock_mod, "LOCK_FILE", lock_file),
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False),
            mock.patch.object(srv._jobs_lock_mod, "use_jobs_db", return_value=False),
            mock.patch.object(srv, "clear_fill_activity"),
            mock.patch.object(srv, "append_fill_activity"),
            mock.patch.object(srv.threading, "Thread", _CaptureThread),
        ):
            ok, followup = srv.submit_job_answer(job_id, "retry")
            assert ok is True
            assert captured.get("started") is not True
            srv._run_submit_followup(followup)

        assert captured.get("started") is True
        assert captured["target"] is srv.run_tailor_then_fill
        assert captured["args"] == (job_id,)
        assert captured["kwargs"].get("resume_only") is True
        saved = json.loads(jobs_file.read_text())["jobs"][0]
        assert saved.get("question") is None


def test_orphan_stuck_retry_compile_only_when_tex_exists():
    """Orphan retry with resume.tex but no PDF should compile-only (skip PartyRock)."""
    job_id = "orphan-compile-only"
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        jobs_file = td_path / "jobs.json"
        lock_file = td_path / "jobs.json.lock"
        resumes = td_path / "resumes" / job_id
        resumes.mkdir(parents=True)
        (resumes / "resume.tex").write_text(
            "\\documentclass{article}\\begin{document}Dummy\\end{document}\n",
            encoding="utf-8",
        )
        jobs_file.write_text(
            json.dumps(
                {
                    "revision": 1,
                    "jobs": [
                        _dummy_job(
                            job_id,
                            status="stuck",
                            status_detail=(
                                "No running fill/tailor process — in-progress status was orphaned "
                                "(server restart or crashed worker). Use Retry or Skip."
                            ),
                            question="Retry?",
                            last_start_options={
                                "test_mode": True,
                                "resume_only": False,
                                "force_partyrock": True,
                                "skip_partyrock": False,
                            },
                        )
                    ],
                }
            )
        )
        lock_file.touch()
        captured = {}

        class _CaptureThread:
            def __init__(self, target=None, args=(), kwargs=None, daemon=None):
                captured["target"] = target
                captured["args"] = args
                captured["kwargs"] = dict(kwargs or {})

            def start(self):
                captured["started"] = True

        with (
            mock.patch.object(srv, "JOBS_FILE", jobs_file),
            mock.patch.object(srv, "JOBS_LOCK_FILE", lock_file),
            mock.patch.object(srv, "ROOT", td_path),
            mock.patch.object(srv, "RESUMES_DIR", td_path / "resumes"),
            mock.patch.object(srv._jobs_lock_mod, "JOBS_FILE", jobs_file),
            mock.patch.object(srv._jobs_lock_mod, "LOCK_FILE", lock_file),
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False),
            mock.patch.object(srv._jobs_lock_mod, "use_jobs_db", return_value=False),
            mock.patch.object(srv, "clear_fill_activity"),
            mock.patch.object(srv, "append_fill_activity"),
            mock.patch.object(srv.threading, "Thread", _CaptureThread),
        ):
            ok, followup = srv.submit_job_answer(job_id, "retry")
            assert ok is True
            assert captured.get("started") is not True
            srv._run_submit_followup(followup)

        assert captured.get("started") is True
        kw = captured["kwargs"]
        assert kw.get("force_partyrock") is False
        assert kw.get("skip_partyrock") is False
        assert kw.get("fill_options", {}).get("compile_only") is True
        saved = json.loads(jobs_file.read_text())["jobs"][0]
        assert saved["status"] == "tailoring"
        assert "compiling resume.tex" in (saved.get("status_detail") or "").lower()


def test_orphan_stuck_skip_returns_to_open():
    job_id = "orphan-skip-open"
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        jobs_file = td_path / "jobs.json"
        lock_file = td_path / "jobs.json.lock"
        jobs_file.write_text(
            json.dumps(
                {
                    "revision": 1,
                    "jobs": [
                        _dummy_job(
                            job_id,
                            status="stuck",
                            status_detail=(
                                "No running fill/tailor process — in-progress status was orphaned "
                                "(server restart or crashed worker). Use Retry or Skip."
                            ),
                            question="Retry?",
                        )
                    ],
                }
            )
        )
        lock_file.touch()
        with (
            mock.patch.object(srv, "JOBS_FILE", jobs_file),
            mock.patch.object(srv, "JOBS_LOCK_FILE", lock_file),
            mock.patch.object(srv._jobs_lock_mod, "JOBS_FILE", jobs_file),
            mock.patch.object(srv._jobs_lock_mod, "LOCK_FILE", lock_file),
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False),
            mock.patch.object(srv._jobs_lock_mod, "use_jobs_db", return_value=False),
        ):
            ok, followup = srv.submit_job_answer(job_id, "skip")
            assert ok is True
            assert followup is None
        saved = json.loads(jobs_file.read_text())["jobs"][0]
        assert saved["status"] == "discovered"
        assert saved.get("question") is None


def test_handle_start_reclaims_stale_tailoring_without_live_pipeline():
    """Leftover tailoring (no thread/proc) must Start again, not 409."""
    job_id = "stale-tailor-claim"
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        jobs_file = td_path / "jobs.json"
        lock_file = td_path / "jobs.json.lock"
        jobs_file.write_text(
            json.dumps(
                {
                    "revision": 1,
                    "jobs": [_dummy_job(job_id, status="tailoring")],
                }
            )
        )
        lock_file.write_text("")
        captured: dict = {}

        class _CaptureThread:
            def __init__(self, *args, **kwargs):
                captured["kwargs"] = kwargs.get("kwargs") or {}
                captured["started"] = False

            def start(self):
                captured["started"] = True

        handler = _FakeStartHandler()
        srv._active_fill_jobs.discard(job_id)
        with (
            mock.patch.object(srv, "JOBS_FILE", jobs_file),
            mock.patch.object(srv, "JOBS_LOCK_FILE", lock_file),
            mock.patch.object(srv._jobs_lock_mod, "JOBS_FILE", jobs_file),
            mock.patch.object(srv._jobs_lock_mod, "LOCK_FILE", lock_file),
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False),
            mock.patch.object(srv._jobs_lock_mod, "use_jobs_db", return_value=False),
            mock.patch.object(srv, "_session_running_local", return_value=False),
            mock.patch.object(srv, "_fill_pipeline_live", return_value=False),
            mock.patch.object(srv, "_prewarm_openclaw_browser_async"),
            mock.patch.object(srv, "clear_fill_activity"),
            mock.patch.object(srv, "append_fill_activity"),
            mock.patch.object(
                srv, "partyrock_url", return_value="https://partyrock.example.test/"
            ),
            mock.patch.object(srv.threading, "Thread", _CaptureThread),
        ):
            handler._handle_start(
                job_id,
                {"test_mode": True, "resume_only": True, "force_partyrock": True},
            )
        try:
            status, payload = handler.last
            assert status == 200, payload
            assert payload.get("ok") is True
            assert payload.get("force_partyrock") is True
            assert payload.get("skip_partyrock") is False
            assert captured.get("started") is True
            saved = json.loads(jobs_file.read_text())["jobs"][0]
            assert saved["status"] == "tailoring"
        finally:
            srv._release_fill_job(job_id)


def test_handle_start_409s_when_pipeline_still_live():
    job_id = "live-tailor-claim"
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        jobs_file = td_path / "jobs.json"
        lock_file = td_path / "jobs.json.lock"
        jobs_file.write_text(
            json.dumps(
                {
                    "revision": 1,
                    "jobs": [_dummy_job(job_id, status="tailoring")],
                }
            )
        )
        lock_file.write_text("")
        handler = _FakeStartHandler()
        with (
            mock.patch.object(srv, "JOBS_FILE", jobs_file),
            mock.patch.object(srv, "JOBS_LOCK_FILE", lock_file),
            mock.patch.object(srv._jobs_lock_mod, "JOBS_FILE", jobs_file),
            mock.patch.object(srv._jobs_lock_mod, "LOCK_FILE", lock_file),
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False),
            mock.patch.object(srv._jobs_lock_mod, "use_jobs_db", return_value=False),
            mock.patch.object(srv, "_session_running_local", return_value=False),
            mock.patch.object(srv, "_prewarm_openclaw_browser_async"),
            mock.patch.object(srv, "clear_fill_activity"),
            mock.patch.object(srv, "append_fill_activity"),
            mock.patch.object(srv.threading, "Thread"),
        ):
            handler._handle_start(
                job_id,
                {"test_mode": False, "resume_only": True},
            )
        status, payload = handler.last
        assert status == 200, payload
        assert payload.get("test_mode") is False
        assert payload.get("partyrock_mode") == "real"
        url = payload.get("partyrock_url") or ""
        assert "VLnKjx0N6" in url
        assert url.endswith("/Ultron-Resume-v3")
        assert "Testing" not in url
        assert "qmkzfuEtp" not in url


def test_handle_start_test_mode_uses_testing_url() -> None:
    job_id = "start-test-url"
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        jobs_file = td_path / "jobs.json"
        lock_file = td_path / "jobs.json.lock"
        jobs_file.write_text(json.dumps({"revision": 1, "jobs": [_dummy_job(job_id)]}))
        lock_file.touch()
        handler = _FakeStartHandler()
        with (
            mock.patch.object(srv, "JOBS_FILE", jobs_file),
            mock.patch.object(srv, "JOBS_LOCK_FILE", lock_file),
            mock.patch.object(srv._jobs_lock_mod, "JOBS_FILE", jobs_file),
            mock.patch.object(srv._jobs_lock_mod, "LOCK_FILE", lock_file),
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False),
            mock.patch.object(srv._jobs_lock_mod, "use_jobs_db", return_value=False),
            mock.patch.object(srv, "_session_running_local", return_value=False),
            mock.patch.object(srv, "_prewarm_openclaw_browser_async"),
            mock.patch.object(srv, "clear_fill_activity"),
            mock.patch.object(srv, "append_fill_activity"),
            mock.patch.object(srv.threading, "Thread"),
        ):
            handler._handle_start(
                job_id,
                {"test_mode": True, "resume_only": True},
            )
        status, payload = handler.last
        assert status == 200, payload
        assert payload.get("test_mode") is True
        assert payload.get("partyrock_mode") == "test"
        url = payload.get("partyrock_url") or ""
        assert "qmkzfuEtp" in url
        assert "Ultron-Resume-v3-Testing" in url


def test_ensure_partyrock_passes_mode_url() -> None:
    src = (ROOT / "dashboard" / "fill_engine.py").read_text(encoding="utf-8")
    assert "ensure_partyrock_browser_direct(url=url)" in src
    assert '_ensure_openclaw_managed_browser(required=True, url=pr_url)' in src
    jobs_src = (ROOT / "dashboard" / "http_jobs.py").read_text(encoding="utf-8")
    assert "_prewarm_openclaw_browser_async(url=pr_url)" in jobs_src


def test_resume_only_partyrock_failure_skips_agent_fallback_in_source() -> None:
    """Generate-resume-only must stuck+Retry — not thrash via agent PartyRock."""
    src = (ROOT / "dashboard" / "fill_engine.py").read_text(encoding="utf-8")
    assert "PartyRock generate-resume failed" in src
    assert "PartyRock tailor interrupted" in src
    assert "retrying once" in src
    # Failure gate must appear before the agent fallback message.
    gen_pos = src.index("PartyRock generate-resume failed")
    agent_pos = src.index("Falling back to agent for resume.tex only.")
    assert gen_pos < agent_pos


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok {name}")
    print("OK test_resume_only")
