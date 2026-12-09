"""Queue-only enrich / fetch-jd / resolve-apply dispatch. No fcntl.

Web process enqueues and returns; extract/backfill run in the worker.
Inline fallback is the caller's problem (tests / JOBHUNTER_INLINE_WORKER).

Also serves GET /api/work-queue/<id> so the UI can poll after a 202 soft-wait.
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


def try_handle_work_queue_get(handler: Any, parts: list[str]) -> bool:
    """GET /api/work-queue/<id> — poll enrich/resolve/fetch-jd after 202 accepted."""
    if len(parts) != 3 or parts[0:2] != ["api", "work-queue"]:
        return False
    if handler._reject_if_unauthenticated():
        return True
    gate = getattr(handler, "_reject_if_guest", None)
    if callable(gate) and gate("read work queue"):
        return True
    raw_id = parts[2]
    try:
        task_id = int(raw_id)
    except (TypeError, ValueError):
        handler._send_json({"error": "bad task id"}, 400)
        return True
    if task_id < 1:
        handler._send_json({"error": "bad task id"}, 400)
        return True
    from jobhunter import queue as work_queue

    task = work_queue.get_task(task_id)
    view = work_queue.public_task_view(task)
    if view is None:
        handler._send_json({"error": "not found"}, 404)
        return True
    handler._send_json({"ok": True, **view})
    return True
