"""GET/HEAD /api/jobs stamp-only HTTP wiring. Never opens jd_full.txt.

Paged list + ETag / If-None-Match. Auth and cache callables are injected so
server.py patches keep working. No fcntl at import.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs

from jobs_list import JobsListQuery


def handle_head_jobs(
    handler: Any,
    parsed: Any,
    *,
    origin_allowed: Callable[[str | None, str | None], bool],
    parse_query: Callable[[dict], JobsListQuery],
    cached_response: Callable[..., tuple[bytes, str]],
) -> None:
    """HEAD /api/jobs — same resource as GET, no body."""
    hdrs = getattr(handler, "headers", None)
    if hdrs is not None and not origin_allowed(hdrs.get("Origin"), hdrs.get("Host")):
        handler._send_json({"error": "origin not allowed"}, 403)
        return
    if handler._reject_if_unauthenticated():
        return
    page = parse_query(parse_qs(parsed.query))
    body, etag = cached_response(
        limit=page.limit,
        offset=page.offset,
        since_rev=page.since_rev,
        queue=page.queue,
    )
    handler.send_response(200)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("ETag", etag)
    handler.end_headers()


def handle_get_jobs(
    handler: Any,
    parsed: Any,
    *,
    parse_query: Callable[[dict], JobsListQuery],
    cached_response: Callable[..., tuple[bytes, str]],
) -> None:
    """GET /api/jobs — stamp-only, never takes the jobs exclusive lock."""
    if handler._reject_if_unauthenticated():
        return
    page = parse_query(parse_qs(parsed.query))
    body, etag = cached_response(
        limit=page.limit,
        offset=page.offset,
        since_rev=page.since_rev,
        queue=page.queue,
    )
    headers = {"ETag": etag}
    if handler.headers.get("If-None-Match") == etag:
        handler._send_json(status=304, headers=headers, body_bytes=b"")
    else:
        handler._send_json(headers=headers, body_bytes=body)
