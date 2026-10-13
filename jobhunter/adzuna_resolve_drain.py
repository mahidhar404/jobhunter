"""Background Adzuna apply-URL resolve drain (worker tick).

Does **not** block poll/Discover ingest and does **not** wait on the LinkedIn
Chrome session. Enqueues a bounded batch of Open Adzuna jobs whose apply URL
is still an Adzuna landing through the normal enrich queue (Resolve & Fetch).

Jobs attempted inside the cooldown are skipped so a WAF miss does not spin
the same rows every tick. Manual Resolve & Fetch remains the override.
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
_DEFAULT_BATCH = 3
_DEFAULT_PAUSE_S = 1.5
_DEFAULT_COOLDOWN_S = 900.0
_KIND = "enrich"
_STATE_NAME = "adzuna_resolve_drain.json"

_OPEN_STATUSES = frozenset({"discovered", ""})


def drain_enabled() -> bool:
    raw = (os.environ.get("JOBHUNTER_ADZUNA_RESOLVE_DRAIN") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def drain_interval_s() -> float:
    try:
        v = float(os.environ.get("JOBHUNTER_ADZUNA_RESOLVE_DRAIN_INTERVAL_S") or _DEFAULT_INTERVAL_S)
    except (TypeError, ValueError):
        v = _DEFAULT_INTERVAL_S
    return max(15.0, v)


def drain_batch_size() -> int:
    try:
        v = int(os.environ.get("JOBHUNTER_ADZUNA_RESOLVE_DRAIN_BATCH") or _DEFAULT_BATCH)
    except (TypeError, ValueError):
        v = _DEFAULT_BATCH
    return max(1, min(v, 10))


def drain_pause_s() -> float:
    try:
        v = float(os.environ.get("JOBHUNTER_ADZUNA_RESOLVE_DRAIN_PAUSE_S") or _DEFAULT_PAUSE_S)
    except (TypeError, ValueError):
        v = _DEFAULT_PAUSE_S
    return max(0.0, min(v, 30.0))


def drain_cooldown_s() -> float:
    try:
        v = float(
            os.environ.get("JOBHUNTER_ADZUNA_RESOLVE_DRAIN_COOLDOWN_S") or _DEFAULT_COOLDOWN_S
        )
    except (TypeError, ValueError):
        v = _DEFAULT_COOLDOWN_S
    return max(0.0, v)


def state_path() -> Path:
    return logs_dir() / _STATE_NAME


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(value: str | None) -> float | None:
    s = str(value or "").strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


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
    if status and status not in _OPEN_STATUSES and status not in ("open", "new", "pending"):
        if status in ("progress", "filling", "tailoring", "cancelled"):
            return False
    return True


def _recently_attempted(job: dict, *, now_ts: float, cooldown_s: float) -> bool:
    if cooldown_s <= 0:
        return False
    ts = _parse_iso(job.get("apply_resolve_at"))
    if ts is None:
        return False
    return (now_ts - ts) < cooldown_s


def select_adzuna_drain_candidates(
    jobs: list,
    *,
    limit: int | None = None,
    skip_ids: set[str] | None = None,
    now_ts: float | None = None,
    cooldown_s: float | None = None,
) -> list[dict]:
    """Open Adzuna jobs still on an Adzuna apply URL (not Easy Apply)."""
    from adzuna_auto_enrich import adzuna_unresolved_external_url, is_adzuna_job
    from apply_urls import is_easy_apply_job

    skip = {str(x) for x in (skip_ids or ()) if x}
    now = time.time() if now_ts is None else float(now_ts)
    cool = drain_cooldown_s() if cooldown_s is None else float(cooldown_s)
    out: list[dict] = []
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        jid = str(job.get("id") or "").strip()
        if not jid or jid in skip:
            continue
        if not is_open_job(job):
            continue
        if is_easy_apply_job(job):
            continue
        if str(job.get("apply_resolve_status") or "").strip().lower() == "easy_apply":
            continue
        if not is_adzuna_job(job):
            continue
        try:
            if not adzuna_unresolved_external_url(job):
                continue
        except Exception:
            continue
        if _recently_attempted(job, now_ts=now, cooldown_s=cool):
            continue
        out.append(job)
    out.sort(
        key=lambda j: (
            str(j.get("apply_resolve_at") or ""),
            str(j.get("created_at") or ""),
        )
    )
    if limit is not None and limit > 0 and len(out) > limit:
        out = out[:limit]
    return out


def count_adzuna_drain_candidates(
    jobs: list,
    *,
    now_ts: float | None = None,
    cooldown_s: float | None = None,
) -> int:
    return len(
        select_adzuna_drain_candidates(
            jobs, limit=None, now_ts=now_ts, cooldown_s=cooldown_s
        )
    )


def _active_queue_job_ids() -> set[str]:
    try:
        from jobhunter import queue as work_queue
    except Exception:
        return set()
    try:
        if hasattr(work_queue, "active_job_ids"):
            return set(work_queue.active_job_ids(kinds=["enrich", "resolve-apply"]))
    except Exception:
        pass
    return set()


def write_drain_state(payload: dict[str, Any]) -> None:
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    body = dict(payload)
    body["updated_at"] = _now_iso()
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def drain_once(
    *,
    load_jobs_fn: Callable[[], list] | None = None,
    enqueue_fn: Callable[[str, str, dict], int] | None = None,
    active_ids_fn: Callable[[], set[str]] | None = None,
    batch_size: int | None = None,
    pause_s: float | None = None,
    now_ts: float | None = None,
    cooldown_s: float | None = None,
    write_state: bool = True,
) -> dict[str, Any]:
    """One drain pass: select unresolved Adzuna → enqueue enrich (bounded)."""
    summary: dict[str, Any] = {
        "ok": True,
        "enabled": drain_enabled(),
        "enqueued": 0,
        "task_ids": [],
        "job_ids": [],
        "pending_estimate": 0,
        "skipped": None,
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
    selected = select_adzuna_drain_candidates(
        jobs,
        limit=limit + 1,
        skip_ids=skip,
        now_ts=now_ts,
        cooldown_s=cooldown_s,
    )
    more = len(selected) > limit
    batch = selected[:limit]
    pending = count_adzuna_drain_candidates(
        jobs, now_ts=now_ts, cooldown_s=cooldown_s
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
        jid = str(job.get("id") or "").strip()
        if not jid:
            continue
        try:
            tid = enqueue_fn(_KIND, jid, {"source": "adzuna_resolve_drain"})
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
    """Worker helper: run ``drain_once`` when the interval elapsed."""
    if not drain_enabled():
        return last_mono
    now = time.monotonic()
    if now - last_mono < drain_interval_s():
        return last_mono
    try:
        summary = drain_once()
        enq = int(summary.get("enqueued") or 0)
        skip = summary.get("skipped")
        if enq or skip not in (None, "no_candidates"):
            print(
                f"adzuna_resolve_drain: enqueued={enq} "
                f"pending~{summary.get('pending_estimate')} skip={skip}",
                flush=True,
            )
    except Exception as e:
        print(f"warn: adzuna_resolve_drain failed: {e}", file=sys.stderr, flush=True)
    return time.monotonic()
