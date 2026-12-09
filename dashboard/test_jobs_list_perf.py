"""Phase 1 regression tests for the dashboard jobs-list data path."""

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

_DOMAIN_PY = (
    "server.py",
    "http_jobs.py",
    "http_ops.py",
    "http_static.py",
    "jobs_store.py",
    "fill_engine.py",
)


def _src() -> str:
    return "\n".join((HERE / n).read_text(encoding="utf-8") for n in _DOMAIN_PY)


def _load_server():
    spec = importlib.util.spec_from_file_location("jh_dashboard_perf_srv", SERVER_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jh_dashboard_perf_srv"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_slim_job_resolves_resume_even_when_stamp_false():
    """Stale resume_on_disk=False must not hide an on-disk PDF (Resume red bug)."""
    import jobs_list as jl

    job = {
        "id": "stale-false",
        "resume_path": "resumes/stale-false/resume.pdf",
        "resume_on_disk": False,
    }
    fake_pdf = Path("/tmp/stale-false-resume.pdf")

    def _resolve(j):
        assert j["id"] == "stale-false"
        return fake_pdf

    slim = jl.slim_job_for_list(
        job,
        resolve_resume_file=_resolve,
        conventional_resume_filename=lambda _j: "Fixture_resume_stale.pdf",
        root=Path("/tmp"),
    )
    assert slim.get("resume_on_disk") is True
    assert slim.get("resume_path")
    assert slim.get("resume_display_name") == "Fixture_resume_stale.pdf"


def test_slim_job_false_stamp_without_resolver_stays_false():
    """When no resolver is injected, fall back to the persisted stamp."""
    import jobs_list as jl

    slim = jl.slim_job_for_list(
        {
            "id": "flagged",
            "resume_path": "resumes/flagged/resume.pdf",
            "resume_on_disk": False,
        }
    )
    assert slim.get("resume_on_disk") is False
    assert slim.get("resume_path") in (None, "")


def test_slim_job_uses_persisted_resume_flag_without_resolve():
    """Legacy name kept: server slim always injects resolve_job_resume_file."""
    srv = _load_server()
    job = {
        "id": "flagged",
        "resume_path": "resumes/flagged/resume.pdf",
        "resume_on_disk": False,
    }
    # Resolver runs even for False stamps (disk-truth for Resume button).
    with mock.patch.object(srv, "resolve_job_resume_file", return_value=None) as resolve:
        slim = srv.slim_job_for_list(job)
    resolve.assert_called_once()
    assert slim.get("resume_on_disk") in (False, None)
    assert slim.get("resume_path") in (None, "")


def test_http_load_job_dict_repairs_stale_resume_on_disk_stamp():
    """GET /api/jobs/<id> must stamp resume_on_disk when PDF already exists."""
    srv = _load_server()
    job_id = "fictiv-stale-resume-stamp"
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        jobs_file = td_path / "jobs.json"
        lock_file = td_path / "jobs.json.lock"
        resumes = td_path / "resumes" / job_id
        resumes.mkdir(parents=True)
        (resumes / "resume.pdf").write_bytes(
            b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
        )
        jobs_file.write_text(
            json.dumps(
                {
                    "revision": 1,
                    "jobs": [
                        {
                            "id": job_id,
                            "status": "stuck",
                            "title": "Senior AI Growth Engineer",
                            "company": "Fictiv",
                            "resume_path": f"resumes/{job_id}/resume.pdf",
                            "resume_on_disk": False,
                            "session_key": f"agent:job-hunter:job-{job_id}",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        lock_file.touch()

        class _H:
            def _job(self, data, jid):
                return next(
                    (j for j in (data.get("jobs") or []) if j.get("id") == jid),
                    None,
                )

        with (
            mock.patch.object(srv, "JOBS_FILE", jobs_file),
            mock.patch.object(srv, "JOBS_LOCK_FILE", lock_file),
            mock.patch.object(srv._jobs_lock_mod, "JOBS_FILE", jobs_file),
            mock.patch.object(srv._jobs_lock_mod, "LOCK_FILE", lock_file),
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False),
            mock.patch.object(srv._jobs_lock_mod, "use_jobs_db", return_value=False),
            mock.patch.object(srv, "ROOT", td_path),
            mock.patch.object(srv, "RESUMES_DIR", td_path / "resumes"),
        ):
            out = srv._http_load_job_dict(_H(), job_id)

        assert out is not None
        assert out.get("resume_on_disk") is True
        assert out.get("resume_path")
        saved = json.loads(jobs_file.read_text(encoding="utf-8"))["jobs"][0]
        assert saved.get("resume_on_disk") is True


def test_slim_job_caps_sources_and_omits_deleted_bloat():
    """Serve/portproxy die on multi-MB /api/jobs — cap mirrors + slim deleted."""
    import jobs_list as jl

    fat_sources = [
        {
            "name": f"src{i}",
            "apply_url": f"https://example.com/apply/{i}",
            "job_url": f"https://example.com/job/{i}",
            "extra_blob": "x" * 500,
        }
        for i in range(40)
    ]
    slim = jl.slim_job_for_list(
        {
            "id": "fat",
            "status": "discovered",
            "title": "Engineer",
            "sources": fat_sources,
            "alternate_urls": [f"https://alt.example/{i}" for i in range(50)],
            "session_key": "agent:job-hunter:secret",
            "qa_log": [{"n": i} for i in range(20)],
            "job_description": "secret jd body",
        }
    )
    assert "job_description" not in slim
    assert "session_key" not in slim
    assert "qa_log" not in slim
    assert len(slim.get("sources") or []) <= jl._MAX_LIST_SOURCES
    assert len(slim.get("alternate_urls") or []) <= jl._MAX_LIST_ALT_URLS
    deleted = jl.slim_job_for_list(
        {
            "id": "gone",
            "status": "deleted",
            "title": "Old",
            "company": "Co",
            "deleted_at": "2026-01-01T00:00:00+00:00",
            "deleted_reason": "excessive_yoe",
            "min_yoe": 6,
            "salary_min": 94000,
            "salary_max": 94000,
            "work_mode": "hybrid",
            "staffing_agency": False,
            "sources": fat_sources,
            "alternate_urls": [f"https://alt.example/{i}" for i in range(50)],
            "apply_url": "https://example.com/apply",
            "session_key": "nope",
        }
    )
    assert deleted.get("deleted_reason") == "excessive_yoe"
    assert deleted.get("min_yoe") == 6
    assert deleted.get("salary_min") == 94000
    assert deleted.get("work_mode") == "hybrid"
    assert "sources" not in deleted
    assert "alternate_urls" not in deleted
    assert "session_key" not in deleted


def test_write_jobs_bumps_revision_and_writes_compact_json():
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        tmp_path = Path(td)
        jobs_file = tmp_path / "jobs.json"
        lock_file = tmp_path / "jobs.json.lock"
        jobs_file.write_text('{"revision":4,"jobs":[]}', encoding="utf-8")
        data = {"revision": 4, "jobs": [{"id": "one", "status": "discovered"}]}
        with mock.patch.object(srv, "JOBS_FILE", jobs_file), mock.patch.object(
            srv, "JOBS_LOCK_FILE", lock_file
        ), mock.patch.object(srv, "backup_jobs_file"), mock.patch.object(
            srv, "_jl_use_jobs_db", return_value=False
        ):
            srv.write_jobs(data)
        raw = jobs_file.read_text(encoding="utf-8")
        assert data["revision"] == 5
        assert json.loads(raw)["revision"] == 5
        assert raw == json.dumps(data, separators=(",", ":"))


def test_runtime_status_does_not_read_jobs():
    srv = _load_server()
    key = "agent:job-hunter:job-runtime-only"
    srv._runtime_job_snapshots[key] = {
        "id": "runtime-only",
        "company": "Example",
        "title": "Engineer",
        "status": "filling",
    }
    with mock.patch.object(srv, "read_jobs", side_effect=AssertionError("hot-path read")), \
        mock.patch.object(srv, "_running_procs", {}), \
        mock.patch.object(srv.agent_runner, "active_turn_keys", return_value={key}), \
        mock.patch.object(
            srv, "_discovery_status_in_memory", return_value={"running": False}
        ), \
        mock.patch.object(srv, "ui_lifecycle_status", return_value={}):
        status = srv.runtime_status()
    assert status["running_job_ids"] == ["runtime-only"]
    assert status["running_jobs"][0]["company"] == "Example"


def test_jobs_list_cache_hit_skips_read_jobs_when_revision_unchanged():
    """Hot 304 pollers must not load all jobs when revision is unchanged."""
    import jobs_list as jl

    reads = {"n": 0}

    def _read():
        reads["n"] += 1
        return {"revision": 12, "jobs": [{"id": "a", "status": "discovered"}]}

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.db"
        jobs_file.write_text("{}", encoding="utf-8")
        cache: dict = {
            "mtime": None,
            "revision": None,
            "body_bytes": None,
            "etag": None,
            "fill_hold": None,
        }
        build = lambda data, fh: {
            "jobs": data.get("jobs") or [],
            "fill_hold_active": fh,
        }
        kwargs = dict(
            jobs_file=jobs_file,
            read_jobs=_read,
            fill_hold_active=lambda: False,
            build_response=build,
            cache=cache,
            get_revision=lambda: 12,
        )
        holds = {"n": 0}

        def _hold():
            holds["n"] += 1
            return False

        kwargs["fill_hold_active"] = _hold
        jl.cached_jobs_list_response(**kwargs)
        assert reads["n"] == 1
        assert holds["n"] == 1
        jl.cached_jobs_list_response(**kwargs)
        assert reads["n"] == 1, "cache hit must not call read_jobs again"
        assert holds["n"] == 1, "cache hit must not call fill_hold_active / CIM"


def test_app_js_poll_inflight_and_sync_state():
    """Poll must not pile up or falsely show stale/error during slow responses."""
    source = (Path(__file__).resolve().parent / "static" / "app.js").read_text(encoding="utf-8")
    poll_fn = source.split("async function poll()", 1)[1].split(
        "\n// ------------------------------------------------------------ Utility pane", 1
    )[0]
    assert "_pollInFlight" in poll_fn
    assert "controller.abort()" in poll_fn
    assert "updateSyncAgeIndicator" in source
    assert "_syncState" in source
    assert "STALE_SYNC_SEC_ACTIVE" in source


def test_jobs_list_cache_reuses_serialized_body():
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text('{"revision":7,"jobs":[]}', encoding="utf-8")
        data = {"revision": 7, "jobs": []}
        srv._invalidate_jobs_list_cache()
        with mock.patch.object(srv, "JOBS_FILE", jobs_file), mock.patch.object(
            srv, "jobs_cache_stamp_path", return_value=jobs_file
        ), mock.patch.object(
            srv, "_jl_use_jobs_db", return_value=False
        ), mock.patch.object(srv, "read_jobs", return_value=data) as read, mock.patch.object(
            srv, "_fill_hold_browser_active", return_value=False
        ):
            first = srv._cached_jobs_list_response()
            n = read.call_count
            second = srv._cached_jobs_list_response()
            assert first == second
            assert first[1].endswith('-7-0"')
            assert n >= 1
            assert read.call_count == n  # cache hit: no extra reads


def test_jobs_list_cache_rejects_stale_body_under_newer_mtime():
    """TOCTOU: never cache an old revision under a post-write mtime."""
    import jobs_list as jl

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(
            json.dumps({"revision": 1, "jobs": [{"id": "a"}]}), encoding="utf-8"
        )
        mtimes = [jobs_file.stat().st_mtime_ns]
        reads = {"n": 0}

        def _read():
            reads["n"] += 1
            if reads["n"] == 1:
                # Simulate a writer landing after the pre-read mtime check.
                time.sleep(0.02)
                jobs_file.write_text(
                    json.dumps({"revision": 2, "jobs": [{"id": "b"}]}),
                    encoding="utf-8",
                )
                mtimes.append(jobs_file.stat().st_mtime_ns)
                return {"revision": 1, "jobs": [{"id": "a"}]}
            return json.loads(jobs_file.read_text(encoding="utf-8"))

        cache: dict = {
            "mtime": None,
            "body_bytes": None,
            "etag": None,
            "fill_hold": None,
        }
        body1, _etag1 = jl.cached_jobs_list_response(
            jobs_file=jobs_file,
            read_jobs=_read,
            fill_hold_active=lambda: False,
            build_response=lambda data, fh: {
                "jobs": data.get("jobs") or [],
                "fill_hold_active": fh,
            },
            cache=cache,
        )
        # First attempt saw mtime change mid-read and retried.
        assert reads["n"] >= 2
        payload1 = json.loads(body1.decode())
        assert payload1["jobs"][0]["id"] == "b"

        body2, _etag2 = jl.cached_jobs_list_response(
            jobs_file=jobs_file,
            read_jobs=_read,
            fill_hold_active=lambda: False,
            build_response=lambda data, fh: {
                "jobs": data.get("jobs") or [],
                "fill_hold_active": fh,
            },
            cache=cache,
        )
        payload2 = json.loads(body2.decode())
        assert payload2["jobs"][0]["id"] == "b"
        assert cache.get("mtime") == jobs_file.stat().st_mtime_ns


def test_jobs_list_etag_includes_fill_hold():
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text('{"revision":3,"jobs":[]}', encoding="utf-8")
        data = {"revision": 3, "jobs": []}
        srv._invalidate_jobs_list_cache()
        with mock.patch.object(srv, "JOBS_FILE", jobs_file), mock.patch.object(
            srv, "_jl_use_jobs_db", return_value=False
        ), mock.patch.object(srv, "read_jobs", return_value=data), mock.patch.object(
            srv, "_fill_hold_browser_active", return_value=True
        ):
            _body, etag = srv._cached_jobs_list_response()
    assert etag.endswith('-3-1"')


def test_write_jobs_refuses_empty_collapse(tmp_path=None):
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        tmp_path = Path(td)
        jobs_file = tmp_path / "jobs.json"
        lock_file = tmp_path / "jobs.json.lock"
        jobs_file.write_text(
            json.dumps({"revision": 1, "jobs": [{"id": f"j{i}"} for i in range(20)]}),
            encoding="utf-8",
        )
        with mock.patch.object(srv, "JOBS_FILE", jobs_file), mock.patch.object(
            srv, "JOBS_LOCK_FILE", lock_file
        ), mock.patch.object(srv, "backup_jobs_file"), mock.patch.object(
            srv, "_jl_use_jobs_db", return_value=False
        ):
            try:
                srv.write_jobs({"revision": 1, "jobs": []})
            except srv.JobsWriteRefused:
                pass
            else:
                raise AssertionError("expected JobsWriteRefused for empty collapse")
            # Intentional purge still allowed.
            srv.write_jobs({"revision": 1, "jobs": []}, allow_purge=True)
        assert json.loads(jobs_file.read_text())["jobs"] == []


def test_app_js_start_failure_forces_poll_resync():
    source = (Path(__file__).resolve().parent / "static" / "app.js").read_text(encoding="utf-8")
    assert "function invalidateJobsListCache()" in source
    assert "lastJobsJSON = null" in source
    assert "lastJobsRevision = null" in source
    assert "lastJobsEtag = null" in source
    # Failed Start / empty-deleted must invalidate before poll (avoid sticky 304).
    assert "invalidateJobsListCache(); // force poll to drop optimistic status" in source
    # 304 with a forced refresh must refetch a body, not keep optimistic local jobs.
    assert "if (lastJobsJSON == null)" in source
    assert "/api/jobs" in source


def test_jobs_get_returns_304_for_matching_etag():
    srv = _load_server()
    handler = srv.Handler.__new__(srv.Handler)
    handler.client_address = ("127.0.0.1", 9)
    handler.headers = {**(getattr(handler, "headers", None) or {}), "Host": "127.0.0.1:8787"}
    handler.request_version = "HTTP/1.1"
    handler.path = "/api/jobs"
    handler.headers = {"Host": "127.0.0.1:8787", "If-None-Match": '"abc-2"'}
    with mock.patch.object(
        srv, "_cached_jobs_list_response", return_value=(b'{"jobs":[]}', '"abc-2"')
    ), mock.patch.object(handler, "_send_json") as send:
        handler.do_GET()
    send.assert_called_once_with(
        status=304,
        headers={
            "ETag": '"abc-2"',
            "Cache-Control": "private, max-age=0, must-revalidate",
            "Vary": "Accept-Encoding, Cookie",
        },
        body_bytes=b"",
    )


def test_jobs_head_matches_get_without_body():
    """HEAD /api/jobs must not 404 — probes expect the same resource as GET."""
    srv = _load_server()
    handler = srv.Handler.__new__(srv.Handler)
    handler.client_address = ("127.0.0.1", 9)
    handler.headers = {"Host": "127.0.0.1:8787"}
    handler.request_version = "HTTP/1.1"
    handler.path = "/api/jobs"
    body = b'{"jobs":[],"fill_hold_active":false}'
    etag = '"deadbeef-9-0"'
    sent = {}

    def _capture_response(code):
        sent["code"] = code

    def _capture_header(name, value):
        sent.setdefault("headers", {})[name] = value

    def _end():
        sent["ended"] = True

    handler.send_response = _capture_response  # type: ignore[method-assign]
    handler.send_header = _capture_header  # type: ignore[method-assign]
    handler.end_headers = _end  # type: ignore[method-assign]
    with mock.patch.object(
        srv, "_cached_jobs_list_response", return_value=(body, etag)
    ):
        handler.do_HEAD()
    assert sent.get("code") == 200
    assert sent.get("ended") is True
    assert sent["headers"]["Content-Type"] == "application/json"
    assert sent["headers"]["Content-Length"] == str(len(body))
    assert sent["headers"]["ETag"] == etag
    assert "wfile" not in sent  # HEAD must not write a body


def test_stats_route_exists_alongside_jobs_etag():
    srv = _load_server()
    src = _src()
    assert 'parts == ["api", "stats"]' in src
    assert 'parts == ["api", "jobs"]' in src
    assert 'If-None-Match' in src
    assert 'aggregate_stats' in src
    # Classic redirects must remain (http_static.py).
    assert '"classic.html"' in src
    assert "send_response(302)" in src


def test_jobs_list_stamp_only_never_reads_jd_full():
    """Contract: GET /api/jobs / slim_job_for_list must not touch jd_full."""
    srv = _load_server()
    src = _src()
    # Hot-path slim + cache must delegate to jobs_list (single source of truth).
    assert "return _slim_job_for_list_impl(" in src
    assert "_cached_jobs_list_response_impl(" in src
    assert "_invalidate_jobs_list_cache_impl(" in src
    assert "load_raw_job_description" not in (
        src[src.index("def slim_job_for_list") : src.index("def sync_job_resume_on_disk")]
    )
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        jobs_file = root / "jobs.json"
        resumes = root / "resumes"
        job_dir = resumes / "legacy-row"
        job_dir.mkdir(parents=True)
        (job_dir / "jd_full.txt").write_text(
            "Compensation: $200,000. Remote. 5+ years.\n", encoding="utf-8"
        )
        data = {
            "revision": 1,
            "jobs": [
                {
                    "id": "legacy-row",
                    "title": "Dummy",
                    "job_description": "short preview",
                    # Missing stamp keys — must still skip jd_full.
                }
            ],
        }
        jobs_file.write_text(json.dumps(data), encoding="utf-8")
        srv._invalidate_jobs_list_cache()
        with mock.patch.object(srv, "JOBS_FILE", jobs_file), mock.patch.object(
            srv, "RESUMES_DIR", resumes
        ), mock.patch.object(srv, "_jl_use_jobs_db", return_value=False), mock.patch.object(
            srv, "read_jobs", return_value=data
        ), mock.patch.object(
            srv, "_fill_hold_browser_active", return_value=False
        ), mock.patch.object(
            srv, "load_raw_job_description", side_effect=AssertionError("jd_full")
        ):
            body, etag = srv._cached_jobs_list_response()
    payload = json.loads(body.decode())
    assert len(payload["jobs"]) == 1
    assert payload["jobs"][0].get("salary_min") is None
    assert etag.startswith('"')


def test_jobs_list_contract_documented_in_source():
    src = _src()
    assert "stamp-only" in src.lower() or "Stamp-only" in src
    assert "never opens resumes/<id>/jd_full.txt" in src


def test_send_json_gzips_large_bodies_when_accepted():
    """Phone/Tailscale polls need gzip so ~7MB stamp lists stay under abort timeouts."""
    srv = _load_server()
    handler = srv.Handler.__new__(srv.Handler)
    body = b'{"jobs":[' + (b'{"id":"x"},' * 400) + b']}'
    assert len(body) >= 2048
    sent = {"headers": {}}

    def _capture_response(code):
        sent["code"] = code

    def _capture_header(name, value):
        sent["headers"][name] = value

    def _end():
        sent["ended"] = True

    written = []

    class _W:
        def write(self, data):
            written.append(data)

    handler.headers = {"Accept-Encoding": "gzip, deflate"}
    handler.send_response = _capture_response  # type: ignore[method-assign]
    handler.send_header = _capture_header  # type: ignore[method-assign]
    handler.end_headers = _end  # type: ignore[method-assign]
    handler.wfile = _W()  # type: ignore[attr-defined]
    handler._flush_session_cookie_header = lambda: None  # type: ignore[method-assign]
    with mock.patch.object(srv, "_origin_allowed", return_value=True):
        handler._send_json(body_bytes=body)
    assert sent.get("code") == 200
    assert sent["headers"].get("Content-Encoding") == "gzip"
    assert sent["headers"].get("Vary") == "Accept-Encoding"
    assert int(sent["headers"]["Content-Length"]) < len(body)
    assert written and written[0][:2] == b"\x1f\x8b"


def _head_capture(handler):
    sent = {"headers": {}}

    def _capture_response(code):
        sent["code"] = code

    def _capture_header(name, value):
        sent["headers"][name] = value

    def _end():
        sent["ended"] = True

    written = []

    class _W:
        def write(self, data):
            written.append(data)

    handler.send_response = _capture_response  # type: ignore[method-assign]
    handler.send_header = _capture_header  # type: ignore[method-assign]
    handler.end_headers = _end  # type: ignore[method-assign]
    handler.wfile = _W()  # type: ignore[attr-defined]
    sent["written"] = written
    return sent


def test_head_build_returns_200_without_body():
    """curl -I /api/build must not 404 — probes expect the same resource as GET."""
    srv = _load_server()
    handler = srv.Handler.__new__(srv.Handler)
    handler.client_address = ("127.0.0.1", 9)
    handler.headers = {"Host": "127.0.0.1:8787"}
    handler.request_version = "HTTP/1.1"
    handler.path = "/api/build"
    handler.command = "HEAD"
    sent = _head_capture(handler)
    handler.do_HEAD()
    assert sent.get("code") == 200
    assert sent.get("ended") is True
    assert sent["headers"]["Content-Type"] == "application/json"
    assert int(sent["headers"]["Content-Length"]) > 0
    assert sent["written"] == []


def test_head_health_returns_200_without_body():
    """curl -I /api/health must not 404."""
    srv = _load_server()
    handler = srv.Handler.__new__(srv.Handler)
    handler.client_address = ("127.0.0.1", 9)
    handler.headers = {"Host": "127.0.0.1:8787"}
    handler.request_version = "HTTP/1.1"
    handler.path = "/api/health"
    handler.command = "HEAD"
    sent = _head_capture(handler)
    handler.do_HEAD()
    assert sent.get("code") == 200
    assert sent.get("ended") is True
    assert sent["headers"]["Content-Type"] == "application/json"
    assert int(sent["headers"]["Content-Length"]) > 0
    assert sent["written"] == []


def test_parse_jobs_list_query_pages_and_since_rev():
    import jobs_list as jl

    empty = jl.parse_jobs_list_query({})
    assert empty.limit is None
    assert empty.offset == 0
    assert empty.since_rev is None
    assert empty.queue is None
    assert empty.filters == {}

    paged = jl.parse_jobs_list_query(
        {"limit": ["50"], "offset": ["100"], "since_rev": ["9"], "queue": ["applied"]}
    )
    assert paged.limit == 50
    assert paged.offset == 100
    assert paged.since_rev == 9
    assert paged.queue == "applied"
    assert paged.filters == {}

    clamped = jl.parse_jobs_list_query({"limit": ["99999"], "offset": ["-3"]})
    assert clamped.limit == jl.MAX_PAGE_SIZE
    assert clamped.offset == 0


def test_jobs_list_response_pages_without_slimming_unused_rows():
    import jobs_list as jl

    slimmed = []

    def _slim(job):
        slimmed.append(job["id"])
        return {"id": job["id"]}

    data = {
        "revision": 4,
        "jobs": [{"id": f"j{i}", "status": "discovered"} for i in range(10)],
    }
    payload = jl.jobs_list_response(
        data, fill_hold=False, slim=_slim, limit=3, offset=3
    )
    assert [j["id"] for j in payload["jobs"]] == ["j3", "j4", "j5"]
    assert slimmed == ["j3", "j4", "j5"]
    assert payload["total"] == 10
    assert payload["limit"] == 3
    assert payload["offset"] == 3
    assert payload["has_more"] is True
    assert payload["revision"] == 4
    last = jl.jobs_list_response(
        data, fill_hold=False, slim=_slim, limit=3, offset=9
    )
    assert last["has_more"] is False
    assert [j["id"] for j in last["jobs"]] == ["j9"]


def test_jobs_list_pages_live_rows_before_deleted():
    import jobs_list as jl

    data = {
        "revision": 1,
        "jobs": [
            {"id": "gone", "status": "deleted"},
            {"id": "live", "status": "discovered"},
            {"id": "skip", "status": "skipped_irrelevant"},
            {"id": "ready", "status": "ready_for_review"},
        ],
    }
    payload = jl.jobs_list_response(
        data,
        fill_hold=False,
        slim=lambda j: {"id": j["id"], "status": j["status"]},
        limit=2,
        offset=0,
    )
    assert [j["id"] for j in payload["jobs"]] == ["live", "ready"]
    assert payload["has_more"] is True
    nest = jl.jobs_list_response(
        data,
        fill_hold=False,
        slim=lambda j: {"id": j["id"]},
        limit=2,
        offset=2,
    )
    assert [j["id"] for j in nest["jobs"]] == ["gone", "skip"]


def test_jobs_list_queue_pages_and_full_counts():
    """Per-tab pages stay small; sidebar counts come from the full store."""
    import jobs_list as jl

    jobs = [{"id": f"o{i}", "status": "discovered"} for i in range(450)]
    jobs.extend(
        [
            {"id": "a1", "status": "applied"},
            {"id": "a2", "status": "applied"},
            {"id": "r1", "status": "ready_for_review"},
            {"id": "gone", "status": "deleted"},
        ]
    )
    data = {"revision": 7, "jobs": jobs}
    slim = lambda j: {"id": j["id"], "status": j["status"]}
    open_page = jl.jobs_list_response(
        data, fill_hold=False, slim=slim, limit=80, offset=0, queue="open"
    )
    assert len(open_page["jobs"]) == 80
    assert all(j["status"] == "discovered" for j in open_page["jobs"])
    assert open_page["has_more"] is True
    assert open_page["total"] == 450
    assert open_page["counts"]["open"] == 450
    assert open_page["counts"]["applied"] == 2
    assert open_page["counts"]["ready"] == 1
    assert open_page["counts"]["deleted"] == 1

    applied = jl.jobs_list_response(
        data, fill_hold=False, slim=slim, limit=80, offset=0, queue="applied"
    )
    assert [j["id"] for j in applied["jobs"]] == ["a1", "a2"]
    assert applied["has_more"] is False
    assert applied["total"] == 2
    assert applied["counts"]["applied"] == 2
    assert applied["counts"]["open"] == 450

    ready = jl.jobs_list_response(
        data, fill_hold=False, slim=slim, limit=80, offset=0, queue="ready"
    )
    assert [j["id"] for j in ready["jobs"]] == ["r1"]
    assert ready["counts"]["ready"] == 1


def test_jobs_list_open_total_excludes_needs_url_stubs():
    """Open paged total must match counts.open (URL-bearing), not open+stubs."""
    import jobs_list as jl

    jobs = [
        {"id": "o1", "status": "discovered", "apply_url": "https://example.com/a"},
        {"id": "o2", "status": "discovered", "job_url": "https://example.com/b"},
        {"id": "stub", "status": "discovered", "needs_url": True, "source": "recovered"},
        {"id": "a1", "status": "applied"},
    ]
    data = {"revision": 1, "jobs": jobs}
    slim = lambda j: {"id": j["id"], "status": j["status"]}
    open_page = jl.jobs_list_response(
        data, fill_hold=False, slim=slim, limit=80, offset=0, queue="open"
    )
    assert open_page["counts"]["open"] == 2
    assert open_page["total"] == 2
    assert [j["id"] for j in open_page["jobs"]] == ["o1", "o2"]
    assert open_page["has_more"] is False


def test_jobs_list_filtered_total_stable_vs_page_size():
    """FILTERS chip total must be store-wide match count, not page size."""
    import jobs_list as jl

    jobs = []
    for i in range(120):
        mode = "remote" if i < 40 else ("hybrid" if i < 70 else "onsite")
        jobs.append(
            {
                "id": f"j{i}",
                "status": "discovered",
                "apply_url": f"https://example.com/{i}",
                "work_mode": mode,
                "region": "us",
            }
        )
    data = {"revision": 3, "jobs": jobs}
    slim = lambda j: {"id": j["id"], "work_mode": j["work_mode"]}
    page0 = jl.jobs_list_response(
        data,
        fill_hold=False,
        slim=slim,
        limit=10,
        offset=0,
        queue="open",
        filters={"mode": "remote", "region": "us"},
    )
    page1 = jl.jobs_list_response(
        data,
        fill_hold=False,
        slim=slim,
        limit=10,
        offset=10,
        queue="open",
        filters={"mode": "remote", "region": "us"},
    )
    open_all = jl.jobs_list_response(
        data, fill_hold=False, slim=slim, limit=10, offset=0, queue="open"
    )
    assert open_all["total"] == 120
    assert open_all["counts"]["open"] == 120
    assert page0["total"] == 40
    assert page1["total"] == 40, "total must not change with offset/page"
    assert page0["total"] < open_all["total"]
    assert len(page0["jobs"]) == 10
    assert all(j["work_mode"] == "remote" for j in page0["jobs"])
    assert page0["filters"]["mode"] == "remote"


def test_parse_jobs_list_query_includes_mode_filter():
    import jobs_list as jl

    q = jl.parse_jobs_list_query(
        {
            "limit": ["80"],
            "offset": ["0"],
            "queue": ["open"],
            "mode": ["remote"],
            "region": ["us"],
            "work_mode": ["hybrid"],  # mode wins when already set
        }
    )
    assert q.queue == "open"
    assert q.filters["mode"] == "remote"
    assert q.filters["region"] == "us"
    assert "work_mode" not in q.filters


def test_jobs_list_unpaged_returns_all_stamps():
    import jobs_list as jl

    data = {
        "revision": 1,
        "jobs": [
            {"id": "o1", "status": "discovered"},
            {"id": "a1", "status": "applied"},
            {"id": "gone", "status": "deleted"},
        ],
    }
    payload = jl.jobs_list_response(
        data,
        fill_hold=False,
        slim=lambda j: {"id": j["id"], "status": j["status"]},
    )
    assert [j["id"] for j in payload["jobs"]] == ["o1", "a1", "gone"]
    assert "has_more" not in payload
    assert payload["counts"]["applied"] == 1
    assert payload["counts"]["open"] == 1


def test_jobs_list_cache_does_not_store_unbounded_full_body():
    import jobs_list as jl

    jobs = [{"id": f"j{i}", "status": "discovered"} for i in range(80)]
    data = {"revision": 8, "jobs": jobs}

    def _build(payload, hold):
        # Force a body larger than the in-memory cap.
        return {
            "jobs": payload["jobs"],
            "pad": "x" * (jl.MAX_CACHED_BODY_BYTES + 64),
            "fill_hold_active": hold,
        }

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(data), encoding="utf-8")
        cache = {
            "mtime": None,
            "revision": None,
            "body_bytes": None,
            "etag": None,
            "fill_hold": None,
        }
        body, etag = jl.cached_jobs_list_response(
            jobs_file=jobs_file,
            read_jobs=lambda: data,
            fill_hold_active=lambda: False,
            build_response=_build,
            cache=cache,
        )
        assert len(body) > jl.MAX_CACHED_BODY_BYTES
        assert etag.startswith('"')
        assert cache.get("body_bytes") is None


def test_jobs_list_cache_pages_are_capped_and_reused():
    import jobs_list as jl

    reads = {"n": 0}
    data = {
        "revision": 3,
        "jobs": [{"id": f"j{i}"} for i in range(20)],
    }

    def _read():
        reads["n"] += 1
        return data

    def _build(payload, hold):
        return jl.jobs_list_response(payload, fill_hold=hold, limit=2, offset=0)

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text("{}", encoding="utf-8")
        cache: dict = {
            "mtime": None,
            "revision": None,
            "body_bytes": None,
            "etag": None,
            "fill_hold": None,
        }
        first, etag1 = jl.cached_jobs_list_response(
            jobs_file=jobs_file,
            read_jobs=_read,
            fill_hold_active=lambda: False,
            build_response=_build,
            cache=cache,
            get_revision=lambda: 3,
            limit=2,
            offset=0,
        )
        second, etag2 = jl.cached_jobs_list_response(
            jobs_file=jobs_file,
            read_jobs=_read,
            fill_hold_active=lambda: False,
            build_response=_build,
            cache=cache,
            get_revision=lambda: 3,
            limit=2,
            offset=0,
        )
        assert first == second
        assert etag1 == etag2
        assert reads["n"] == 1
        pages = cache.get("pages") or {}
        assert len(pages) <= jl.MAX_CACHED_PAGES
        # Evict: fill more distinct pages than the cap.
        for off in range(0, (jl.MAX_CACHED_PAGES + 2) * 2, 2):
            jl.cached_jobs_list_response(
                jobs_file=jobs_file,
                read_jobs=_read,
                fill_hold_active=lambda: False,
                build_response=lambda payload, hold, _off=off: jl.jobs_list_response(
                    payload, fill_hold=hold, limit=2, offset=_off
                ),
                cache=cache,
                get_revision=lambda: 3,
                limit=2,
                offset=off,
            )
        assert len(cache.get("pages") or {}) <= jl.MAX_CACHED_PAGES


def test_jobs_list_cache_hit_skips_fill_hold():
    """Warm list GETs must not call fill_hold_active (no CIM herd)."""
    import jobs_list as jl

    holds = {"n": 0}

    def _hold():
        holds["n"] += 1
        raise AssertionError("fill_hold_active must not run on cache hit")

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.db"
        jobs_file.write_text("{}", encoding="utf-8")
        cache: dict = {
            "mtime": None,
            "revision": 12,
            "body_bytes": b'{"jobs":[],"fill_hold_active":false}',
            "etag": '"abc-c-0"',
            "fill_hold": False,
        }
        jl.cached_jobs_list_response(
            jobs_file=jobs_file,
            read_jobs=lambda: (_ for _ in ()).throw(AssertionError("read")),
            fill_hold_active=_hold,
            build_response=lambda data, fh: data,
            cache=cache,
            get_revision=lambda: 12,
        )
    assert holds["n"] == 0


def test_jobs_list_since_rev_skips_fill_hold_and_read():
    """since_rev unchanged must not pay CIM or hydrate the store."""
    import jobs_list as jl

    holds = {"n": 0}
    reads = {"n": 0}

    def _hold():
        holds["n"] += 1
        return True

    def _read():
        reads["n"] += 1
        return {"revision": 12, "jobs": [{"id": "a"}]}

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.db"
        jobs_file.write_text("{}", encoding="utf-8")
        body, _etag = jl.cached_jobs_list_response(
            jobs_file=jobs_file,
            read_jobs=_read,
            fill_hold_active=_hold,
            build_response=lambda data, fh: {"jobs": data["jobs"], "fill_hold_active": fh},
            cache={
                "mtime": None,
                "revision": 12,
                "body_bytes": None,
                "etag": None,
                "fill_hold": False,
            },
            get_revision=lambda: 12,
            limit=5,
            offset=0,
            since_rev=12,
        )
    payload = json.loads(body.decode())
    assert payload.get("unchanged") is True
    assert holds["n"] == 0
    assert reads["n"] == 0


def test_jobs_list_revision_miss_reuses_cached_fill_hold():
    """Poll writes bump revision; list GETs must not CIM-herd on that miss."""
    import jobs_list as jl

    holds = {"n": 0}
    reads = {"n": 0}

    def _hold():
        holds["n"] += 1
        return True

    def _read():
        reads["n"] += 1
        return {
            "revision": 13,
            "jobs": [{"id": "d1", "status": "deleted", "deleted_reason": "user"}],
            "counts": {
                "open": 0,
                "ready": 0,
                "stuck": 0,
                "progress": 0,
                "applied": 0,
                "deleted": 1,
            },
            "deleted_reason_counts": {"user": 1},
            "page_already_sliced": True,
            "page_total": 1,
        }

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.db"
        jobs_file.write_text("{}", encoding="utf-8")
        body, _etag = jl.cached_jobs_list_response(
            jobs_file=jobs_file,
            read_jobs=_read,
            fill_hold_active=_hold,
            build_response=lambda data, fh: jl.jobs_list_response(
                data, fill_hold=fh, limit=80, offset=0, queue="deleted"
            ),
            cache={
                "mtime": None,
                "revision": 12,
                "body_bytes": None,
                "etag": None,
                "fill_hold": False,
            },
            get_revision=lambda: 13,
            limit=80,
            offset=0,
            queue="deleted",
        )
    payload = json.loads(body.decode())
    assert holds["n"] == 0
    assert reads["n"] == 1
    assert len(payload["jobs"]) == 1
    assert payload["deleted_reason_counts"]["user"] == 1
    assert payload["counts"]["deleted"] == 1
    assert payload.get("fill_hold_active") is False


def test_jobs_list_since_rev_skips_read_when_unchanged():
    import jobs_list as jl

    reads = {"n": 0}

    def _read():
        reads["n"] += 1
        return {"revision": 12, "jobs": [{"id": "a"}]}

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.db"
        jobs_file.write_text("{}", encoding="utf-8")
        body, _etag = jl.cached_jobs_list_response(
            jobs_file=jobs_file,
            read_jobs=_read,
            fill_hold_active=lambda: False,
            build_response=lambda data, fh: {"jobs": data["jobs"], "fill_hold_active": fh},
            cache={
                "mtime": None,
                "revision": None,
                "body_bytes": None,
                "etag": None,
                "fill_hold": None,
            },
            get_revision=lambda: 12,
            limit=5,
            offset=0,
            since_rev=12,
        )
    payload = json.loads(body.decode())
    assert payload.get("unchanged") is True
    assert payload.get("jobs") == []
    assert payload.get("revision") == 12
    assert reads["n"] == 0


def test_jobs_get_passes_page_query_to_cache():
    srv = _load_server()
    handler = srv.Handler.__new__(srv.Handler)
    handler.client_address = ("127.0.0.1", 9)
    handler.headers = {"Host": "127.0.0.1:8787"}
    handler.request_version = "HTTP/1.1"
    handler.path = "/api/jobs?limit=50&offset=100&since_rev=9&queue=applied"
    with mock.patch.object(
        srv, "_cached_jobs_list_response", return_value=(b'{"jobs":[]}', '"abc"')
    ) as cached, mock.patch.object(handler, "_send_json"), mock.patch.object(
        handler, "_reject_if_unauthenticated", return_value=False
    ):
        handler.do_GET()
    cached.assert_called_once()
    kwargs = cached.call_args.kwargs
    assert kwargs.get("limit") == 50
    assert kwargs.get("offset") == 100
    assert kwargs.get("since_rev") == 9
    assert kwargs.get("queue") == "applied"


def test_jobs_list_prewarm_is_first_page_only():
    src = _src()
    fn = src.split("def _prewarm_jobs_list_cache", 1)[1].split("\ndef main(", 1)[0]
    assert "limit=" in fn
    assert "DEFAULT_PAGE_SIZE" in src or "limit=" in fn


def test_main_does_not_boot_jobs_list_prewarm():
    src = (HERE / "server.py").read_text(encoding="utf-8")
    main = src.split("def main(", 1)[1]
    assert "target=_prewarm_jobs_list_cache" not in main
    assert "jobs-list-prewarm" not in main


def test_reconcile_and_notify_are_status_scoped():
    src = (HERE / "server.py").read_text(encoding="utf-8")
    recon = src.split("def reconcile_loop", 1)[1].split("\ndef ", 1)[0]
    notify = src.split("def notify_stuck_jobs_loop", 1)[1].split("\ndef ", 1)[0]
    assert "_jobs_for_statuses" in recon
    assert "data = read_jobs()" not in recon
    assert "_jobs_for_statuses" in notify
    assert "data = read_jobs()" not in notify
    store = (HERE / "jobs_store.py").read_text(encoding="utf-8")
    helper = store.split("def _jobs_for_statuses", 1)[1].split("\ndef ", 1)[0]
    assert "list_stamps" in helper
    assert "load_all_as_dict" not in helper
    assert "export_jobs" not in helper


def test_jobs_export_is_lazy_on_server():
    src = (HERE / "server.py").read_text(encoding="utf-8")
    head = src.split("def filter_jobs_for_export", 1)[0]
    assert "from jobs_export import" not in head
    assert "from jobs_export import filter_jobs_for_export as _impl" in src


def test_app_js_poll_consumes_paged_jobs_api():
    source = (Path(__file__).resolve().parent / "static" / "app.js").read_text(
        encoding="utf-8"
    )
    poll_fn = source.split("async function poll()", 1)[1].split(
        "\n// ------------------------------------------------------------ Main views", 1
    )[0]
    assert "JOBS_PAGE_SIZE" in source
    assert "limit=" in poll_fn or "jobsListUrl" in poll_fn
    assert "has_more" in poll_fn or "has_more" in source
    assert "unchanged" in poll_fn
    assert "isDashboardVisible" in source
    assert "listVirtualWindow" in source
    assert "queue" in poll_fn or "jobsListUrl" in poll_fn
    size_line = next(
        line for line in source.splitlines() if "const JOBS_PAGE_SIZE" in line
    )
    size = int(size_line.split("=")[1].strip().rstrip(";"))
    assert 50 <= size <= 100
    assert "jobsListCounts" in source
    assert "jobsListCounts[bucket]" in source
    assert "jobsListTotal" in source
    assert "function listFilterMatchTotal" in source
    chrome_fn = source.split("function updateFiltersChrome(", 1)[1].split(
        "\nfunction ", 1
    )[0]
    assert "listFilterMatchTotal" in chrome_fn
    assert "visibleJobs().length" not in chrome_fn
    assert "!familyFiltered && jobsListCounts" not in source
    assert 'q.set("queue"' in source or "q.set('queue'" in source
    assert "fetchRemainingJobPages" not in source


def test_stamp_list_post_build_runs_on_miss_not_hit():
    """Stamp-only miss may drop stray snapshots; cache hits must not."""
    srv = _load_server()
    stamps = [{"id": "o1", "status": "discovered", "title": "A"}]
    counts = {
        "open": 1,
        "ready": 0,
        "stuck": 0,
        "progress": 0,
        "applied": 0,
        "deleted": 0,
    }
    drop_calls: list[bool] = []

    def _drop(*, collect: bool = True) -> None:
        drop_calls.append(bool(collect))

    srv._stamp_queue_counts_kicked = True
    srv._stamp_queue_counts_memo = dict(counts)
    srv._stamp_queue_counts_generation = 3
    srv._invalidate_jobs_list_cache()
    with tempfile.TemporaryDirectory() as td:
        stamp_path = Path(td) / "jobs.db"
        stamp_path.write_bytes(b"x")
        with mock.patch.object(srv, "_jl_use_jobs_db", return_value=True), mock.patch.object(
            srv._jobs_db_mod,
            "load_all_as_dict",
            side_effect=AssertionError("full hydrate"),
        ), mock.patch.object(srv._jobs_db_mod, "get_revision", return_value=11), mock.patch.object(
            srv._jobs_db_mod, "count_jobs_by_queue", return_value=counts
        ), mock.patch.object(
            srv._jobs_db_mod, "list_stamps", return_value=stamps
        ), mock.patch.object(
            srv, "_fill_hold_browser_active", return_value=False
        ), mock.patch.object(
            srv, "jobs_cache_stamp_path", return_value=stamp_path
        ), mock.patch.object(srv, "_drop_jobs_snapshot", side_effect=_drop):
            srv._cached_jobs_list_response(limit=10, offset=0, queue="open")
            assert drop_calls == [True]
            drop_calls.clear()
            srv._cached_jobs_list_response(limit=10, offset=0, queue="open")
            assert drop_calls == []


def test_stamp_list_miss_does_not_load_all_as_dict():
    """Cache-miss /api/jobs must use list_stamps + SQL counts, not 19k hydrate."""
    srv = _load_server()
    stamps = [
        {"id": "o1", "status": "discovered", "title": "A"},
        {"id": "o2", "status": "discovered", "title": "B"},
    ]
    counts = {
        "open": 2,
        "ready": 0,
        "stuck": 0,
        "progress": 0,
        "applied": 0,
        "deleted": 0,
    }
    srv._invalidate_jobs_list_cache()
    with tempfile.TemporaryDirectory() as td:
        stamp_path = Path(td) / "jobs.db"
        stamp_path.write_bytes(b"x")
        with mock.patch.object(srv, "_jl_use_jobs_db", return_value=True), mock.patch.object(
            srv._jobs_db_mod, "load_all_as_dict", side_effect=AssertionError("full hydrate")
        ), mock.patch.object(
            srv._jobs_db_mod, "get_revision", return_value=9
        ), mock.patch.object(
            srv._jobs_db_mod, "count_jobs_by_queue", return_value=counts
        ), mock.patch.object(
            srv._jobs_db_mod, "count_deleted_reasons", return_value={}, create=True
        ), mock.patch.object(
            srv._jobs_db_mod, "list_stamps", return_value=stamps
        ) as listed, mock.patch.object(
            srv._jobs_db_mod, "count_stamps", return_value=2
        ), mock.patch.object(
            srv, "_fill_hold_browser_active", return_value=False
        ), mock.patch.object(
            srv, "jobs_cache_stamp_path", return_value=stamp_path
        ):
            body, _etag = srv._cached_jobs_list_response(
                limit=50, offset=0, queue="open"
            )
    payload = json.loads(body.decode())
    assert [j["id"] for j in payload["jobs"]] == ["o1", "o2"]
    assert "open" in payload["counts"]
    assert payload.get("total") == 2
    assert listed.called
    kwargs = listed.call_args.kwargs
    assert kwargs.get("readonly") is True
    assert kwargs.get("fast") is True
    assert kwargs.get("queue") == "open"
    assert kwargs.get("limit") == 50
    assert kwargs.get("chips_only") is True


def test_stamp_counts_refresh_replaces_zero_cache():
    """A quiet revision must not keep the zeros cached before SQL counts return."""
    srv = _load_server()
    stamps = [
        {"id": "o1", "status": "discovered", "title": "A"},
        {"id": "o2", "status": "discovered", "title": "B"},
    ]
    counts = {
        "open": 10634,
        "ready": 0,
        "stuck": 0,
        "progress": 0,
        "applied": 57,
        "deleted": 24986,
    }
    srv._stamp_queue_counts_kicked = False
    srv._stamp_queue_counts_memo = None
    srv._stamp_queue_counts_generation = 0
    srv._invalidate_jobs_list_cache()
    held: list = []

    class _HoldThread:
        def __init__(self, target=None, args=(), kwargs=None, *, daemon=None, name=None):
            self._target = target
            self._name = name

        def start(self):
            held.append(self)

    with tempfile.TemporaryDirectory() as td:
        stamp_path = Path(td) / "jobs.db"
        stamp_path.write_bytes(b"x")
        with mock.patch.object(srv, "_jl_use_jobs_db", return_value=True), mock.patch.object(
            srv._jobs_db_mod, "load_all_as_dict", side_effect=AssertionError("full hydrate")
        ), mock.patch.object(
            srv._jobs_db_mod, "get_revision", return_value=2446
        ), mock.patch.object(
            srv._jobs_db_mod, "count_jobs_by_queue", return_value=counts
        ), mock.patch.object(
            srv._jobs_db_mod, "list_stamps", return_value=stamps
        ) as listed, mock.patch.object(
            srv, "_fill_hold_browser_active", return_value=False
        ), mock.patch.object(
            srv, "jobs_cache_stamp_path", return_value=stamp_path
        ), mock.patch.object(srv.threading, "Thread", _HoldThread):
            body1, _etag = srv._cached_jobs_list_response(
                limit=2, offset=0, queue="open"
            )
            first = json.loads(body1.decode())
            assert first["counts"]["open"] == 10634
            assert first["counts"]["applied"] == 57
            assert first["total"] == 10634
            refresh = [item for item in held if item._name == "stamp-queue-counts"]
            assert len(refresh) == 1
            refresh[0]._target()
            body2, _etag = srv._cached_jobs_list_response(
                limit=2, offset=0, queue="open"
            )
            second = json.loads(body2.decode())
            assert second["counts"]["open"] == 10634
            assert second["total"] == 10634
            calls_after_refresh = listed.call_count
            body3, _etag = srv._cached_jobs_list_response(
                limit=2, offset=0, queue="open"
            )
            third = json.loads(body3.decode())
            assert third["counts"]["open"] == 10634
            assert listed.call_count == calls_after_refresh


def test_jobs_list_miss_does_not_process_scan_or_whole_store_stamp():
    """First Open page-1 must not CIM, stamp jd_incomplete, or hydrate 19k."""
    srv = _load_server()
    stamps = [{"id": "o1", "status": "discovered", "title": "A"}]
    counts = {
        "open": 1,
        "ready": 0,
        "stuck": 0,
        "progress": 0,
        "applied": 0,
        "deleted": 0,
    }
    srv._invalidate_jobs_list_cache()
    with tempfile.TemporaryDirectory() as td:
        stamp_path = Path(td) / "jobs.db"
        stamp_path.write_bytes(b"x")
        with mock.patch.object(srv, "_jl_use_jobs_db", return_value=True), mock.patch.object(
            srv._jobs_db_mod, "load_all_as_dict", side_effect=AssertionError("full hydrate")
        ), mock.patch.object(
            srv._jobs_db_mod, "get_revision", return_value=4
        ), mock.patch.object(
            srv._jobs_db_mod, "count_jobs_by_queue", return_value=counts
        ), mock.patch.object(
            srv._jobs_db_mod, "count_deleted_reasons", return_value={}, create=True
        ), mock.patch.object(
            srv._jobs_db_mod, "list_stamps", return_value=stamps
        ), mock.patch.object(
            srv._jobs_db_mod, "count_stamps", return_value=1
        ), mock.patch.object(
            srv, "_fill_hold_browser_active", side_effect=AssertionError("CIM/process scan")
        ), mock.patch.object(
            srv, "_stamp_jd_incomplete_into_jobs", side_effect=AssertionError("whole-store stamp")
        ), mock.patch.object(
            srv, "jobs_cache_stamp_path", return_value=stamp_path
        ):
            body, _etag = srv._cached_jobs_list_response(
                limit=80, offset=0, queue="open"
            )
    payload = json.loads(body.decode())
    assert payload["jobs"][0]["id"] == "o1"


def test_remember_snapshot_does_not_pin_large_stores():
    """Prod-sized hydrates must not stick in _jobs_snapshot (Discover RMW residual)."""
    srv = _load_server()
    big = {"revision": 3, "jobs": [{"id": f"j{i}", "status": "discovered"} for i in range(300)]}
    small = {"revision": 4, "jobs": [{"id": "a", "status": "discovered"}]}
    with mock.patch.object(srv, "jobs_cache_stamp_path") as stamp:
        stamp.return_value.stat.return_value.st_mtime_ns = 111
        srv._remember_read_jobs_snapshot(big)
        with srv._jobs_snapshot_lock:
            assert srv._jobs_snapshot["data"] is None
            assert srv._jobs_snapshot["revision"] == 3
        srv._remember_read_jobs_snapshot(small)
        with srv._jobs_snapshot_lock:
            assert srv._jobs_snapshot["data"] is small
            assert srv._jobs_snapshot["revision"] == 4
        srv._drop_jobs_snapshot(collect=False)


def test_discovery_streaming_uses_single_job_rmw():
    src = (HERE / "discovery_streaming.py").read_text(encoding="utf-8")
    assert "locked_job_for_write" in src
    # Per-job tag/prune/backfill must not call full-store RMW.
    for step in ("_step_backfill", "_step_tag", "_step_prune"):
        body = src.split(f"def {step}", 1)[1].split("\n    def ", 1)[0]
        assert "locked_jobs_for_write" not in body
        assert "locked_job_for_write" in body


def test_jobs_list_fails_fast_when_slow_slots_full():
    """Reload storm must 503 instead of queueing another stamp build."""
    import jobs_list as jl

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text('{"revision":1,"jobs":[]}', encoding="utf-8")
        cache: dict = {
            "mtime": None,
            "revision": None,
            "body_bytes": None,
            "etag": None,
            "fill_hold": None,
        }
        reads = {"n": 0}

        def _read():
            reads["n"] += 1
            return {"revision": 1, "jobs": []}

        jl._jobs_list_slow_slots = jl._JOBS_LIST_SLOW_SLOTS
        try:
            raised = False
            try:
                jl.cached_jobs_list_response(
                    jobs_file=jobs_file,
                    read_jobs=_read,
                    fill_hold_active=lambda: False,
                    build_response=lambda data, fh: {"jobs": [], "fill_hold_active": fh},
                    cache=cache,
                )
            except jl.JobsListBusy:
                raised = True
            assert raised
            assert reads["n"] == 0
        finally:
            jl._jobs_list_slow_slots = 0


def test_unchanged_etag_includes_page():
    import jobs_list as jl

    _, e0 = jl._unchanged_list_payload(
        revision=7, fill_hold=False, limit=80, offset=0
    )
    _, e1 = jl._unchanged_list_payload(
        revision=7, fill_hold=False, limit=80, offset=80
    )
    assert e0 != e1


def test_get_jobs_busy_is_503():
    src = (HERE / "http_jobs.py").read_text(encoding="utf-8")
    fn = src.split("def handle_get_jobs", 1)[1].split("\ndef ", 1)[0]
    busy = src.split("def _is_jobs_list_busy", 1)[1].split("\ndef handle_", 1)[0]
    assert "_jobs_list_or_busy" in fn
    assert "_request_client_gone" in fn
    assert "JobsListBusy" in busy
    assert "JobsDbBusy" in busy
    assert "503" in busy


def test_stamp_page_applies_region_filter():
    """Stamp pages must filter before slicing. Unfiltered region queries used
    to return the same Open page and the full queue total for us and india.
    """
    srv = _load_server()
    jobs = []
    for i in range(10):
        region = "us" if i < 6 else "india"
        jobs.append(
            {
                "id": f"j{i}",
                "status": "discovered",
                "region": region,
                "location": "Austin, TX" if region == "us" else "Bengaluru, India",
                "apply_url": "https://example.com/a",
                "created_at": f"2026-01-{i + 1:02d}T00:00:00Z",
            }
        )

    stamp_calls = []

    def list_stamps(**kwargs):
        stamp_calls.append(dict(kwargs))
        off = int(kwargs.get("offset") or 0)
        lim = kwargs.get("limit")
        if lim is None:
            return list(jobs[off:])
        return list(jobs[off : off + int(lim)])

    srv._jobs_db_mod.list_stamps = list_stamps
    srv._jobs_db_mod.count_jobs_by_queue = lambda **_k: {
        "open": 10,
        "ready": 0,
        "stuck": 0,
        "progress": 0,
        "applied": 0,
        "deleted": 0,
    }
    srv._jobs_db_mod.get_revision = lambda **_k: 3
    srv._stamp_queue_counts_memo = {
        "open": 10,
        "ready": 0,
        "stuck": 0,
        "progress": 0,
        "applied": 0,
        "deleted": 0,
    }
    if isinstance(getattr(srv, "_filtered_stamp_memo", None), dict):
        srv._filtered_stamp_memo.clear()
    srv._region_id_memo = {}

    import jobs_list as jl

    by_id = {job["id"]: job for job in jobs}
    key_calls = []

    def load_region_keys(queue):
        assert queue == "open"
        key_calls.append(queue)
        return list(jobs)

    def load_chips_for_ids(ids):
        return [by_id[i] for i in ids if i in by_id]

    with mock.patch.object(jl, "load_region_keys", load_region_keys), mock.patch.object(
        jl, "load_chips_for_ids", load_chips_for_ids
    ):
        india = srv._stamp_jobs_list_page(
            limit=2, offset=0, queue="open", filters={"region": "india"}
        )
        assert india["page_total"] == 4
        assert [j["id"] for j in india["jobs"]] == ["j6", "j7"]
        assert all(j["region"] == "india" for j in india["jobs"])
        assert india["counts"]["open"] == 10

        india_next = srv._stamp_jobs_list_page(
            limit=2, offset=2, queue="open", filters={"region": "india"}
        )
        assert india_next["page_total"] == 4
        assert [j["id"] for j in india_next["jobs"]] == ["j8", "j9"]
        assert len(key_calls) == 1
        assert stamp_calls == []

        us = srv._stamp_jobs_list_page(
            limit=3, offset=0, queue="open", filters={"region": "us"}
        )
        assert us["page_total"] == 6
        assert [j["id"] for j in us["jobs"]] == ["j0", "j1", "j2"]
        assert all(j["region"] == "us" for j in us["jobs"])
        assert len(key_calls) == 2
        assert stamp_calls == []

        raw = srv._stamp_jobs_list_page(
            limit=2, offset=0, queue="open", filters=None
        )
        assert raw["page_total"] == 10
        assert [j["id"] for j in raw["jobs"]] == ["j0", "j1"]
        assert len(stamp_calls) == 1

        srv._stamp_jobs_list_page(
            limit=2,
            offset=0,
            queue="open",
            filters={"region": "us", "mode": "remote"},
        )
        assert len(stamp_calls) == 2

    payload = srv.jobs_list_response(
        india,
        fill_hold=False,
        limit=2,
        offset=0,
        queue="open",
        filters={"region": "india"},
    )
    assert payload["total"] == 4
    assert payload["counts"]["open"] == 10
    assert [j["id"] for j in payload["jobs"]] == ["j6", "j7"]
    assert payload["has_more"] is True


def test_region_stamp_helper_matches_list_filter():
    """Key scan follows production region rules, including unknown stamps.

    Stamped us/india wins. Blank and non-India unknown locations stay on US.
    An India-only board is India unless the row is already stamped.
    """
    import jobs_list as jl

    cases = [
        ({"region": "us", "location": "Bengaluru, India", "source": "internshala"}, "india", False),
        ({"region": "us", "location": "Bengaluru, India", "source": "internshala"}, "us", True),
        ({"region": "india", "location": "Austin, TX"}, "us", False),
        ({"region": "", "location": "Bengaluru, India"}, "india", True),
        ({"region": "", "location": "Bengaluru, India"}, "us", False),
        ({"region": "", "location": "Austin, TX"}, "us", True),
        ({"region": "", "location": "Austin, TX"}, "india", False),
        ({"region": "unknown", "location": "Remote"}, "india", False),
        ({"region": "unknown", "location": "Remote"}, "us", True),
        ({"region": "", "location": ""}, "india", False),
        ({"region": "", "location": ""}, "us", True),
        ({"region": "unknown", "location": "Austin, TX", "source": "internshala"}, "us", False),
        ({"region": "unknown", "location": "Austin, TX", "source": "internshala"}, "india", True),
        ({"region": "~us", "location": "London, UK"}, "india", True),
        ({"region": "", "location": "~Remote"}, "us", True),
    ]
    for job, region, expected in cases:
        got = jl.job_matches_region_stamp(job, region)
        assert got is expected, (job, region, got)


def test_load_region_keys_matches_open_stamp_order():
    """Open key order matches list_stamps, and stubs stay out of the key scan."""
    import jobs_list as jl
    import jobs_db

    prev = jobs_db.get_db_path()
    try:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "jobs.db"
            jobs_db.set_db_path(path)
            jobs_db.init_db(path)
            rows = [
                ("m-cancel", "cancelled", "Mumbai, India", "2026-03-03T00:00:00Z", {"region": "india"}, "acme", "https://example.com/a", ""),
                ("m-india", "discovered", "Bengaluru, India", "2026-03-02T00:00:00Z", {"region": "india"}, "acme", "https://example.com/a", ""),
                ("m-us", "discovered", "Austin, TX", "2026-03-01T00:00:00Z", {"region": "us"}, "acme", "https://example.com/a", ""),
                ("m-tie-b", "discovered", "Dallas, TX", "2026-02-15T00:00:00Z", {"region": "us"}, "acme", "https://example.com/a", ""),
                ("m-tie-a", "discovered", "Denver, CO", "2026-02-15T00:00:00Z", {"region": "us"}, "acme", "https://example.com/a", ""),
                ("m-active", "active", "Bengaluru, India", "2026-02-01T00:00:00Z", {}, "acme", "https://example.com/a", ""),
                ("m-null", "discovered", "Remote", None, {"region": "us"}, "acme", "https://example.com/a", ""),
                ("m-stub", "discovered", "Austin, TX", "2026-04-01T00:00:00Z", {"region": "us", "needs_url": True}, "acme", "https://example.com/a", ""),
                ("m-recovered", "discovered", "Austin, TX", "2026-04-02T00:00:00Z", {"region": "us"}, "recovered", "", ""),
                ("m-del", "deleted", "Austin, TX", "2026-05-01T00:00:00Z", {"region": "us"}, "acme", "https://example.com/a", ""),
                ("m-us-india-loc", "discovered", "Mumbai, India", "2026-01-01T00:00:00Z", {"region": "us"}, "acme", "https://example.com/a", ""),
                ("m-unk", "discovered", "Austin, TX", "2026-01-02T00:00:00Z", {"region": "unknown"}, "acme", "https://example.com/a", ""),
                ("m-board", "discovered", "Austin, TX", "2026-01-03T00:00:00Z", {"region": "unknown"}, "internshala", "https://example.com/a", ""),
            ]
            conn = jobs_db.connect(path)
            try:
                conn.execute("BEGIN")
                for jid, status, loc, created, payload, source, apply_url, job_url in rows:
                    conn.execute(
                        "INSERT INTO jobs (id, status, location, source, apply_url, job_url, created_at, payload_json) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (jid, status, loc, source, apply_url, job_url, created, json.dumps(payload)),
                    )
                conn.execute("COMMIT")
            finally:
                conn.close()
            keys = jl.load_region_keys("open")
            where, params = jobs_db._stamp_where(
                status=None,
                statuses=None,
                queue="open",
                exclude_open_stubs=False,
            )
            conn = jobs_db.connect_readonly_hot(path)
            try:
                got = [
                    row[0]
                    for row in conn.execute(
                        "SELECT id FROM jobs" + where + " ORDER BY created_at DESC, id ASC",
                        list(params),
                    )
                ]
            finally:
                conn.close()
            assert [row["id"] for row in keys] == got
            assert "m-stub" not in got
            assert "m-recovered" not in got
            assert "m-del" not in got
            india = set(jl.filter_ids_for_region(keys, "india"))
            us = set(jl.filter_ids_for_region(keys, "us"))
            assert "m-us" not in india
            assert "m-us-india-loc" not in india
            assert "m-india" in india
            assert "m-cancel" in india
            assert "m-active" in india
            assert "m-india" not in us
            assert "m-us" in us
            assert "m-unk" in us
            assert "m-unk" not in india
            assert "m-board" in india
            assert "m-board" not in us
            page = jl.load_chips_for_ids(["m-us", "m-india"])
            assert [job["id"] for job in page] == ["m-us", "m-india"]
            assert page[0]["region"] == "us"
            assert page[1]["region"] == "india"
    finally:
        jobs_db.set_db_path(prev)


def test_http_jobs_list_limit_clamps_huge_pages():
    import http_jobs
    from jobs_list import parse_jobs_list_query

    page = parse_jobs_list_query({"limit": ["8000"], "queue": ["open"]})
    assert http_jobs._http_jobs_list_limit(page) == http_jobs._MAX_HTTP_JOBS_PAGE
    page80 = parse_jobs_list_query({"limit": ["80"], "queue": ["open"]})
    assert http_jobs._http_jobs_list_limit(page80) == 80


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok {name}")
    print("OK test_jobs_list_perf")
