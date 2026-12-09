#!/usr/bin/env python3
"""Characterization tests for extracted dashboard HTTP route modules.

No fcntl. No real PII. Pins HEAD /api/build, HEAD /api/health, paged
GET/HEAD /api/jobs, and enrich queue-only dispatch.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import http_cron  # noqa: E402
import http_discovery  # noqa: E402
import http_enrich  # noqa: E402
import http_health  # noqa: E402
import http_jobs  # noqa: E402
import http_jobs_detail  # noqa: E402
import http_jobs_write  # noqa: E402
import http_ops  # noqa: E402
import http_poll  # noqa: E402
import http_profile  # noqa: E402
import http_settings  # noqa: E402
import http_static  # noqa: E402
import http_system_health  # noqa: E402
from jobs_list import parse_jobs_list_query  # noqa: E402


def _assert_no_top_level_fcntl(path: Path) -> None:
    src = path.read_text(encoding="utf-8")
    header = src.split("def ", 1)[0]
    assert "import fcntl" not in header
    assert not any(line.strip() == "import fcntl" for line in src.splitlines())


def test_extracted_modules_have_no_fcntl():
    for name in (
        "http_health.py",
        "http_jobs.py",
        "http_jobs_detail.py",
        "http_jobs_write.py",
        "http_enrich.py",
        "http_discovery.py",
        "http_settings.py",
        "http_poll.py",
        "http_ops.py",
        "http_cron.py",
        "http_profile.py",
        "http_static.py",
        "http_system_health.py",
        "system_health.py",
        "discovery_engine.py",
        "fill_engine.py",
        "poll_supervisor.py",
        "jobs_store.py",
    ):
        _assert_no_top_level_fcntl(HERE / name)


def test_server_imports_route_modules():
    src = (HERE / "server.py").read_text(encoding="utf-8")
    header = src.split("def ", 1)[0]
    assert "import fcntl" not in header
    assert "from http_health import" in header
    assert "from http_jobs import" in header
    assert "from http_jobs_detail import" in header
    assert "from http_jobs_write import" in header
    assert "from http_enrich import" in header
    assert "from http_discovery import" in header
    assert "from http_settings import" in header
    assert "from http_poll import" in header
    assert "from http_ops import" in header
    assert "from http_cron import" in header
    assert "from http_profile import" in header
    assert "from http_static import" in header
    assert 'parts == ["api", "jobs"]' in src
    assert 'parts == ["api", "build"]' in src
    assert 'parts == ["api", "health"]' in src
    assert "http_system_health" in src
    assert '["api", "system-health"]' in (HERE / "http_system_health.py").read_text(encoding="utf-8")
    assert "If-None-Match" in src
    disc = (HERE / "http_discovery.py").read_text(encoding="utf-8")
    settings = (HERE / "http_settings.py").read_text(encoding="utf-8")
    poll = (HERE / "http_poll.py").read_text(encoding="utf-8")
    jobs = (HERE / "http_jobs.py").read_text(encoding="utf-8")
    ops = (HERE / "http_ops.py").read_text(encoding="utf-8")
    static = (HERE / "http_static.py").read_text(encoding="utf-8")
    assert '["api", "discover"]' in disc
    assert '["api", "discover", "abort"]' in disc
    assert '["api", "discover", "settings"]' in settings
    assert '["api", "prune", "settings"]' in settings
    assert '["api", "continuous-poll"]' in poll
    assert '["api", "continuous-poll", "activity"]' in poll
    assert '["api", "jobs", "search"]' in jobs
    assert 'parts[3] == "description"' in jobs
    assert 'parts[3] == "copy-kit"' in jobs
    assert 'parts[3] == "activity"' in jobs
    assert '["api", "session"]' in ops
    assert '["api", "status"]' in ops
    assert '["api", "heartbeat"]' in ops
    assert '["api", "cron"]' in settings
    assert '["api", "cron", "toggle"]' in settings
    assert '["api", "profile"]' in settings
    assert '"enrich"' in jobs
    assert '"resolve-apply"' in jobs
    assert '["api", "jobs", "add"]' in jobs
    assert '["api", "prune"]' in jobs
    enrich = (HERE / "http_enrich.py").read_text(encoding="utf-8")
    assert '["api", "work-queue"]' in enrich
    assert "_http_work_queue_get" in src
    assert "service-worker.js" in static
    assert "ops-preview" in static
    assert "filters_snapshot.js" in static


class _HeadHandler:
    def __init__(self):
        self.code = None
        self.headers: dict[str, str] = {}
        self.ended = False
        self.json_calls: list[tuple] = []

    def send_response(self, code):
        self.code = code

    def send_header(self, name, value):
        self.headers[name] = value

    def end_headers(self):
        self.ended = True

    def _send_json(self, obj=None, status=200, **kwargs):
        self.json_calls.append((status, obj, kwargs))


def test_head_build_probe_no_body():
    h = _HeadHandler()
    info = lambda: {"build_id": "abc", "port": 8787}
    assert http_health.handle_head_probe(h, ["api", "build"], info) is True
    assert h.code == 200
    assert h.ended is True
    assert h.headers["Content-Type"] == "application/json"
    assert int(h.headers["Content-Length"]) > 0
    body = http_health.build_probe_bytes(info)
    assert int(h.headers["Content-Length"]) == len(body)
    assert json.loads(body)["build_id"] == "abc"


def test_head_health_probe_no_body():
    h = _HeadHandler()
    fake = {"ok": True, "role": "web"}
    with mock.patch("jobhunter.health.health_payload", return_value=fake):
        assert http_health.handle_head_probe(h, ["api", "health"], lambda: {}) is True
    assert h.code == 200
    assert h.ended is True
    assert h.headers["Content-Type"] == "application/json"
    assert int(h.headers["Content-Length"]) == len(json.dumps(fake).encode())


def test_head_probe_ignores_other_paths():
    h = _HeadHandler()
    assert http_health.handle_head_probe(h, ["api", "jobs"], lambda: {}) is False
    assert h.code is None


def test_get_build_sends_json():
    h = _HeadHandler()
    http_health.handle_get_build(h, lambda: {"build_id": "x"})
    assert h.json_calls == [(200, {"build_id": "x"}, {})]


def test_get_health_writes_heartbeat():
    h = _HeadHandler()
    with mock.patch("jobhunter.roles.write_heartbeat") as hb, mock.patch(
        "jobhunter.health.health_payload", return_value={"ok": True}
    ):
        http_health.handle_get_health(h)
    hb.assert_called_once_with("web")
    assert h.json_calls[0][1] == {"ok": True}


def test_head_jobs_headers_without_body():
    h = _HeadHandler()
    h.headers_in = {"Host": "127.0.0.1:8787"}
    h.headers = h.headers_in
    h._reject_if_unauthenticated = lambda: False
    parsed = urlparse("/api/jobs?limit=50&offset=100&since_rev=9&queue=applied")
    seen = {}

    def cached(*, limit=None, offset=0, since_rev=None, queue=None, filters=None):
        seen["limit"] = limit
        seen["offset"] = offset
        seen["since_rev"] = since_rev
        seen["queue"] = queue
        seen["filters"] = filters
        return b'{"jobs":[]}', '"etag-1"'

    http_jobs.handle_head_jobs(
        h,
        parsed,
        origin_allowed=lambda *_a: True,
        parse_query=parse_jobs_list_query,
        cached_response=cached,
    )
    assert seen == {
        "limit": 50,
        "offset": 100,
        "since_rev": 9,
        "queue": "applied",
        "filters": None,
    }
    assert h.code == 200
    assert h.ended is True
    assert h.headers["ETag"] == '"etag-1"'
    assert h.headers["Content-Length"] == str(len(b'{"jobs":[]}'))
    assert h.json_calls == []


def test_get_jobs_paged_body_keeps_storewide_counts():
    """GET /api/jobs must pass through full-store counts with a paged jobs array."""
    h = _HeadHandler()
    h.headers = {}
    h._reject_if_unauthenticated = lambda: False
    parsed = urlparse("/api/jobs?limit=80&offset=0&queue=open")
    seen = {}
    body = json.dumps(
        {
            "jobs": [{"id": "j1", "status": "discovered"}],
            "counts": {
                "open": 5755,
                "applied": 32,
                "ready": 1,
                "stuck": 0,
                "progress": 0,
                "deleted": 10,
            },
            "limit": 80,
            "offset": 0,
            "has_more": True,
            "queue": "open",
        }
    ).encode()

    def cached(*, limit=None, offset=0, since_rev=None, queue=None, filters=None):
        seen["limit"] = limit
        seen["offset"] = offset
        seen["queue"] = queue
        seen["filters"] = filters
        return body, '"etag-counts"'

    http_jobs.handle_get_jobs(
        h,
        parsed,
        parse_query=parse_jobs_list_query,
        cached_response=cached,
    )
    assert seen == {"limit": 80, "offset": 0, "queue": "open", "filters": None}
    status, obj, kwargs = h.json_calls[0]
    assert status == 200
    assert kwargs["headers"]["ETag"] == '"etag-counts"'
    assert kwargs["body_bytes"] == body
    payload = json.loads(body)
    assert len(payload["jobs"]) == 1
    assert payload["counts"]["open"] == 5755
    assert payload["counts"]["applied"] == 32
    assert payload["counts"]["ready"] == 1


def test_get_jobs_304_on_matching_etag():
    h = _HeadHandler()
    h.headers = {"If-None-Match": '"abc-2"'}
    h._reject_if_unauthenticated = lambda: False
    parsed = urlparse("/api/jobs")
    http_jobs.handle_get_jobs(
        h,
        parsed,
        parse_query=parse_jobs_list_query,
        cached_response=lambda **_k: (b'{"jobs":[]}', '"abc-2"'),
    )
    status, obj, kwargs = h.json_calls[0]
    assert status == 304
    assert kwargs["headers"]["ETag"] == '"abc-2"'
    assert kwargs["body_bytes"] == b""


def test_enqueue_enrich_is_queue_only_when_separate_worker():
    sent = []

    class H:
        def _send_json(self, body, status=200):
            sent.append((status, body))

    with mock.patch("jobhunter.runtime.try_dispatch", return_value=True) as td:
        assert http_enrich.try_enqueue_job_action(H(), "enrich", "j1", {"force": False})
        assert http_enrich.try_enqueue_job_action(H(), "resolve-apply", "j2", {})
    self_kinds = [c.args[1] for c in td.call_args_list]
    assert self_kinds == ["enrich", "resolve-apply"]


def test_enqueue_enrich_503_when_separate_worker_and_no_dispatch():
    sent = []

    class H:
        def _send_json(self, body, status=200):
            sent.append((status, body))

    with mock.patch("jobhunter.runtime.try_dispatch", return_value=False), mock.patch(
        "jobhunter.runtime.separate_worker_enabled", return_value=True
    ):
        assert http_enrich.try_enqueue_job_action(H(), "enrich", "j1", {})
    assert sent[0][0] == 503
    assert sent[0][1]["reason"] == "worker_required"


def test_enqueue_falls_through_for_inline_tests():
    with mock.patch("jobhunter.runtime.try_dispatch", return_value=False), mock.patch(
        "jobhunter.runtime.separate_worker_enabled", return_value=False
    ):
        assert http_enrich.try_enqueue_job_action(SimpleNamespace(), "enrich", "j1", {}) is False


class _RouteHandler:
    def __init__(self, *, guest=False, authed=True, owner=True, origin_blocked=False):
        self.guest = guest
        self.authed = authed
        self.owner = owner
        self.origin_blocked = origin_blocked
        self.json_calls: list[tuple] = []
        self.called: list[tuple] = []

    def _reject_if_unauthenticated(self) -> bool:
        if self.authed:
            return False
        self._send_json({"error": "auth required"}, 401)
        return True

    def _request_is_guest(self) -> bool:
        return self.guest

    def _reject_if_guest(self, action: str = "") -> bool:
        if not self.guest:
            return False
        self._send_json({"error": "forbidden", "role": "guest"}, 403)
        return True

    def _reject_if_not_owner(self, action: str = "") -> bool:
        if self.owner:
            return False
        self._send_json({"error": "forbidden", "role": "guest"}, 403)
        return True

    def _reject_if_origin_blocked(self) -> bool:
        if not self.origin_blocked:
            return False
        self._send_json({"error": "origin not allowed"}, 403)
        return True

    def _send_json(self, obj=None, status=200, **kwargs):
        self.json_calls.append((status, obj, kwargs))

    def _handle_discover(self, payload=None):
        self.called.append(("discover", payload))
        self._send_json({"ok": True, "op": "discover"})

    def _handle_discover_abort(self, payload=None):
        self.called.append(("abort", payload))
        self._send_json({"ok": True, "op": "abort"})

    def _handle_discover_resolve_links(self, payload=None):
        self.called.append(("resolve-links", payload))
        self._send_json({"ok": True, "op": "resolve-links"})

    def _handle_discover_cleanup(self, payload=None):
        self.called.append(("cleanup", payload))
        self._send_json({"ok": True, "op": "cleanup"})

    def _handle_discover_settings(self, payload=None):
        self.called.append(("discover-settings", payload))
        self._send_json({"ok": True, "op": "discover-settings"})

    def _handle_prune_settings(self, payload=None):
        self.called.append(("prune-settings", payload))
        self._send_json({"ok": True, "op": "prune-settings"})

    def _handle_continuous_poll_start(self):
        self.called.append(("poll-start", None))
        self._send_json({"ok": True, "op": "poll-start"})

    def _handle_continuous_poll_stop(self):
        self.called.append(("poll-stop", None))
        self._send_json({"ok": True, "op": "poll-stop"})

    def _handle_continuous_poll_sources(self, payload=None):
        self.called.append(("poll-sources", payload))
        self._send_json({"ok": True, "op": "poll-sources"})

    def _handle_session_info(self):
        self.called.append(("session", None))
        self._send_json({"ok": True, "role": "guest" if self.guest else "owner"})

    def _handle_login(self, payload=None):
        self.called.append(("login", payload))
        self._send_json({"ok": True, "op": "login"})

    def _handle_logout(self):
        self.called.append(("logout", None))
        self._send_json({"ok": True, "op": "logout"})

    def _handle_fill_worker_report(self, payload=None):
        self.called.append(("fill-worker", payload))
        self._send_json({"ok": True, "op": "fill-worker"})

    def _handle_open_url(self, payload=None):
        self.called.append(("open-url", payload))
        self._send_json({"ok": True, "op": "open-url"})

    def _handle_cron_toggle(self, payload=None):
        self.called.append(("cron-toggle", payload))
        self._send_json({"ok": True, "op": "cron-toggle"})

    def _handle_cron_schedule(self, payload=None):
        self.called.append(("cron-schedule", payload))
        self._send_json({"ok": True, "op": "cron-schedule"})

    def _handle_profile_update(self, payload=None):
        self.called.append(("profile", payload))
        self._send_json({"ok": True, "op": "profile"})

    def _handle_add_job(self, payload=None):
        self.called.append(("add", payload))
        self._send_json({"ok": True, "op": "add"})

    def _handle_empty_deleted(self):
        self.called.append(("empty-deleted", None))
        self._send_json({"ok": True, "op": "empty-deleted"})

    def _handle_empty_deleted_reason(self, payload=None):
        self.called.append(("empty-deleted-reason", payload))
        self._send_json({"ok": True, "op": "empty-deleted-reason"})

    def _handle_jobs_export_pdf(self, payload=None):
        self.called.append(("export-pdf", payload))
        self._send_json({"ok": True, "op": "export-pdf"})

    def _handle_jobs_export_xlsx(self, payload=None):
        self.called.append(("export-xlsx", payload))
        self._send_json({"ok": True, "op": "export-xlsx"})

    def _handle_prune(self, payload=None):
        self.called.append(("prune", payload))
        self._send_json({"ok": True, "op": "prune"})

    def _handle_answer(self, job_id, payload=None):
        self.called.append(("answer", job_id, payload))
        self._send_json({"ok": True, "op": "answer"})

    def _handle_start(self, job_id, payload=None):
        self.called.append(("start", job_id, payload))
        self._send_json({"ok": True, "op": "start"})

    def _handle_cancel(self, job_id):
        self.called.append(("cancel", job_id))
        self._send_json({"ok": True, "op": "cancel"})

    def _handle_job_delete(self, job_id):
        self.called.append(("delete", job_id))
        self._send_json({"ok": True, "deleted": True})

    def _handle_resume_clear(self, job_id):
        self.called.append(("resume-clear", job_id))
        self._send_json({"ok": True, "cleared": True})

    def _handle_resume_upload(self, job_id, length):
        self.called.append(("resume-upload", job_id, length))
        self._send_json({"ok": True, "uploaded": True})

    _JOB_ACTION_POST = http_jobs_write.JOB_ACTION_POST


def test_get_discover_guest_vs_owner():
    guest_h = _RouteHandler(guest=True)
    assert http_discovery.try_handle_get(
        guest_h,
        ["api", "discover"],
        guest_status=lambda: {"guest": True},
        owner_status=lambda: {"owner": True},
    )
    assert guest_h.json_calls[0][1] == {"guest": True}

    owner_h = _RouteHandler(guest=False)
    assert http_discovery.try_handle_get(
        owner_h,
        ["api", "discover"],
        guest_status=lambda: {"guest": True},
        owner_status=lambda: {"owner": True},
    )
    assert owner_h.json_calls[0][1] == {"owner": True}


def test_post_discover_owner_and_guest_forbidden():
    owner = _RouteHandler(owner=True)
    payload = {"fresh": True}
    assert http_discovery.try_handle_post(owner, ["api", "discover"], payload)
    assert owner.called == [("discover", payload)]

    guest = _RouteHandler(owner=False)
    assert http_discovery.try_handle_post(guest, ["api", "discover"], payload)
    assert guest.called == []
    assert guest.json_calls[0][0] == 403


def test_post_discover_resolve_links_origin_gate():
    blocked = _RouteHandler(origin_blocked=True)
    assert http_discovery.try_handle_post(
        blocked, ["api", "discover", "resolve-links"], {}
    )
    assert blocked.called == []
    assert blocked.json_calls[0][0] == 403

    ok = _RouteHandler()
    assert http_discovery.try_handle_post(ok, ["api", "discover", "cleanup"], {"x": 1})
    assert ok.called == [("cleanup", {"x": 1})]


def test_settings_get_and_post_contracts():
    h = _RouteHandler()
    assert http_settings.try_handle_get(
        h,
        ["api", "discover", "settings"],
        load_discovery=lambda: {"d": 1},
        load_prune=lambda: {"p": 1},
    )
    assert h.json_calls[0][1] == {"d": 1}

    h2 = _RouteHandler()
    assert http_settings.try_handle_get(
        h2,
        ["api", "prune", "settings"],
        load_discovery=lambda: {"d": 1},
        load_prune=lambda: {"p": 1},
    )
    assert h2.json_calls[0][1] == {"p": 1}

    guest = _RouteHandler(guest=True, owner=False)
    assert http_settings.try_handle_get(
        guest,
        ["api", "discover", "settings"],
        load_discovery=lambda: {"d": 1},
        load_prune=lambda: {"p": 1},
    )
    assert guest.json_calls[0][0] == 403

    post = _RouteHandler()
    assert http_settings.try_handle_post(
        post, ["api", "prune", "settings"], {"reasons": ["stale"]}
    )
    assert post.called == [("prune-settings", {"reasons": ["stale"]})]


def test_poll_get_status_and_activity_limit():
    h = _RouteHandler()
    parsed = urlparse("/api/continuous-poll")
    assert http_poll.try_handle_get(
        h,
        ["api", "continuous-poll"],
        parsed,
        status=lambda: {"state": "polling"},
        sources=lambda: {"sources": []},
        activity=lambda **_k: {"rows": []},
    )
    assert h.json_calls[0][1] == {"state": "polling"}

    act = _RouteHandler()
    seen = {}

    def activity(*, limit=80):
        seen["limit"] = limit
        return {"limit": limit}

    parsed_act = urlparse("/api/continuous-poll/activity?limit=12")
    assert http_poll.try_handle_get(
        act,
        ["api", "continuous-poll", "activity"],
        parsed_act,
        status=lambda: {},
        sources=lambda: {},
        activity=activity,
    )
    assert seen == {"limit": 12}
    assert act.json_calls[0][1] == {"limit": 12}

    bad = _RouteHandler()
    parsed_bad = urlparse("/api/continuous-poll/activity?limit=nope")
    assert http_poll.try_handle_get(
        bad,
        ["api", "continuous-poll", "activity"],
        parsed_bad,
        status=lambda: {},
        sources=lambda: {},
        activity=activity,
    )
    assert seen["limit"] == 80

    guest = _RouteHandler(guest=True, owner=False)
    assert http_poll.try_handle_get(
        guest,
        ["api", "continuous-poll"],
        parsed,
        status=lambda: {"state": "secret"},
        sources=lambda: {},
        activity=lambda **_k: {},
    )
    assert guest.json_calls[0][0] == 403
    assert guest.json_calls[0][1].get("state") is None


def test_poll_post_start_stop_sources():
    h = _RouteHandler()
    assert http_poll.try_handle_post(h, ["api", "continuous-poll", "start"], {})
    assert http_poll.try_handle_post(h, ["api", "continuous-poll", "stop"], {})
    assert http_poll.try_handle_post(
        h, ["api", "continuous-poll", "sources"], {"linkedin": True}
    )
    assert [c[0] for c in h.called] == ["poll-start", "poll-stop", "poll-sources"]

    guest = _RouteHandler(owner=False)
    assert http_poll.try_handle_post(guest, ["api", "continuous-poll", "start"], {})
    assert guest.called == []
    assert guest.json_calls[0][0] == 403


def _detail_kwargs(**overrides):
    jobs = {"j1": {"id": "j1", "title": "Eng"}}
    kw = {
        "search_jobs": lambda tokens, jobs=None, timeout_s=2.5, limit=8000: {
            "q": tokens
        },
        "read_job_list": lambda: [{"id": "j1"}],
        "fetch_description": lambda job_id: ("raw jd", "file"),
        "sanitize_description": lambda text: text.upper(),
        "load_job": lambda job_id: jobs.get(job_id),
        "copy_kit": lambda job, *, test_mode: {"id": job["id"], "dummy": test_mode},
        "parse_test_mode": lambda payload: str(
            (payload or {}).get("test_mode")
        ).lower()
        in ("1", "true", "yes"),
        "resume_latex": lambda job: {"tex": "x", "missing_tex": False},
        "slim_job": lambda job: {"id": job["id"], "slim": True},
        "job_activity": lambda job, tail=200: [{"event": "fill", "tail": tail}],
    }
    kw.update(overrides)
    return kw


def test_jobs_detail_search_and_description():
    h = _RouteHandler()
    parsed = urlparse("/api/jobs/search?q=sponsorship&timeout=nope&limit=12")
    seen = {}

    def search_jobs(tokens, jobs=None, timeout_s=2.5, limit=8000):
        seen["tokens"] = tokens
        seen["timeout_s"] = timeout_s
        seen["limit"] = limit
        seen["jobs"] = jobs
        return {"sponsorship": ["j1"]}

    assert http_jobs_detail.try_handle_get(
        h,
        ["api", "jobs", "search"],
        parsed,
        **_detail_kwargs(search_jobs=search_jobs),
    )
    assert seen["tokens"] == ["sponsorship"]
    assert seen["timeout_s"] == 2.5
    assert seen["limit"] == 12
    assert h.json_calls[0][1]["hits"] == {"sponsorship": ["j1"]}

    guest = _RouteHandler(authed=False)
    assert http_jobs_detail.try_handle_get(
        guest,
        ["api", "jobs", "search"],
        parsed,
        **_detail_kwargs(),
    )
    assert guest.json_calls[0][0] == 401

    desc = _RouteHandler()
    assert http_jobs_detail.try_handle_get(
        desc,
        ["api", "jobs", "j1", "description"],
        urlparse("/api/jobs/j1/description"),
        **_detail_kwargs(),
    )
    body = desc.json_calls[0][1]
    assert body["job_description"] == "RAW JD"
    assert body["source"] == "file"
    assert body["chars"] == 6


def test_jobs_detail_copy_kit_resume_activity_and_stamp():
    missing = _RouteHandler()
    assert http_jobs_detail.try_handle_get(
        missing,
        ["api", "jobs", "j1", "copy-kit"],
        urlparse("/api/jobs/j1/copy-kit"),
        **_detail_kwargs(),
    )
    assert missing.json_calls[0][0] == 400

    kit = _RouteHandler()
    assert http_jobs_detail.try_handle_get(
        kit,
        ["api", "jobs", "j1", "copy-kit"],
        urlparse("/api/jobs/j1/copy-kit?test_mode=true"),
        **_detail_kwargs(),
    )
    assert kit.json_calls[0][1] == {"id": "j1", "dummy": True}

    missing_job = _RouteHandler()
    assert http_jobs_detail.try_handle_get(
        missing_job,
        ["api", "jobs", "gone"],
        urlparse("/api/jobs/gone"),
        **_detail_kwargs(),
    )
    assert missing_job.json_calls[0][0] == 404

    stamp = _RouteHandler()
    assert http_jobs_detail.try_handle_get(
        stamp,
        ["api", "jobs", "j1"],
        urlparse("/api/jobs/j1"),
        **_detail_kwargs(),
    )
    assert stamp.json_calls[0][1] == {"id": "j1", "slim": True}

    tex = _RouteHandler()
    assert http_jobs_detail.try_handle_get(
        tex,
        ["api", "jobs", "j1", "resume-latex"],
        urlparse("/api/jobs/j1/resume-latex"),
        **_detail_kwargs(
            resume_latex=lambda job: {"tex": "x", "missing_tex": True}
        ),
    )
    assert tex.json_calls[0][0] == 409
    assert tex.json_calls[0][1]["id"] == "j1"

    act = _RouteHandler()
    assert http_jobs_detail.try_handle_get(
        act,
        ["api", "jobs", "j1", "activity"],
        urlparse("/api/jobs/j1/activity"),
        **_detail_kwargs(),
    )
    assert act.json_calls[0][1] == {"events": [{"event": "fill", "tail": 200}]}


def test_unknown_paths_fall_through():
    h = _RouteHandler()
    assert http_discovery.try_handle_get(
        h, ["api", "jobs"], guest_status=lambda: {}, owner_status=lambda: {}
    ) is False
    assert http_settings.try_handle_get(
        h, ["api", "discover"], load_discovery=lambda: {}, load_prune=lambda: {}
    ) is False
    assert http_poll.try_handle_post(h, ["api", "discover"], {}) is False
    assert http_jobs_detail.try_handle_get(
        h,
        ["api", "jobs"],
        urlparse("/api/jobs"),
        **_detail_kwargs(),
    ) is False
    assert http_ops.try_handle_get(
        h,
        ["api", "jobs"],
        lock=_DummyLock(),
        read_jobs=lambda: {"jobs": []},
        aggregate_stats=lambda _jobs: {},
        guest_status=lambda: {},
        owner_status=lambda: {},
        metrics_timeline=lambda: {},
    ) is False
    assert http_cron.try_handle_get(
        h, ["api", "profile"], find_job=lambda: {}, public_job=lambda j: j
    ) is False
    assert http_profile.try_handle_get(
        h, ["api", "cron"], load_profile=lambda: {}
    ) is False
    assert http_jobs_write.try_handle_post(h, ["api", "discover"], {}) is False
    assert http_static.try_handle_head(h, ["api", "build"], static_dir=HERE) is False


class _DummyLock:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _ops_get_kwargs(**overrides):
    kw = dict(
        lock=_DummyLock(),
        read_jobs=lambda: {"jobs": [{"id": "j1"}]},
        aggregate_stats=lambda jobs: {"n": len(jobs)},
        guest_status=lambda: {"role": "guest"},
        owner_status=lambda: {"role": "owner"},
        metrics_timeline=lambda: {"points": []},
    )
    kw.update(overrides)
    return kw


def test_ops_get_session_stats_status_metrics():
    h = _RouteHandler()
    assert http_ops.try_handle_get(h, ["api", "session"], **_ops_get_kwargs())
    assert h.called == [("session", None)]

    stats = _RouteHandler()
    assert http_ops.try_handle_get(stats, ["api", "stats"], **_ops_get_kwargs())
    assert stats.json_calls[0][1] == {"n": 1}

    guest = _RouteHandler(guest=True)
    assert http_ops.try_handle_get(guest, ["api", "status"], **_ops_get_kwargs())
    assert guest.json_calls[0][1] == {"role": "guest"}

    owner = _RouteHandler(guest=False)
    assert http_ops.try_handle_get(owner, ["api", "status"], **_ops_get_kwargs())
    assert owner.json_calls[0][1] == {"role": "owner"}

    metrics = _RouteHandler()
    assert http_ops.try_handle_get(
        metrics, ["api", "metrics", "timeline"], **_ops_get_kwargs()
    )
    assert metrics.json_calls[0][1] == {"points": []}

    guest_metrics = _RouteHandler(guest=True)
    assert http_ops.try_handle_get(
        guest_metrics, ["api", "metrics", "timeline"], **_ops_get_kwargs()
    )
    assert guest_metrics.json_calls[0][0] == 403


def test_ops_post_login_logout_heartbeat_and_lifecycle():
    login = _RouteHandler()
    login.headers = {"Content-Type": "application/json"}
    assert http_ops.try_handle_post_raw(
        login, ["api", "login"], b'{"password":"x"}'
    )
    assert login.called == [("login", {"password": "x"})]

    form = _RouteHandler()
    form.headers = {"Content-Type": "application/x-www-form-urlencoded"}
    assert http_ops.try_handle_post_raw(form, ["api", "login"], b"password=secret")
    assert form.called == [("login", {"password": "secret"})]

    logout = _RouteHandler()
    assert http_ops.try_handle_post_raw(logout, ["api", "logout"], b"not-json")
    assert logout.called == [("logout", None)]

    bad = _RouteHandler()
    assert http_ops.try_handle_post_raw(
        bad, ["api", "fill-worker", "report"], b"not-json"
    )
    assert bad.json_calls[0] == (400, {"error": "bad json"}, {})

    hb = _RouteHandler()
    seen = {}

    def record(client_id):
        seen["id"] = client_id
        return {"ok": True}, 200

    assert http_ops.try_handle_post(
        hb,
        ["api", "heartbeat"],
        {"client_id": "phone"},
        record_heartbeat=record,
        request_shutdown=lambda *_a, **_k: ({}, 200),
        request_restart=lambda *_a, **_k: ({}, 200),
    )
    assert seen["id"] == "phone"

    shut = _RouteHandler()
    assert http_ops.try_handle_post(
        shut,
        ["api", "shutdown"],
        {"client_id": "c1", "force": True},
        record_heartbeat=lambda _c: ({}, 200),
        request_shutdown=lambda cid, force=False: ({"cid": cid, "force": force}, 200),
        request_restart=lambda *_a, **_k: ({}, 200),
    )
    assert shut.json_calls[0][1] == {"cid": "c1", "force": True}

    guest = _RouteHandler(owner=False)
    assert http_ops.try_handle_post(
        guest,
        ["api", "restart"],
        {},
        record_heartbeat=lambda _c: ({}, 200),
        request_shutdown=lambda *_a, **_k: ({}, 200),
        request_restart=lambda *_a, **_k: ({"restarted": True}, 200),
    )
    assert guest.json_calls[0][0] == 403


def test_cron_and_profile_contracts():
    cron = _RouteHandler()
    assert http_cron.try_handle_get(
        cron,
        ["api", "cron"],
        find_job=lambda: {"id": "daily"},
        public_job=lambda job: {"id": job["id"], "hour": 9},
    )
    assert cron.json_calls[0][1] == {"id": "daily", "hour": 9}

    missing = _RouteHandler()
    assert http_cron.try_handle_get(
        missing, ["api", "cron"], find_job=lambda: None, public_job=lambda j: j
    )
    assert missing.json_calls[0][0] == 404

    guest = _RouteHandler(guest=True, owner=False)
    assert http_cron.try_handle_post(guest, ["api", "cron", "toggle"], {"enable": True})
    assert guest.json_calls[0][0] == 403

    owner = _RouteHandler()
    assert http_cron.try_handle_post(owner, ["api", "cron", "schedule"], {"hour": 8})
    assert owner.called == [("cron-schedule", {"hour": 8})]

    prof = _RouteHandler()
    assert http_profile.try_handle_get(
        prof, ["api", "profile"], load_profile=lambda: {"name": "dummy"}
    )
    assert prof.json_calls[0][1] == {"name": "dummy"}

    guest_p = _RouteHandler(guest=True)
    assert http_profile.try_handle_get(
        guest_p, ["api", "profile"], load_profile=lambda: {"secret": 1}
    )
    assert guest_p.json_calls[0][0] == 403

    post = _RouteHandler()
    assert http_profile.try_handle_post(post, ["api", "profile"], {"k": 1})
    assert post.called == [("profile", {"k": 1})]


def test_jobs_write_actions_upload_delete_and_resume_get():
    h = _RouteHandler()
    assert http_jobs_write.try_handle_post(
        h, ["api", "jobs", "j1", "answer"], {"answer": "yes"}
    )
    assert h.called == [("answer", "j1", {"answer": "yes"})]

    cancel = _RouteHandler()
    assert http_jobs_write.try_handle_post(cancel, ["api", "jobs", "j1", "cancel"], {})
    assert cancel.called == [("cancel", "j1")]

    start_blocked = _RouteHandler(origin_blocked=True)
    assert http_jobs_write.try_handle_post(
        start_blocked, ["api", "jobs", "j1", "start"], {}
    )
    assert start_blocked.json_calls[0][0] == 403

    add = _RouteHandler()
    assert http_jobs_write.try_handle_post(add, ["api", "jobs", "add"], {"url": "x"})
    assert add.called == [("add", {"url": "x"})]

    prune = _RouteHandler(owner=False)
    assert http_jobs_write.try_handle_post(prune, ["api", "prune"], {})
    assert prune.json_calls[0][0] == 403

    upload = _RouteHandler()
    assert http_jobs_write.try_handle_resume_upload(
        upload, ["api", "jobs", "j1", "resume"], 12
    )
    assert upload.called == [("resume-upload", "j1", 12)]

    delete = _RouteHandler()
    assert http_jobs_write.try_handle_delete(delete, ["api", "jobs", "j1"])
    assert delete.called == [("delete", "j1")]

    clear = _RouteHandler()
    assert http_jobs_write.try_handle_delete(
        clear, ["api", "jobs", "j1", "resume"]
    )
    assert clear.called == [("resume-clear", "j1")]

    class _Pdf:
        name = "resume.pdf"

    seen = {}

    class _ResumeH(_RouteHandler):
        def _job(self, data, job_id):
            seen["data"] = data
            return {"id": job_id} if job_id == "j1" else None

        def _send_file(self, path, ctype, inline_filename=None, attachment=False):
            seen["file"] = (path, ctype, inline_filename, attachment)
            self._send_json({"ok": True})

    resume = _ResumeH()
    assert http_jobs_write.try_handle_get(
        resume,
        ["resume", "j1"],
        urlparse("/resume/j1?download=1"),
        lock=_DummyLock(),
        read_jobs=lambda: (_ for _ in ()).throw(AssertionError("no read_jobs")),
        ensure_resume_pdf=lambda job_id: _Pdf() if job_id == "j1" else None,
        load_job=lambda job_id: {"id": job_id} if job_id == "j1" else None,
    )
    assert seen["file"][1] == "application/pdf"
    assert seen["file"][3] is True

    missing = _ResumeH()
    assert http_jobs_write.try_handle_get(
        missing,
        ["resume", "gone"],
        urlparse("/resume/gone"),
        lock=_DummyLock(),
        read_jobs=lambda: {"jobs": []},
        ensure_resume_pdf=lambda _id: None,
    )
    assert missing.json_calls[0][0] == 404

    assert "enrich" in http_jobs_write.JOB_ACTION_POST
    assert "resolve-apply" in http_jobs_write.JOB_ACTION_POST
    assert http_jobs_write.JOB_ACTION_POST["fetch-jd"] == ("_handle_fetch_jd", True)


def test_search_default_limit_stays_small():
    h = _RouteHandler()
    seen = {}

    def search_jobs(tokens, jobs=None, timeout_s=2.5, limit=8000):
        seen["limit"] = limit
        seen["timeout_s"] = timeout_s
        return {"analyst": ["j1"]}

    assert http_jobs_detail.try_handle_get(
        h,
        ["api", "jobs", "search"],
        urlparse("/api/jobs/search?q=analyst"),
        **_detail_kwargs(search_jobs=search_jobs),
    )
    assert seen["limit"] == 400
    assert seen["timeout_s"] == 2.5

    huge = _RouteHandler()
    assert http_jobs_detail.try_handle_get(
        huge,
        ["api", "jobs", "search"],
        urlparse("/api/jobs/search?q=analyst&limit=90000"),
        **_detail_kwargs(search_jobs=search_jobs),
    )
    assert seen["limit"] == 8000


def test_static_cache_control_is_immutable_for_this_build():
    from http_static import static_cache_control

    build = "abc123"
    assert (
        static_cache_control(
            content_type="application/javascript",
            filename="app.js",
            query_v=build,
            build_id=build,
        )
        == "public, max-age=31536000, immutable"
    )
    assert (
        static_cache_control(
            content_type="text/html",
            filename="index.html",
            query_v="",
            build_id=build,
        )
        == "public, max-age=0, must-revalidate"
    )
    assert "no-store" in static_cache_control(
        content_type="text/html",
        filename="login.html",
        query_v=build,
        build_id=build,
    )
    assert "no-store" in static_cache_control(
        content_type="application/javascript",
        filename="service-worker.js",
        query_v=build,
        build_id=build,
    )


def test_static_head_and_get_contracts():
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        tmp_path = Path(td)
        (tmp_path / "index.html").write_text("<html></html>")
        (tmp_path / "app.js").write_text("/* app */")
        head = _HeadHandler()
        assert http_static.try_handle_head(head, [], static_dir=tmp_path) is True
        assert head.code == 200
        assert head.headers["Content-Type"] == "text/html"
        assert int(head.headers["Content-Length"]) == len(b"<html></html>")
        assert head.ended is True

        js = _HeadHandler()
        assert http_static.try_handle_head(js, ["app.js"], static_dir=tmp_path)
        assert js.headers["Content-Type"] == "application/javascript"

        snap = _HeadHandler()
        (tmp_path / "filters_snapshot.js").write_text("const SENIORITY_EXCLUDE_RE = /x/i;")
        assert http_static.try_handle_head(
            snap, ["filters_snapshot.js"], static_dir=tmp_path
        )
        assert snap.code == 200
        assert snap.headers["Content-Type"] == "application/javascript"

        live = HERE / "static"
        live_path, live_ctype = http_static.resolve_static(
            ["filters_snapshot.js"], live
        )
        assert live_path.is_file(), "dashboard/static/filters_snapshot.js must exist"
        assert live_ctype == "application/javascript"
        live_js = live_path.read_text(encoding="utf-8")
        assert "const SENIORITY_EXCLUDE_RE" in live_js
        live_head = _HeadHandler()
        assert http_static.try_handle_head(
            live_head, ["filters_snapshot.js"], static_dir=live
        )
        assert live_head.code == 200

        sat_css_path, sat_css_ctype = http_static.resolve_static(
            ["satellite.css"], live
        )
        assert sat_css_ctype == "text/css"
        assert sat_css_path is not None and sat_css_path.name == "satellite.css"
        if sat_css_path.is_file():
            assert "satellite-skip-link" in sat_css_path.read_text(encoding="utf-8")
            sat_css_head = _HeadHandler()
            assert http_static.try_handle_head(
                sat_css_head, ["satellite.css"], static_dir=live
            )
            assert sat_css_head.code == 200

        sat_js_path, sat_js_ctype = http_static.resolve_static(
            ["satellite_nav.js"], live
        )
        assert sat_js_ctype == "application/javascript"
        assert sat_js_path is not None and sat_js_path.name == "satellite_nav.js"
        if sat_js_path.is_file():
            sat_js_head = _HeadHandler()
            assert http_static.try_handle_head(
                sat_js_head, ["satellite_nav.js"], static_dir=live
            )
            assert sat_js_head.code == 200

        missing = _HeadHandler()
        assert http_static.try_handle_head(
            missing, ["job_sort.js"], static_dir=tmp_path
        )
        assert missing.code == 404

        class _StaticH(_RouteHandler):
            def __init__(self):
                super().__init__()
                self.redirects = []
                self.files = []
                self.code = None
                self.headers_out = []

            def _serve_login_or_index(self):
                self.called.append(("index", None))

            def _send_file(self, path, ctype, extra_headers=None):
                self.files.append((path.name, ctype, extra_headers))

            def send_response(self, code):
                self.code = code

            def send_header(self, name, value):
                self.headers_out.append((name, value))

            def end_headers(self):
                self.redirects.append(self.code)

        root = _StaticH()
        assert http_static.try_handle_get(root, [], static_dir=tmp_path)
        assert root.called == [("index", None)]

        classic = _StaticH()
        assert http_static.try_handle_get(classic, ["classic"], static_dir=tmp_path)
        assert classic.code == 302
        assert ("Location", "/") in classic.headers_out

        sw = _StaticH()
        (tmp_path / "service-worker.js").write_text("// sw")
        assert http_static.try_handle_get(
            sw, ["service-worker.js"], static_dir=tmp_path
        )
        assert sw.files[0][2] == {"Service-Worker-Allowed": "/"}

        snap_get = _StaticH()
        assert http_static.try_handle_get(
            snap_get, ["filters_snapshot.js"], static_dir=live
        )
        assert snap_get.files[0][0] == "filters_snapshot.js"
        assert snap_get.files[0][1] == "application/javascript"


if __name__ == "__main__":
    test_extracted_modules_have_no_fcntl()
    test_server_imports_route_modules()
    test_head_build_probe_no_body()
    test_head_health_probe_no_body()
    test_head_probe_ignores_other_paths()
    test_get_build_sends_json()
    test_get_health_writes_heartbeat()
    test_head_jobs_headers_without_body()
    test_get_jobs_paged_body_keeps_storewide_counts()
    test_get_jobs_304_on_matching_etag()
    test_enqueue_enrich_is_queue_only_when_separate_worker()
    test_enqueue_enrich_503_when_separate_worker_and_no_dispatch()
    test_enqueue_falls_through_for_inline_tests()
    test_get_discover_guest_vs_owner()
    test_post_discover_owner_and_guest_forbidden()
    test_post_discover_resolve_links_origin_gate()
    test_settings_get_and_post_contracts()
    test_poll_get_status_and_activity_limit()
    test_poll_post_start_stop_sources()
    test_jobs_detail_search_and_description()
    test_search_default_limit_stays_small()
    test_static_cache_control_is_immutable_for_this_build()
    test_jobs_detail_copy_kit_resume_activity_and_stamp()
    test_unknown_paths_fall_through()
    test_ops_get_session_stats_status_metrics()
    test_ops_post_login_logout_heartbeat_and_lifecycle()
    test_cron_and_profile_contracts()
    test_jobs_write_actions_upload_delete_and_resume_get()
    test_static_head_and_get_contracts()
    print("OK test_http_routes")
