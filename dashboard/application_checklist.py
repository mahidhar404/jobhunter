"""LLM-free per-job application checklist from jobs.db (read-only).

Three deterministic steps per job:

1. **discovered** — ingested with apply URL and usable JD (not a needs_url stub).
2. **ready** — tailored resume on record (``resume_path``) or parked in a
   post-tailor status.
3. **filled** — at least one fill attempt; surfaces leftover count from stored
   ``fill_summary`` or parsed ``status_detail`` (never reads ``logs/``).

No Chrome, no network, no profile/resume file bodies, no LLM.
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

from stats_aggregate import LEGACY_SKIPPED_STATUSES, queue_bucket, _is_needs_url_stub

REPO_ROOT = Path(__file__).resolve().parent.parent
CACHE_TTL_S = 120.0

_FILL_DETAIL_RE = re.compile(
    r"(\d+)\s+fields filled,\s*(\d+)\s+leftovers",
    re.I,
)
_FAST_FILL_MARKERS = ("fast fill", "fields filled")

_POST_TAILOR_STATUSES = frozenset(
    {
        "resume_ready",
        "ready_for_review",
        "filling",
        "navigating",
        "resuming",
        "stuck",
        "blocked_captcha",
        "applied",
    }
)
_FILL_ATTEMPT_STATUSES = _POST_TAILOR_STATUSES | frozenset({"tailoring"})

_JSON_PATHS = (
    "$.job_description",
    "$.has_description",
    "$.jd_incomplete",
    "$.needs_url",
    "$.resume_path",
    "$.fill_summary",
    "$.status_detail",
)
_JSON_KEYS = (
    "job_description",
    "has_description",
    "jd_incomplete",
    "needs_url",
    "resume_path",
    "fill_summary",
    "status_detail",
)

_cache_lock = threading.Lock()
_cache: dict[str, Any] = {}


def _jd_ok(job: dict[str, Any]) -> bool:
    if job.get("jd_incomplete") is True:
        return False
    if job.get("has_description") is True:
        return True
    desc = str(job.get("job_description") or "").strip()
    return len(desc) >= 40


def _has_apply_target(job: dict[str, Any]) -> bool:
    if _is_needs_url_stub(job):
        return False
    return bool((job.get("apply_url") or job.get("job_url") or "").strip())


def step_discovered(job: dict[str, Any]) -> dict[str, Any]:
    if queue_bucket(job.get("status")) == "deleted":
        return {"id": "discovered", "state": "na", "detail": "Deleted"}
    if not _has_apply_target(job):
        return {
            "id": "discovered",
            "state": "blocked",
            "detail": "Missing apply URL or needs_url stub",
        }
    if not _jd_ok(job):
        return {
            "id": "discovered",
            "state": "blocked",
            "detail": "JD incomplete or too short",
        }
    return {"id": "discovered", "state": "done", "detail": "URL + JD OK"}


def _resume_ready(job: dict[str, Any]) -> bool:
    if (job.get("resume_path") or "").strip():
        return True
    return str(job.get("status") or "") in _POST_TAILOR_STATUSES


def step_ready(job: dict[str, Any]) -> dict[str, Any]:
    disc = step_discovered(job)
    if disc["state"] != "done":
        return {
            "id": "ready",
            "state": "pending",
            "detail": "Complete discovery first",
        }
    if _resume_ready(job):
        rp = (job.get("resume_path") or "").strip()
        detail = "Resume on disk" if rp else f"Status {job.get('status')}"
        return {"id": "ready", "state": "done", "detail": detail}
    if str(job.get("status") or "") == "tailoring":
        return {"id": "ready", "state": "pending", "detail": "Tailoring in progress"}
    return {"id": "ready", "state": "pending", "detail": "No tailored resume yet"}


def _fill_metrics(job: dict[str, Any]) -> tuple[bool, int | None, int | None]:
    """Return (attempted, filled_count, leftover_count)."""
    summary = job.get("fill_summary")
    if isinstance(summary, dict):
        attempted = bool(summary.get("attempted") or summary.get("filled_count") is not None)
        fc = summary.get("filled_count")
        lc = summary.get("leftover_count")
        try:
            fc_i = int(fc) if fc is not None else None
        except (TypeError, ValueError):
            fc_i = None
        try:
            lc_i = int(lc) if lc is not None else None
        except (TypeError, ValueError):
            lc_i = None
        if attempted or fc_i is not None or lc_i is not None:
            return True, fc_i, lc_i

    status = str(job.get("status") or "")
    detail = str(job.get("status_detail") or "")
    low = detail.lower()
    if status in _FILL_ATTEMPT_STATUSES and any(m in low for m in _FAST_FILL_MARKERS):
        m = _FILL_DETAIL_RE.search(detail)
        if m:
            return True, int(m.group(1)), int(m.group(2))
        return True, None, None
    if status in ("ready_for_review", "stuck", "blocked_captcha", "applied"):
        if any(m in low for m in _FAST_FILL_MARKERS) or "never submitted" in low:
            m = _FILL_DETAIL_RE.search(detail)
            if m:
                return True, int(m.group(1)), int(m.group(2))
            return True, None, None
    return False, None, None


def step_filled(job: dict[str, Any]) -> dict[str, Any]:
    ready = step_ready(job)
    if ready["state"] != "done":
        return {
            "id": "filled",
            "state": "pending",
            "detail": "Resume not ready",
            "filled_count": None,
            "leftover_count": None,
            "hard_leftovers": None,
        }
    attempted, filled, leftovers = _fill_metrics(job)
    if not attempted:
        return {
            "id": "filled",
            "state": "pending",
            "detail": "No fill attempt yet",
            "filled_count": None,
            "leftover_count": None,
            "hard_leftovers": None,
        }
    summary = job.get("fill_summary") if isinstance(job.get("fill_summary"), dict) else {}
    hard_n = None
    try:
        from hive_stats import hard_leftovers

        if isinstance(summary.get("leftovers"), list):
            hard_n = len(hard_leftovers({"leftovers": summary.get("leftovers")}))
    except Exception:
        hard_n = None

    if leftovers == 0:
        state = "done"
        detail = "Fill complete — no leftovers"
    elif leftovers is not None and leftovers > 0:
        state = "leftovers"
        detail = f"{leftovers} leftover field(s)"
        if hard_n is not None:
            detail += f" ({hard_n} hard)"
    else:
        state = "done"
        detail = "Fill attempted (leftover count unknown)"

    return {
        "id": "filled",
        "state": state,
        "detail": detail,
        "filled_count": filled,
        "leftover_count": leftovers,
        "hard_leftovers": hard_n,
    }


def build_job_row(job: dict[str, Any]) -> dict[str, Any]:
    steps = {
        "discovered": step_discovered(job),
        "ready": step_ready(job),
        "filled": step_filled(job),
    }
    blocking = None
    for key in ("discovered", "ready", "filled"):
        st = steps[key]["state"]
        if st in ("blocked", "pending", "leftovers"):
            blocking = key if st != "done" else None
            if st in ("blocked", "pending"):
                break
            if st == "leftovers" and blocking is None:
                blocking = "filled"
    complete = (
        steps["discovered"]["state"] == "done"
        and steps["ready"]["state"] == "done"
        and steps["filled"]["state"] in ("done", "leftovers")
    )
    return {
        "id": job.get("id"),
        "company": job.get("company"),
        "title": job.get("title"),
        "status": job.get("status"),
        "queue": queue_bucket(job.get("status")),
        "updated_at": job.get("updated_at"),
        "steps": steps,
        "blocking_step": blocking,
        "checklist_complete": complete,
    }


def _scope_jobs(jobs: list[dict[str, Any]], scope: str) -> list[dict[str, Any]]:
    scope = (scope or "pipeline").strip().lower()
    out: list[dict[str, Any]] = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        st = job.get("status")
        if st in LEGACY_SKIPPED_STATUSES:
            continue
        bucket = queue_bucket(st)
        if scope == "all":
            if bucket != "deleted":
                out.append(job)
        elif scope == "open":
            if bucket == "open" and not _is_needs_url_stub(job):
                out.append(job)
        elif scope == "ready":
            if bucket == "ready":
                out.append(job)
        elif scope == "progress":
            if bucket == "progress":
                out.append(job)
        else:
            if bucket in ("open", "progress", "ready", "stuck"):
                out.append(job)
    return out


def build_snapshot(
    jobs: list[dict[str, Any]],
    *,
    scope: str = "pipeline",
    limit: int = 400,
) -> dict[str, Any]:
    scoped = _scope_jobs(jobs, scope)
    rows = [build_job_row(j) for j in scoped]
    rows.sort(
        key=lambda r: (
            0 if not r.get("checklist_complete") else 1,
            str(r.get("blocking_step") or ""),
            str(r.get("updated_at") or ""),
            str(r.get("id") or ""),
        ),
    )
    summary = {
        "total": len(rows),
        "complete": sum(1 for r in rows if r.get("checklist_complete")),
        "blocked_discovered": sum(
            1 for r in rows if r["steps"]["discovered"]["state"] == "blocked"
        ),
        "pending_ready": sum(
            1
            for r in rows
            if r["steps"]["discovered"]["state"] == "done"
            and r["steps"]["ready"]["state"] != "done"
        ),
        "with_leftovers": sum(
            1 for r in rows if r["steps"]["filled"]["state"] == "leftovers"
        ),
        "awaiting_fill": sum(
            1
            for r in rows
            if r["steps"]["ready"]["state"] == "done"
            and r["steps"]["filled"]["state"] == "pending"
        ),
    }
    cap = max(1, min(int(limit or 400), 2000))
    return {
        "ok": True,
        "scope": scope,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "summary": summary,
        "jobs": rows[:cap],
        "truncated": len(rows) > cap,
        "rows_in_scope": len(scoped),
        "basis": (
            "jobs.db metadata only — discovered (URL+JD), ready (resume_path/status), "
            "filled (fill_summary or status_detail parse). LLM-free."
        ),
    }


def load_from_jobs_db(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    import jobs_db

    path = Path(db_path) if db_path is not None else None
    conn = jobs_db.connect_readonly(path, timeout=8.0, busy_timeout_ms=4000)
    try:
        sql = (
            "SELECT id, company, title, status, apply_url, job_url, source, "
            "created_at, updated_at, "
            f"json_extract(payload_json, {', '.join(repr(p) for p in _JSON_PATHS)}) "
            "FROM jobs WHERE COALESCE(status,'') NOT IN ('deleted')"
        )
        jobs: list[dict] = []
        for row in conn.execute(sql):
            job = {
                "id": row[0],
                "company": row[1],
                "title": row[2],
                "status": row[3],
                "apply_url": row[4],
                "job_url": row[5],
                "source": row[6],
                "created_at": row[7],
                "updated_at": row[8],
            }
            try:
                extra = json.loads(row[9]) if row[9] else []
            except (TypeError, ValueError):
                extra = []
            for k, v in zip(_JSON_KEYS, extra):
                job[k] = v
            jobs.append(job)
    finally:
        conn.close()
    return jobs


def load_jobs(read_jobs: Callable[[], dict] | None = None) -> list[dict[str, Any]]:
    try:
        import jobs_db

        if jobs_db.use_jobs_db():
            return load_from_jobs_db()
    except Exception:
        if read_jobs is None:
            raise
    if read_jobs is None:
        return []
    data = read_jobs() or {}
    return [j for j in (data.get("jobs") or []) if isinstance(j, dict)]


def reset_cache() -> None:
    with _cache_lock:
        _cache.clear()


def cached_payload(
    *,
    scope: str = "pipeline",
    limit: int = 400,
    force: bool = False,
    read_jobs: Callable[[], dict] | None = None,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any]:
    key = f"{scope}:{limit}"
    now = clock()
    with _cache_lock:
        entry = _cache.get(key)
        if entry and not force and now - entry["ts"] < CACHE_TTL_S:
            return entry["payload"]
    try:
        jobs = load_jobs(read_jobs)
        payload = build_snapshot(jobs, scope=scope, limit=limit)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    with _cache_lock:
        _cache[key] = {"ts": now, "payload": payload}
    return payload
