"""ETag / 304 and private revalidation headers for health, status, and jobs."""

from __future__ import annotations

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

import http_jobs  # noqa: E402
import http_ops  # noqa: E402
import http_system_health  # noqa: E402
from jobs_list import parse_jobs_list_query  # noqa: E402

_CACHE = "private, max-age=0, must-revalidate"
_VARY = "Accept-Encoding, Cookie"


class _JsonHandler:
    def __init__(self, *, authed=True, guest=False, headers=None):
        self.authed = authed
        self.guest = guest
        self.headers = headers or {}
        self.calls: list[tuple] = []

    def _reject_if_unauthenticated(self) -> bool:
        return not self.authed

    def _reject_if_guest(self) -> bool:
        return self.guest

    def _request_is_guest(self) -> bool:
        return self.guest

    def _send_json(self, obj=None, status=200, *, headers=None, body_bytes=None):
        self.calls.append((status, obj, headers or {}, body_bytes))


def _ops_kwargs(**overrides):
    kw = dict(
        lock=None,
        read_jobs=lambda: {"jobs": []},
        aggregate_stats=lambda jobs: {"n": len(jobs)},
        guest_status=lambda: {"role": "guest", "integrity_ok": False},
        owner_status=lambda: {"role": "owner", "integrity_ok": True},
        metrics_timeline=lambda: {},
    )
    kw.update(overrides)
    return kw


def _assert_cache(headers: dict) -> None:
    assert headers["Cache-Control"] == _CACHE
    assert headers["Vary"] == _VARY
    assert headers["ETag"].startswith('"') and headers["ETag"].endswith('"')


def test_system_health_etag_and_304_empty_body():
    payload = {"ok": True, "status": "green", "integrity_ok": True, "sections": {}}
    first = _JsonHandler()
    with mock.patch("system_health.collect_system_health", return_value=payload) as collect:
        assert http_system_health.try_handle_get(
            first, ["api", "system-health"], SimpleNamespace(query="")
        )
    collect.assert_called_once_with(use_cache=True)
    status, obj, headers, body = first.calls[0]
    assert status == 200
    assert obj["integrity_ok"] is True
    _assert_cache(headers)
    assert body

    second = _JsonHandler(headers={"If-None-Match": headers["ETag"]})
    with mock.patch("system_health.collect_system_health", return_value=payload) as collect:
        http_system_health.try_handle_get(
            second, ["api", "system-health"], SimpleNamespace(query="")
        )
    collect.assert_called_once_with(use_cache=True)
    status, obj, headers2, body = second.calls[0]
    assert status == 304
    assert obj is None
    assert body == b""
    assert headers2["ETag"] == headers["ETag"]
    _assert_cache(headers2)


def test_system_health_fresh_still_collects_and_keeps_integrity():
    cached = {"ok": True, "status": "amber", "integrity_ok": False}
    fresh = {"ok": True, "status": "green", "integrity_ok": True, "collect_ms": 4}
    seen = []

    def collect(*, use_cache=True):
        seen.append(use_cache)
        return fresh if not use_cache else cached

    h = _JsonHandler(headers={"If-None-Match": '"not-the-fresh-etag"'})
    with mock.patch("system_health.collect_system_health", side_effect=collect):
        http_system_health.try_handle_get(
            h, ["api", "system-health"], SimpleNamespace(query="fresh=1")
        )
    assert seen == [False]
    status, obj, headers, body = h.calls[0]
    assert status == 200
    assert obj["integrity_ok"] is True
    assert obj["status"] == "green"
    _assert_cache(headers)
    assert b"integrity_ok" in body

    again = _JsonHandler(headers={"If-None-Match": headers["ETag"]})
    with mock.patch("system_health.collect_system_health", side_effect=collect):
        http_system_health.try_handle_get(
            again, ["api", "system-health"], SimpleNamespace(query="fresh=1")
        )
    assert seen == [False, False]
    status, obj, _headers, body = again.calls[0]
    assert status == 304
    assert obj is None
    assert body == b""


def test_status_etag_304_and_guest_owner_differ():
    guest = _JsonHandler(guest=True)
    assert http_ops.try_handle_get(guest, ["api", "status"], **_ops_kwargs())
    g_status, g_obj, g_headers, g_body = guest.calls[0]
    assert g_status == 200
    assert g_obj["role"] == "guest"
    _assert_cache(g_headers)
    assert g_body

    owner = _JsonHandler()
    assert http_ops.try_handle_get(owner, ["api", "status"], **_ops_kwargs())
    o_status, o_obj, o_headers, _o_body = owner.calls[0]
    assert o_status == 200
    assert o_obj["integrity_ok"] is True
    _assert_cache(o_headers)
    assert g_headers["ETag"] != o_headers["ETag"]

    hit = _JsonHandler(headers={"If-None-Match": f"W/{o_headers['ETag']}"})
    assert http_ops.try_handle_get(hit, ["api", "status"], **_ops_kwargs())
    status, obj, headers, body = hit.calls[0]
    assert status == 304
    assert obj is None
    assert body == b""
    assert headers["ETag"] == o_headers["ETag"]
    _assert_cache(headers)


def test_jobs_get_and_head_send_private_revalidate_headers():
    body = b'{"jobs":[]}'
    etag = '"jobs-etag"'

    get_h = _JsonHandler()
    http_jobs.handle_get_jobs(
        get_h,
        urlparse("/api/jobs"),
        parse_query=parse_jobs_list_query,
        cached_response=lambda **_k: (body, etag),
    )
    status, _obj, headers, sent = get_h.calls[0]
    assert status == 200
    assert sent == body
    assert headers["ETag"] == etag
    _assert_cache(headers)

    miss = _JsonHandler(headers={"If-None-Match": etag})
    http_jobs.handle_get_jobs(
        miss,
        urlparse("/api/jobs"),
        parse_query=parse_jobs_list_query,
        cached_response=lambda **_k: (body, etag),
    )
    status, _obj, headers, sent = miss.calls[0]
    assert status == 304
    assert sent == b""
    _assert_cache(headers)

    class _Head:
        def __init__(self):
            self.headers = {"Host": "127.0.0.1:8787"}
            self.sent = {}

        def _reject_if_unauthenticated(self):
            return False

        def send_response(self, code):
            self.sent["code"] = code

        def send_header(self, name, value):
            self.sent.setdefault("headers", {})[name] = value

        def end_headers(self):
            self.sent["ended"] = True

    head = _Head()
    http_jobs.handle_head_jobs(
        head,
        urlparse("/api/jobs"),
        origin_allowed=lambda *_a: True,
        parse_query=parse_jobs_list_query,
        cached_response=lambda **_k: (body, etag),
    )
    assert head.sent["code"] == 200
    assert head.sent["ended"] is True
    _assert_cache(head.sent["headers"])
