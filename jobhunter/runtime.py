"""Web → worker dispatch. Inline fallback when no worker (tests / solo web)."""

from __future__ import annotations

import os
from typing import Any

from jobhunter import queue as work_queue
from jobhunter import roles

_KIND_TIMEOUT = {
    "enrich": 180.0,
    "fetch-jd": 90.0,
    "resolve-apply": 90.0,
    "backfill": 600.0,
    "prune": 180.0,
    "tag": 180.0,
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
    if inline_forced():
        return False
    if separate_worker_enabled():
        return True
    return roles.is_alive("worker")


def enqueue_and_wait(
    kind: str,
    job_id: str | None,
    payload: dict[str, Any] | None,
    *,
    timeout_s: float | None = None,
) -> tuple[int, dict[str, Any]]:
    tid = work_queue.enqueue(kind, job_id, payload or {})
    wait_s = timeout_s if timeout_s is not None else _KIND_TIMEOUT.get(kind, 90.0)
    task = work_queue.wait_for_task(tid, timeout_s=wait_s)
    result = task.get("result") if isinstance(task.get("result"), dict) else {}
    body = result.get("body") if isinstance(result.get("body"), dict) else {}
    try:
        status = int(result.get("http_status") or (200 if task.get("status") == "done" else 500))
    except (TypeError, ValueError):
        status = 500
    if task.get("status") == "error" and not body:
        body = {"ok": False, "error": task.get("error") or "worker error"}
    if task.get("status") not in ("done", "error") and not body:
        body = {"ok": False, "reason": "timeout", "error": "worker timeout"}
        status = 504
    return status, body


def try_dispatch(handler: Any, kind: str, job_id: str | None, payload: dict | None) -> bool:
    """If a worker should handle this, enqueue + wait + send JSON. Else False."""
    if not worker_should_handle():
        return False
    status, body = enqueue_and_wait(kind, job_id, payload)
    send = getattr(handler, "_send_json", None)
    if send is None:
        return True
    if status == 504:
        send(body, 504)
    else:
        send(body, status)
    return True
