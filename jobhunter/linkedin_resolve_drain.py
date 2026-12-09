"""Background LinkedIn apply-URL resolve drain (worker tick).

Does **not** block poll/Discover ingest on LinkedIn login. When the LinkedIn
resolve Chrome session is ready (CDP ``:18801`` + live ``li_at``), enqueue a
bounded batch of Open jobs that still need LinkedIn resolve through the normal
enrich queue (Resolve & Fetch). Manual Resolve & Fetch remains the override.

Discover auto-resolve stays off by default — this path always uses
``include_linkedin=True`` for candidate selection only.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from jobhunter.platform.paths import logs_dir, repo_root

_ROOT = repo_root()
if str(_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_ROOT / "scripts"))

# Not poll cadence — independent worker interval.
_DEFAULT_INTERVAL_S = 90.0
_DEFAULT_BATCH = 5
_DEFAULT_PAUSE_S = 1.5
_KIND = "enrich"
_STATE_NAME = "linkedin_resolve_drain.json"

# Open queue = discovered (see jobs_export.OPEN_STATUSES).
_OPEN_STATUSES = frozenset({"discovered", ""})


def drain_enabled() -> bool:
    raw = (os.environ.get("JOBHUNTER_LI_RESOLVE_DRAIN") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def drain_interval_s() -> float:
    try:
        v = float(os.environ.get("JOBHUNTER_LI_RESOLVE_DRAIN_INTERVAL_S") or _DEFAULT_INTERVAL_S)
    except (TypeError, ValueError):
        v = _DEFAULT_INTERVAL_S
    return max(15.0, v)


def drain_batch_size() -> int:
    try:
        v = int(os.environ.get("JOBHUNTER_LI_RESOLVE_DRAIN_BATCH") or _DEFAULT_BATCH)
    except (TypeError, ValueError):
        v = _DEFAULT_BATCH
    return max(1, min(v, 25))


def drain_pause_s() -> float:
    try:
        v = float(os.environ.get("JOBHUNTER_LI_RESOLVE_DRAIN_PAUSE_S") or _DEFAULT_PAUSE_S)
    except (TypeError, ValueError):
        v = _DEFAULT_PAUSE_S
    return max(0.0, min(v, 30.0))


def state_path() -> Path:
    return logs_dir() / _STATE_NAME


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def session_is_ready(
    *,
    session_ready_fn: Callable[[], bool] | None = None,
) -> bool:
    """True when LinkedIn resolve profile/CDP has a live ``li_at`` session."""
    if session_ready_fn is not None:
        return bool(session_ready_fn())
    try:
        from linkedin_resolve_profile import profile_session_ready

        return bool(profile_session_ready(allow_cdp=True))
    except Exception:
        return False


def is_open_job(job: dict) -> bool:
    if not isinstance(job, dict):
        return False
    status = str(job.get("status") or "").strip().lower()
    if status in (
        "deleted",
        "merged",
        "applied",
        "blocked_captcha",
        "ready",
        "ready_for_review",
        "resume_ready",
        "stuck",
    ):
        return False
    # Prefer explicit Open; blank/legacy rows also sit in Open.
    if status and status not in _OPEN_STATUSES and status not in (
        "open",
        "new",
        "pending",
    ):
        # Progress/filling rows: skip — human owns them.
        if status in ("progress", "filling", "tailoring", "cancelled"):
            return False
    return True


def _newest_first_sort_key(job: dict) -> tuple:
    """Newest-to-oldest order with deterministic id tie-breaker."""
    for key in (
        "created_at",
        "discovered_at",
        "first_seen",
        "first_seen_at",
        "date_posted",
        "updated_at",
    ):
        raw = str(job.get(key) or "").strip()
        if not raw:
            continue
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return (-dt.timestamp(), str(job.get("id") or ""))
        except ValueError:
            continue
    return (float("inf"), str(job.get("id") or ""))


def select_linkedin_drain_candidates(
    jobs: list,
    *,
    limit: int | None = None,
    skip_ids: set[str] | None = None,
    should_resolve_fn: Callable[..., bool] | None = None,
) -> list[dict]:
    """Open jobs that still need LinkedIn resolve (include_linkedin=True).

    Strictly newest-to-oldest. Easy Apply / closed_posting / terminal
    no_external / already-hopped ATS are excluded by
    ``should_auto_resolve_job(..., include_linkedin=True)``.
    """
    if should_resolve_fn is None:
        from resolve_apply_urls import should_auto_resolve_job as should_resolve_fn

    skip = {str(x) for x in (skip_ids or ()) if x}
    out: list[dict] = []
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        jid = str(job.get("id") or "").strip()
        if not jid or jid in skip:
            continue
        if not is_open_job(job):
            continue
        try:
            if not should_resolve_fn(job, include_linkedin=True):
                continue
        except TypeError:
            if not should_resolve_fn(job):
                continue
        out.append(job)
    out.sort(key=_newest_first_sort_key)
    if limit is not None and limit > 0 and len(out) > limit:
        out = out[:limit]
    return out


def count_linkedin_drain_candidates(
    jobs: list,
    *,
    should_resolve_fn: Callable[..., bool] | None = None,
) -> int:
    return len(
        select_linkedin_drain_candidates(
            jobs, limit=None, should_resolve_fn=should_resolve_fn
        )
    )


def _active_queue_job_ids(
    *,
    kinds: tuple[str, ...] = ("enrich", "resolve-apply"),
) -> set[str]:
    """Pending/running enrich|resolve job ids already in the work queue."""
    try:
        from jobhunter import queue as work_queue
    except Exception:
        return set()
    out: set[str] = set()
    try:
        if hasattr(work_queue, "active_job_ids"):
            return set(work_queue.active_job_ids(kinds=list(kinds)))
    except Exception:
        pass
    # Fallback: depth-only — cannot dedupe; return empty so drain still works.
    return out


def write_drain_state(payload: dict[str, Any]) -> None:
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    body = dict(payload)
    body["updated_at"] = _now_iso()
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_drain_state() -> dict[str, Any]:
    path = state_path()
    if not path.is_file():
        return {
            "enabled": drain_enabled(),
            "pending_estimate": None,
            "last_tick_at": None,
            "last_skip_reason": None,
            "last_enqueued": 0,
        }
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return {"enabled": drain_enabled(), "error": "state_unreadable"}
    if not isinstance(raw, dict):
        return {"enabled": drain_enabled(), "error": "state_invalid"}
    return raw


def drain_status_for_api() -> dict[str, Any]:
    """Slim drain fields for ``/api/status`` → ``linkedin_resolve.drain``."""
    st = read_drain_state()
    return {
        "enabled": bool(st.get("enabled", drain_enabled())),
        "pending_estimate": st.get("pending_estimate"),
        "last_tick_at": st.get("last_tick_at"),
        "last_skip_reason": st.get("last_skip_reason"),
        "last_enqueued": int(st.get("last_enqueued") or 0),
        "last_session_ready": st.get("session_ready"),
        "stopped_session_drop": bool(st.get("stopped_session_drop") or False),
        "batch_size": drain_batch_size(),
        "interval_s": drain_interval_s(),
    }


def drain_once(
    *,
    session_ready_fn: Callable[[], bool] | None = None,
    load_jobs_fn: Callable[[], list] | None = None,
    enqueue_fn: Callable[[str, str, dict], int] | None = None,
    active_ids_fn: Callable[[], set[str]] | None = None,
    should_resolve_fn: Callable[..., bool] | None = None,
    batch_size: int | None = None,
    pause_s: float | None = None,
    write_state: bool = True,
) -> dict[str, Any]:
    """One drain pass: gate on session → select → enqueue enrich (bounded).

    If session drops mid-batch, stop and leave the rest for the next ready tick.
    """
    summary: dict[str, Any] = {
        "ok": True,
        "enabled": drain_enabled(),
        "session_ready": False,
        "enqueued": 0,
        "task_ids": [],
        "job_ids": [],
        "pending_estimate": 0,
        "skipped": None,
        "stopped_session_drop": False,
    }
    if not summary["enabled"]:
        summary["skipped"] = "disabled"
        if write_state:
            write_drain_state(
                {
                    **summary,
                    "enabled": False,
                    "last_tick_at": _now_iso(),
                    "last_skip_reason": "disabled",
                    "last_enqueued": 0,
                }
            )
        return summary

    ready = session_is_ready(session_ready_fn=session_ready_fn)
    summary["session_ready"] = ready
    if not ready:
        summary["skipped"] = "session_not_ready"
        if write_state:
            write_drain_state(
                {
                    **summary,
                    "last_tick_at": _now_iso(),
                    "last_skip_reason": "session_not_ready",
                    "last_enqueued": 0,
                }
            )
        return summary

    if load_jobs_fn is None:

        def _load() -> list:
            from jobs_lock import locked_jobs_for_read

            with locked_jobs_for_read() as data:
                return list(data.get("jobs") or [])

        load_jobs_fn = _load

    if enqueue_fn is None:

        def _enqueue(kind: str, job_id: str, payload: dict) -> int:
            from jobhunter import queue as work_queue

            return int(work_queue.enqueue(kind, job_id, payload))

        enqueue_fn = _enqueue

    if active_ids_fn is None:
        active_ids_fn = _active_queue_job_ids

    jobs = load_jobs_fn() or []
    skip = set(active_ids_fn() or ())
    limit = int(batch_size if batch_size is not None else drain_batch_size())
    # Probe one extra so status can say more remain.
    selected = select_linkedin_drain_candidates(
        jobs,
        limit=limit + 1,
        skip_ids=skip,
        should_resolve_fn=should_resolve_fn,
    )
    more = len(selected) > limit
    batch = selected[:limit]
    # Cheap estimate: skipped active + this batch + (more ? at least 1 : 0)
    # Prefer full count when store is modest; always full-count for honesty.
    pending = count_linkedin_drain_candidates(
        jobs, should_resolve_fn=should_resolve_fn
    )
    summary["pending_estimate"] = pending
    summary["more_remaining"] = more or (pending > len(batch))

    if not batch:
        summary["skipped"] = "no_candidates"
        if write_state:
            write_drain_state(
                {
                    **summary,
                    "last_tick_at": _now_iso(),
                    "last_skip_reason": "no_candidates",
                    "last_enqueued": 0,
                }
            )
        return summary

    pause = float(pause_s if pause_s is not None else drain_pause_s())
    for i, job in enumerate(batch):
        if i > 0 and not session_is_ready(session_ready_fn=session_ready_fn):
            summary["stopped_session_drop"] = True
            summary["skipped"] = "session_dropped"
            break
        jid = str(job.get("id") or "").strip()
        if not jid:
            continue
        try:
            tid = enqueue_fn(_KIND, jid, {"source": "linkedin_resolve_drain"})
        except Exception as e:
            summary["ok"] = False
            summary["error"] = str(e)[:200]
            summary["skipped"] = "enqueue_failed"
            break
        summary["enqueued"] += 1
        summary["task_ids"].append(tid)
        summary["job_ids"].append(jid)
        if pause > 0 and i + 1 < len(batch):
            time.sleep(pause)

    if write_state:
        write_drain_state(
            {
                **summary,
                "last_tick_at": _now_iso(),
                "last_skip_reason": summary.get("skipped"),
                "last_enqueued": summary["enqueued"],
            }
        )
    return summary


def maybe_drain(last_mono: float) -> float:
    """Worker helper: run ``drain_once`` when the interval elapsed. Returns new mono."""
    if not drain_enabled():
        return last_mono
    now = time.monotonic()
    if now - last_mono < drain_interval_s():
        return last_mono
    try:
        summary = drain_once()
        enq = int(summary.get("enqueued") or 0)
        skip = summary.get("skipped")
        if enq or skip not in ("session_not_ready",):
            print(
                f"linkedin_resolve_drain: enqueued={enq} "
                f"pending~{summary.get('pending_estimate')} "
                f"skip={skip} session_drop={summary.get('stopped_session_drop')}",
                flush=True,
            )
    except Exception as e:
        print(f"warn: linkedin_resolve_drain failed: {e}", file=sys.stderr, flush=True)
    return time.monotonic()
