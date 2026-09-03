"""Background worker: JD fetch, LinkedIn resolve, tag/backfill. Not the web."""

from __future__ import annotations

import os
import signal
import sys
import time
from typing import Any

from jobhunter import queue as work_queue
from jobhunter import roles
from jobhunter.platform.paths import repo_root
from jobhunter.tasks import run_backfill_batch

_STOP = False
_BACKFILL_INTERVAL_S = 300.0
_POLL_S = 0.4


def _request_stop(_signum=None, _frame=None) -> None:
    global _STOP
    _STOP = True


def _handler_for(kind: str):
    from jobhunter import tasks

    return {
        "enrich": tasks.run_enrich,
        "fetch-jd": tasks.run_fetch_jd,
        "resolve-apply": tasks.run_resolve,
        "backfill": lambda _jid, payload: tasks.run_backfill_batch(
            int((payload or {}).get("limit") or 5),
            force=bool((payload or {}).get("force", True)),
        ),
    }.get(kind)


def process_task(task: dict[str, Any]) -> None:
    kind = str(task.get("kind") or "")
    job_id = task.get("job_id")
    payload = task.get("payload") if isinstance(task.get("payload"), dict) else {}
    fn = _handler_for(kind)
    tid = int(task["id"])
    if fn is None:
        work_queue.complete(
            tid, ok=False, result={"error": f"unknown kind {kind}"}, error="unknown kind",
            http_status=400,
        )
        return
    try:
        status, body = fn(str(job_id or ""), payload)
    except Exception as e:
        work_queue.complete(
            tid, ok=False, result={"error": str(e)[:300]}, error=str(e)[:300],
            http_status=500,
        )
        return
    ok = 200 <= int(status) < 300
    work_queue.complete(tid, ok=ok, result=body, error=None if ok else str(body.get("error") or "")[:300], http_status=status)


def run_once() -> bool:
    """Claim and run one pending task. True if work was done."""
    task = work_queue.claim_next()
    if task is None:
        return False
    process_task(task)
    return True


def _maybe_backfill(last_mono: float) -> float:
    if (os.environ.get("JOBHUNTER_DISCOVERY_BACKFILL_JD") or "1").strip() == "0":
        return last_mono
    now = time.monotonic()
    if now - last_mono < _BACKFILL_INTERVAL_S:
        return last_mono
    try:
        run_backfill_batch(limit=int(os.environ.get("MISSING_JD_BACKFILL_LIMIT") or "5"))
    except Exception as e:
        print(f"warn: worker backfill failed: {e}", file=sys.stderr)
    return now


def main(argv: list[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    once = "--once" in args
    os.environ.setdefault("JOBHUNTER_ROLE", "worker")
    _ROOT = repo_root()
    if str(_ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(_ROOT / "scripts"))
    roles.write_heartbeat("worker")
    if once:
        run_once()
        return 0
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _request_stop)
        except (ValueError, OSError):
            pass
    print("jobhunter worker: listening for enrich/fetch-jd/resolve/backfill", flush=True)
    last_beat = 0.0
    last_backfill = time.monotonic() - (_BACKFILL_INTERVAL_S - 15)
    while not _STOP:
        now = time.monotonic()
        if now - last_beat >= 10:
            roles.write_heartbeat("worker")
            last_beat = now
        did = run_once()
        if time.monotonic() - last_backfill >= _BACKFILL_INTERVAL_S:
            roles.write_heartbeat("worker")
            last_backfill = _maybe_backfill(last_backfill)
            roles.write_heartbeat("worker")
            last_beat = time.monotonic()
        if not did:
            time.sleep(_POLL_S)
    roles.clear_role("worker")
    print("jobhunter worker: stopped", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
