"""Queue-only enrich / fetch-jd / resolve-apply dispatch. No fcntl.

Web process enqueues and returns; extract/backfill run in the worker.
Inline fallback is the caller's problem (tests / JOBHUNTER_INLINE_WORKER).
"""

from __future__ import annotations

from typing import Any


def try_enqueue_job_action(
    handler: Any,
    kind: str,
    job_id: str | None,
    payload: dict | None,
) -> bool:
    """True when a JSON response was already sent (queued or worker-required)."""
    from jobhunter.runtime import separate_worker_enabled, try_dispatch

    payload = payload or {}
    if try_dispatch(handler, kind, job_id, payload):
        return True
    if separate_worker_enabled():
        handler._send_json(
            {"ok": False, "error": "worker required", "reason": "worker_required"},
            503,
        )
        return True
    return False
