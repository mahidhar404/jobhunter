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

import http_enrich  # noqa: E402
import http_health  # noqa: E402
import http_jobs  # noqa: E402
from jobs_list import parse_jobs_list_query  # noqa: E402


def _assert_no_top_level_fcntl(path: Path) -> None:
    src = path.read_text(encoding="utf-8")
    header = src.split("def ", 1)[0]
    assert "import fcntl" not in header
    assert not any(line.strip() == "import fcntl" for line in src.splitlines())


def test_extracted_modules_have_no_fcntl():
    for name in ("http_health.py", "http_jobs.py", "http_enrich.py"):
        _assert_no_top_level_fcntl(HERE / name)


def test_server_imports_route_modules():
    src = (HERE / "server.py").read_text(encoding="utf-8")
    header = src.split("def ", 1)[0]
    assert "import fcntl" not in header
    assert "from http_health import" in header
    assert "from http_jobs import" in header
    assert "from http_enrich import" in header
    assert 'parts == ["api", "jobs"]' in src
    assert 'parts == ["api", "build"]' in src
    assert 'parts == ["api", "health"]' in src
    assert "If-None-Match" in src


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
    parsed = urlparse("/api/jobs?limit=50&offset=100&since_rev=9")
    seen = {}

    def cached(*, limit=None, offset=0, since_rev=None):
        seen["limit"] = limit
        seen["offset"] = offset
        seen["since_rev"] = since_rev
        return b'{"jobs":[]}', '"etag-1"'

    http_jobs.handle_head_jobs(
        h,
        parsed,
        origin_allowed=lambda *_a: True,
        parse_query=parse_jobs_list_query,
        cached_response=cached,
    )
    assert seen == {"limit": 50, "offset": 100, "since_rev": 9}
    assert h.code == 200
    assert h.ended is True
    assert h.headers["ETag"] == '"etag-1"'
    assert h.headers["Content-Length"] == str(len(b'{"jobs":[]}'))
    assert h.json_calls == []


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
    td.assert_called_once()
    assert td.call_args.args[1] == "enrich"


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


if __name__ == "__main__":
    test_extracted_modules_have_no_fcntl()
    test_server_imports_route_modules()
    test_head_build_probe_no_body()
    test_head_health_probe_no_body()
    test_head_probe_ignores_other_paths()
    test_get_build_sends_json()
    test_get_health_writes_heartbeat()
    test_head_jobs_headers_without_body()
    test_get_jobs_304_on_matching_etag()
    test_enqueue_enrich_is_queue_only_when_separate_worker()
    test_enqueue_enrich_503_when_separate_worker_and_no_dispatch()
    test_enqueue_falls_through_for_inline_tests()
    print("OK test_http_routes")
