"""Background worker: JD fetch, LinkedIn resolve, tag/backfill. Not the web."""

from __future__ import annotations

import os
import signal
import sys
import threading
import time
from typing import Any

from jobhunter import queue as work_queue
from jobhunter import roles
from jobhunter.platform.paths import repo_root

_STOP = False
_BACKFILL_INTERVAL_S = 300.0
_POLL_S = 0.4
_CHROME_IDLE_INTERVAL_S = 45.0


def _request_stop(_signum=None, _frame=None) -> None:
    global _STOP
    _STOP = True


def _heartbeat_forever() -> None:
    """Beat during long run_once calls so health does not mark the worker down."""
    while not _STOP:
        try:
            roles.write_heartbeat("worker")
        except Exception:
            pass
        time.sleep(10)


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
    call_payload = dict(payload)
    browser_phase = bool(call_payload.get("browser_phase"))
    # HTTP first. Browser only if the link was not in the response, and only
    # when no other job is already waiting — a WAF click must not hold the
    # fast path.
    if kind in ("enrich", "resolve-apply") and not browser_phase:
        call_payload["allow_browser"] = False
    try:
        status, body = fn(str(job_id or ""), call_payload)
    except Exception as e:
        work_queue.complete(
            tid, ok=False, result={"error": str(e)[:300]}, error=str(e)[:300],
            http_status=500,
        )
        return
    if (
        kind in ("enrich", "resolve-apply")
        and not browser_phase
        and isinstance(body, dict)
        and body.get("needs_browser")
    ):
        from jobhunter.desktop_chrome import browser_phase_action

        try:
            pending = work_queue.depth("pending")
        except Exception:
            pending = 0
        action = browser_phase_action(needs_browser=True, pending=pending)
        if action == "defer":
            # No signed-in Chrome on this host. Do not wait on CDP. The Open
            # row stays for a desktop worker; this task must not sit in front
            # of clicks.
            body = {
                **body,
                "ok": True,
                "needs_browser": True,
                "deferred_desktop": True,
                "desktop_chrome": False,
            }
        elif action == "release":
            released = work_queue.release_running(
                tid,
                {
                    **payload,
                    "browser_phase": True,
                    "allow_browser": True,
                    "priority": 1,
                },
            )
            if released:
                return
            action = "run"
        if action == "run":
            try:
                status, body = fn(
                    str(job_id or ""),
                    {**payload, "allow_browser": True, "browser_phase": True},
                )
            except Exception as e:
                work_queue.complete(
                    tid, ok=False, result={"error": str(e)[:300]}, error=str(e)[:300],
                    http_status=500,
                )
                return
    ok = 200 <= int(status) < 300
    if isinstance(body, dict):
        try:
            from jobhunter import apply_resolve_drain

            apply_resolve_drain.maybe_note_wall_from_result(body)
        except Exception:
            pass
    work_queue.complete(tid, ok=ok, result=body, error=None if ok else str(body.get("error") or "")[:300], http_status=status)
    try:
        from jobhunter.platform.spawn import release_captured_output_heap

        release_captured_output_heap()
    except Exception:
        pass


def run_once() -> bool:
    """Claim and run one pending task. True if work was done."""
    task = work_queue.claim_next()
    if task is None:
        return False
    process_task(task)
    return True


def _reap_orphaned_running() -> int:
    """Mark running queue rows as error before this process claims any.

    A restarted worker is the only worker. Rows still 'running' belong to a
    process that is gone; leaving them blocks the health picture forever.
    """
    try:
        import jobs_db
    except ImportError:
        return 0
    try:
        if not jobs_db.use_jobs_db():
            return 0
    except Exception:
        return 0
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc).isoformat()
    note = "orphaned running task after worker restart"
    try:
        with jobs_db.connect(jobs_db.get_db_path()) as conn:
            cur = conn.execute(
                "UPDATE work_queue SET status='error', error=?, "
                "finished_at=?, updated_at=? WHERE status='running'",
                (note, now, now),
            )
            n = int(cur.rowcount or 0)
    except Exception as e:
        print(f"warn: worker reap running failed: {e}", file=sys.stderr, flush=True)
        return 0
    if n:
        print(f"jobhunter worker: reaped {n} orphaned running task(s)", flush=True)
    return n


def _maybe_backfill(last_mono: float) -> float:
    if (os.environ.get("JOBHUNTER_DISCOVERY_BACKFILL_JD") or "1").strip() == "0":
        return last_mono
    now = time.monotonic()
    if now - last_mono < _BACKFILL_INTERVAL_S:
        return last_mono
    try:
        from maintenance_priority import discovery_pause_active
    except ImportError:
        discovery_pause_active = lambda _path=None: False  # noqa: E731
    if discovery_pause_active():
        return now
    try:
        from jobhunter.tasks import run_backfill_batch

        status, body = run_backfill_batch(
            limit=int(os.environ.get("MISSING_JD_BACKFILL_LIMIT") or "5")
        )
        if status != 200:
            tail = ""
            if isinstance(body, dict):
                tail = str(body.get("stderr_tail") or body.get("stdout_tail") or "")
            print(
                f"warn: worker backfill exit "
                f"{(body or {}).get('returncode') if isinstance(body, dict) else status}: "
                f"{tail[-400:]}",
                file=sys.stderr,
                flush=True,
            )
    except Exception as e:
        print(f"warn: worker backfill failed: {e}", file=sys.stderr, flush=True)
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
    from jobhunter import apply_resolve_drain

    print(
        "jobhunter worker: listening for enrich/fetch-jd/resolve/backfill "
        "+ apply_resolve_drain (all sources)",
        flush=True,
    )
    threading.Thread(
        target=_heartbeat_forever, name="worker-heartbeat", daemon=True
    ).start()
    _reap_orphaned_running()
    last_beat = 0.0
    last_backfill = time.monotonic() - (_BACKFILL_INTERVAL_S - 15)
    # Stagger first drip so boot settle + LinkedIn session probe are not immediate.
    last_resolve_drain = time.monotonic() - max(
        0.0, apply_resolve_drain.drain_interval_s() - 25.0
    )
    last_chrome_idle = time.monotonic()
    while not _STOP:
        now = time.monotonic()
        if now - last_beat >= 10:
            roles.write_heartbeat("worker")
            last_beat = now
        did = run_once()
        # Clicks first. Backfill can run for minutes and the apply-resolve
        # drain can wait on LinkedIn Chrome. Neither starts while a click
        # (enrich / fetch-jd / resolve) is already queued.
        try:
            pending = work_queue.depth("pending")
        except Exception:
            pending = 0
        if not pending:
            if time.monotonic() - last_backfill >= _BACKFILL_INTERVAL_S:
                roles.write_heartbeat("worker")
                last_backfill = _maybe_backfill(last_backfill)
                roles.write_heartbeat("worker")
                last_beat = time.monotonic()
            # Unresolved Apply URLs, any source. Wall backoff lives inside maybe_drain.
            # On the Pi this does not start or wait for Chrome.
            if apply_resolve_drain.due(last_resolve_drain):
                roles.write_heartbeat("worker")
                last_resolve_drain = apply_resolve_drain.maybe_drain(last_resolve_drain)
                roles.write_heartbeat("worker")
                last_beat = time.monotonic()
        if time.monotonic() - last_chrome_idle >= _CHROME_IDLE_INTERVAL_S:
            try:
                from jobhunter.desktop_chrome import desktop_chrome_enabled

                if desktop_chrome_enabled():
                    from chrome_ondemand import close_idle_dedicated_chromes

                    close_idle_dedicated_chromes()
            except Exception as e:
                print(f"warn: chrome idle-close failed: {e}", file=sys.stderr, flush=True)
            last_chrome_idle = time.monotonic()
        if not did:
            time.sleep(_POLL_S)
    roles.clear_role("worker")
    print("jobhunter worker: stopped", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
