"""Web → worker dispatch. Inline fallback only when no separate worker (tests)."""

from __future__ import annotations

import os
from typing import Any

from jobhunter import queue as work_queue
from jobhunter import roles

_KIND_TIMEOUT = {
    # LinkedIn CDP resolve alone often exceeds 25–40s; enrich also fetches JD.
    # Prior 25s wait returned "worker timeout" while ChromeLinkedInResolve was fine.
    "enrich": 150.0,
    "fetch-jd": 90.0,
    "resolve-apply": 90.0,
    "backfill": 200.0,
    "prune": 180.0,
    "tag": 180.0,
}

# Soft wait before HTTP 202 so Tailscale Serve / portproxy do not 502 on long
# enrich. Easy Apply HTTP prune finishes in ~2s inside this window; slower CDP
# / JD work continues on the worker — UI polls GET /api/work-queue/<id>.
_SERVE_SAFE_WAIT_S = {
    "enrich": 18.0,
    "fetch-jd": 18.0,
    "resolve-apply": 18.0,
}


def inline_forced() -> bool:
    return (os.environ.get("JOBHUNTER_INLINE_WORKER") or "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def separate_worker_enabled() -> bool:
    return (os.environ.get("JOBHUNTER_SEPARATE_WORKER") or "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def worker_should_handle() -> bool:
    # Production flag always wins — never silently fall back in-process.
    if separate_worker_enabled():
        return True
    if inline_forced():
        return False
    return roles.is_alive("worker")


def _task_http_result(task: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Map a work_queue task row to (http_status, body)."""
    result = task.get("result") if isinstance(task.get("result"), dict) else {}
    body = result.get("body") if isinstance(result.get("body"), dict) else {}
    try:
        status = int(
            result.get("http_status")
            or (200 if task.get("status") == "done" else 500)
        )
    except (TypeError, ValueError):
        status = 500
    if task.get("status") == "error" and not body:
        body = {"ok": False, "error": task.get("error") or "worker error"}
    if task.get("status") not in ("done", "error") and not body:
        body = {"ok": False, "reason": "timeout", "error": "worker timeout"}
        status = 504
    return status, body


def _interactive_payload(payload: dict[str, Any] | None) -> dict[str, Any]:
    """Dashboard clicks jump ahead of background drip (priority 0)."""
    body = dict(payload or {})
    body.setdefault("priority", 10)
    return body


def enqueue_and_wait(
    kind: str,
    job_id: str | None,
    payload: dict[str, Any] | None,
    *,
    timeout_s: float | None = None,
) -> tuple[int, dict[str, Any]]:
    tid = work_queue.enqueue(kind, job_id, _interactive_payload(payload))
    wait_s = timeout_s if timeout_s is not None else _KIND_TIMEOUT.get(kind, 90.0)
    task = work_queue.wait_for_task(tid, timeout_s=wait_s)
    return _task_http_result(task)


def enqueue_wait_serve_safe(
    kind: str,
    job_id: str | None,
    payload: dict[str, Any] | None,
) -> tuple[int, dict[str, Any]]:
    """Wait briefly for a result; if still running, 202 + task_id (no Serve 502).

    Full worker budget remains ``_KIND_TIMEOUT``; the UI polls the task id.
    Kinds without a Serve-safe window use the full ``enqueue_and_wait``.

    ``wait_for_task`` returns a synthetic ``error``/504 when the wait expires —
    re-read the live row so a still-pending enrich becomes 202 accepted, not 504.
    """
    soft = _SERVE_SAFE_WAIT_S.get(kind)
    if soft is None:
        return enqueue_and_wait(kind, job_id, payload)
    tid = work_queue.enqueue(kind, job_id, _interactive_payload(payload))
    work_queue.wait_for_task(tid, timeout_s=float(soft))
    live = work_queue.get_task(tid)
    if live and live.get("status") in ("done", "error"):
        return _task_http_result(live)
    return 202, {
        "ok": False,
        "queued": True,
        "pending": True,
        "task_id": tid,
        "reason": "accepted",
        "message": "Still working — Resolve & Fetch continues in the background.",
        "error": "worker still running",
    }


def enqueue_worker_down(
    kind: str,
    job_id: str | None,
    payload: dict[str, Any] | None,
) -> tuple[int, dict[str, Any]]:
    """Queue work and return 202 immediately — never run extract in-process."""
    tid = work_queue.enqueue(kind, job_id, _interactive_payload(payload))
    return 202, {
        "ok": False,
        "queued": True,
        "task_id": tid,
        "reason": "worker_down",
        "error": "Worker is down — queued; it will run when the worker returns.",
    }


def try_dispatch(handler: Any, kind: str, job_id: str | None, payload: dict | None) -> bool:
    """If a worker should handle this, enqueue + send JSON. Else False.

    When JOBHUNTER_SEPARATE_WORKER=1 and the worker is down: enqueue and
    202 immediately. Never fall through to in-process extract/backfill.
    Live worker: Serve-safe soft wait (enrich/resolve/fetch-jd) then 202+poll.
    """
    if not worker_should_handle():
        return False
    if separate_worker_enabled() and not roles.is_alive("worker"):
        status, body = enqueue_worker_down(kind, job_id, payload)
    else:
        status, body = enqueue_wait_serve_safe(kind, job_id, payload)
    send = getattr(handler, "_send_json", None)
    if send is None:
        return True
    send(body, status)
    return True
