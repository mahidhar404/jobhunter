"""LLM-free application funnel from jobs.db (read-only).

Turbo path: one slim SQL scan (status, URLs, checklist fields — no JD bodies)
folded into queue, checklist, and lifecycle counts in a single pass.

Continuous path: cache is keyed by the jobs.db revision. Polls that send
``since=<revision>`` get a tiny unchanged payload until a writer bumps the
store. No LLM, no profile/resume bodies, no network.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable

from application_checklist import _fill_metrics, step_discovered, step_ready
from stats_aggregate import LEGACY_SKIPPED_STATUSES, queue_bucket, _is_needs_url_stub

CACHE_TTL_S = 120.0
POLL_MS = 8000

_LIFECYCLE_ORDER: tuple[tuple[str, str], ...] = (
    ("discovered", "Open (discovered)"),
    ("tailoring", "Tailoring"),
    ("navigating", "Navigating"),
    ("filling", "Filling"),
    ("ready_for_review", "Ready for review"),
    ("applied", "Applied"),
)
_LIFECYCLE_IDS = frozenset(k for k, _ in _LIFECYCLE_ORDER)
_QUEUE_IDS = ("open", "progress", "stuck", "ready", "applied")
_SKIP_STATUSES = LEGACY_SKIPPED_STATUSES | frozenset({"deleted"})

_cache_lock = threading.Lock()
_cache: dict[str, Any] = {}


class _StoreBusy(Exception):
    """jobs.db revision or slim scan could not run before the busy timeout."""


def _pct(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(1000 * num / den) / 10


def _flag_true(value: Any) -> bool:
    if value is True or value == 1:
        return True
    if isinstance(value, str) and value.strip().lower() in ("true", "1"):
        return True
    return False


def _as_dict(value: Any) -> dict | None:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text[:1] in "{[":
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                return None
            if isinstance(parsed, dict):
                return parsed
    return None


def _filled_bucket(job: dict[str, Any]) -> str:
    """done / leftovers / pending — same states as checklist, without hard-leftover walks."""
    if step_ready(job)["state"] != "done":
        return "pending"
    attempted, _filled, leftovers = _fill_metrics(job)
    if not attempted:
        return "pending"
    if leftovers is not None and leftovers > 0:
        return "leftovers"
    return "done"


def _scan(jobs: list[dict[str, Any]]) -> dict[str, Any]:
    queue_counts = {name: 0 for name in _QUEUE_IDS}
    lifecycle = {key: 0 for key in _LIFECYCLE_IDS}
    other = 0
    discovered_done = ready_done = filled_done = filled_leftovers = 0
    checklist_total = 0
    for job in jobs:
        if not isinstance(job, dict):
            continue
        status = job.get("status")
        if status in _SKIP_STATUSES or queue_bucket(status) == "deleted":
            continue
        bucket = queue_bucket(status)
        stub = bucket == "open" and _is_needs_url_stub(job)
        if bucket in queue_counts and not stub:
            queue_counts[bucket] += 1
        if status in _LIFECYCLE_IDS:
            lifecycle[status] += 1
        elif bucket == "open" and not stub:
            lifecycle["discovered"] += 1
        elif bucket == "ready":
            lifecycle["ready_for_review"] += 1
        elif bucket == "applied":
            lifecycle["applied"] += 1
        else:
            other += 1
        checklist_total += 1
        if step_discovered(job)["state"] == "done":
            discovered_done += 1
        if step_ready(job)["state"] == "done":
            ready_done += 1
        filled = _filled_bucket(job)
        if filled in ("done", "leftovers"):
            filled_done += 1
        if filled == "leftovers":
            filled_leftovers += 1
    return {
        "queue_counts": queue_counts,
        "lifecycle": lifecycle,
        "other": other,
        "checklist_total": checklist_total,
        "discovered_done": discovered_done,
        "ready_done": ready_done,
        "filled_done": filled_done,
        "filled_leftovers": filled_leftovers,
    }


def _queue_funnel(counts: dict[str, int]) -> dict[str, Any]:
    rows = [
        {"id": "open", "label": "Open", "count": counts.get("open", 0)},
        {"id": "progress", "label": "In progress", "count": counts.get("progress", 0)},
        {"id": "stuck", "label": "Stuck / CAPTCHA", "count": counts.get("stuck", 0)},
        {"id": "ready", "label": "Ready for review", "count": counts.get("ready", 0)},
        {"id": "applied", "label": "Applied", "count": counts.get("applied", 0)},
    ]
    active = sum(r["count"] for r in rows)
    open_n = rows[0]["count"]
    for row in rows:
        row["share_pct"] = _pct(row["count"], active)
        row["pct_of_open"] = _pct(row["count"], open_n) if open_n else None
    return {
        "rows": rows,
        "active_total": active,
        "note": "Queue buckets match Cases sidebar (stubs without apply URL excluded from open).",
    }


def _checklist_funnel(scan: dict[str, Any]) -> dict[str, Any]:
    total = int(scan["checklist_total"])
    stages = [
        ("discovered", "Discovered (URL + JD)", int(scan["discovered_done"])),
        ("ready", "Resume / post-tailor", int(scan["ready_done"])),
        ("filled", "Fill attempted", int(scan["filled_done"])),
    ]
    rows: list[dict[str, Any]] = []
    for i, (sid, label, count) in enumerate(stages):
        row: dict[str, Any] = {
            "id": sid,
            "label": label,
            "count": count,
            "share_pct": _pct(count, total),
        }
        if i == 0:
            row["step_conversion_pct"] = None
        else:
            prev = stages[i - 1][2]
            row["step_conversion_pct"] = _pct(count, prev) if prev else None
        rows.append(row)
    return {
        "rows": rows,
        "jobs_total": total,
        "with_leftovers": int(scan["filled_leftovers"]),
        "note": "Same three steps as Application checklist — metadata only.",
    }


def _lifecycle_funnel(scan: dict[str, Any]) -> dict[str, Any]:
    counts: dict[str, int] = scan["lifecycle"]
    rows = [{"id": key, "label": label, "count": counts[key]} for key, label in _LIFECYCLE_ORDER]
    other = int(scan["other"])
    if other:
        rows.append({"id": "other", "label": "Other active statuses", "count": other})
    total = sum(r["count"] for r in rows)
    for row in rows:
        row["share_pct"] = _pct(row["count"], total)
    return {
        "rows": rows,
        "status_total": total,
        "note": "Raw status histogram for non-deleted jobs (stuck/blocked roll into other).",
    }


def _headline(
    queue: dict[str, Any],
    checklist: dict[str, Any],
    lifecycle: dict[str, Any],
) -> dict[str, Any]:
    by_id = {r["id"]: r for r in queue.get("rows") or [] if isinstance(r, dict)}
    cl_rows = checklist.get("rows") or []
    lc_rows = lifecycle.get("rows") or []
    filled_row = cl_rows[2] if len(cl_rows) > 2 else {}
    ready_row = cl_rows[1] if len(cl_rows) > 1 else {}
    return {
        "active_jobs": int(queue.get("active_total") or 0),
        "open": int(by_id.get("open", {}).get("count") or 0),
        "in_progress": int(by_id.get("progress", {}).get("count") or 0),
        "stuck": int(by_id.get("stuck", {}).get("count") or 0),
        "ready_for_review": int(by_id.get("ready", {}).get("count") or 0),
        "applied": int(by_id.get("applied", {}).get("count") or 0),
        "checklist_jobs": int(checklist.get("jobs_total") or 0),
        "checklist_ready_pct": ready_row.get("share_pct"),
        "checklist_filled_pct": filled_row.get("share_pct"),
        "checklist_ready_to_filled_pct": filled_row.get("step_conversion_pct"),
        "with_leftovers": int(checklist.get("with_leftovers") or 0),
        "lifecycle_applied": next(
            (int(r.get("count") or 0) for r in lc_rows if r.get("id") == "applied"),
            0,
        ),
    }


def build_payload(
    jobs: list[dict[str, Any]],
    *,
    turbo: bool = False,
    revision: int | None = None,
) -> dict[str, Any]:
    scan = _scan(jobs)
    queue = _queue_funnel(scan["queue_counts"])
    checklist = _checklist_funnel(scan)
    lifecycle = _lifecycle_funnel(scan)
    if turbo:
        basis = (
            "jobs.db slim columns (no JD bodies) — queue, checklist, lifecycle. "
            "Continuous on store revision. LLM-free."
        )
    else:
        basis = "jobs.db stamps + checklist rules — no LLM, no profile/resume bodies."
    payload: dict[str, Any] = {
        "ok": True,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "llm_free": True,
        "continuous": True,
        "turbo": bool(turbo),
        "poll_ms": POLL_MS,
        "headline": _headline(queue, checklist, lifecycle),
        "queue": queue,
        "checklist": checklist,
        "lifecycle": lifecycle,
        "basis": basis,
    }
    if revision is not None:
        payload["revision"] = revision
    return payload


def _skip_sql() -> str:
    labels = ",".join("'" + s + "'" for s in sorted(_SKIP_STATUSES))
    return f"COALESCE(status, '') NOT IN ({labels})"


def load_slim_jobs(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Checklist-sized rows from jobs.db. Does not hydrate JD text."""
    import jobs_db

    path = Path(db_path) if db_path is not None else None
    sql = (
        "SELECT status, apply_url, job_url, source, "
        "json_extract(payload_json, '$.needs_url') AS needs_url, "
        "json_extract(payload_json, '$.jd_incomplete') AS jd_incomplete, "
        "json_extract(payload_json, '$.has_description') AS has_description, "
        "length(trim(COALESCE(json_extract(payload_json, '$.job_description'), ''))) AS jd_len, "
        "json_extract(payload_json, '$.resume_path') AS resume_path, "
        "json_extract(payload_json, '$.status_detail') AS status_detail, "
        "json_extract(payload_json, '$.fill_summary') AS fill_summary "
        f"FROM jobs WHERE {_skip_sql()}"
    )
    conn = jobs_db.connect_readonly(path, timeout=2.0, busy_timeout_ms=1500)
    try:
        try:
            fetched = conn.execute(sql).fetchall()
        except sqlite3.OperationalError as exc:
            if jobs_db.is_sqlite_busy(exc):
                raise _StoreBusy("slim scan busy") from exc
            raise
    finally:
        conn.close()
    jobs: list[dict[str, Any]] = []
    for row in fetched:
        jd_len = int(row["jd_len"] or 0)
        if jd_len >= 40:
            description = "x" * 40
        elif jd_len > 0:
            description = "x" * jd_len
        else:
            description = ""
        resume = row["resume_path"]
        detail = row["status_detail"]
        job: dict[str, Any] = {
            "status": row["status"],
            "apply_url": "" if row["apply_url"] is None else str(row["apply_url"]),
            "job_url": "" if row["job_url"] is None else str(row["job_url"]),
            "source": "" if row["source"] is None else str(row["source"]),
            "job_description": description,
            "resume_path": "" if resume is None else str(resume),
            "status_detail": "" if detail is None else str(detail),
        }
        if _flag_true(row["needs_url"]):
            job["needs_url"] = True
        if _flag_true(row["jd_incomplete"]):
            job["jd_incomplete"] = True
        if _flag_true(row["has_description"]):
            job["has_description"] = True
        summary = _as_dict(row["fill_summary"])
        if summary is not None:
            job["fill_summary"] = summary
        jobs.append(job)
    return jobs


def _db_selected(db_path: Path | None, use_db: bool | None) -> bool:
    if use_db is False:
        return False
    if db_path is not None or use_db is True:
        return True
    try:
        import jobs_db
    except Exception:
        return False
    if jobs_db.jobs_store_mode() == "json":
        return False
    return jobs_db.db_file_exists()


def _revision_of(db_path: Path | None) -> int:
    import jobs_db

    try:
        return int(jobs_db.get_revision(db_path, readonly=True, fast=True))
    except jobs_db.JobsDbBusy as exc:
        raise _StoreBusy("revision busy") from exc


def _unchanged(revision: int, *, turbo: bool) -> dict[str, Any]:
    return {
        "ok": True,
        "unchanged": True,
        "llm_free": True,
        "continuous": True,
        "turbo": turbo,
        "revision": revision,
        "poll_ms": POLL_MS,
    }


def _stale_copy(payload: dict[str, Any]) -> dict[str, Any]:
    out = dict(payload)
    out["stale"] = True
    return out


def _jobs_from_reader(read_jobs: Callable[[], dict] | None) -> list[dict[str, Any]]:
    if read_jobs is None:
        return []
    data = read_jobs() or {}
    if isinstance(data, dict):
        rows = data.get("jobs") or []
    elif isinstance(data, list):
        rows = data
    else:
        rows = []
    return [job for job in rows if isinstance(job, dict)]


def reset_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _cache_key(db_path: Path | None, use_db: bool) -> str:
    if not use_db:
        return "memory"
    if db_path is None:
        return "db:default"
    return f"db:{Path(db_path).resolve()}"


def cached_payload(
    *,
    force: bool = False,
    read_jobs: Callable[[], dict] | None = None,
    clock: Callable[[], float] = time.time,
    since: int | None = None,
    revision: int | None = None,
    db_path: Path | None = None,
    use_db: bool | None = None,
) -> dict[str, Any]:
    """Revision-continuous funnel. ``since`` matches the store revision → unchanged."""
    selected = _db_selected(db_path, use_db)
    key = _cache_key(db_path, selected)
    now = clock()
    rev: int | None
    if selected:
        try:
            rev = _revision_of(db_path)
        except _StoreBusy:
            with _cache_lock:
                entry = _cache.get(key)
            if entry:
                return _stale_copy(entry["payload"])
            return {"ok": False, "error": "JobsDbBusy", "llm_free": True, "continuous": True}
    else:
        rev = revision

    with _cache_lock:
        entry = _cache.get(key)
        if entry and not force:
            same_rev = rev is not None and entry.get("revision") == rev
            fresh = now - entry["ts"] < CACHE_TTL_S
            if same_rev or (rev is None and fresh):
                if since is not None and rev is not None and since == rev:
                    cached_body = entry["payload"]
                    return _unchanged(rev, turbo=bool(cached_body.get("turbo")))
                return entry["payload"]

    try:
        if selected:
            jobs = load_slim_jobs(db_path)
            payload = build_payload(jobs, turbo=True, revision=rev)
        else:
            payload = build_payload(_jobs_from_reader(read_jobs), turbo=False, revision=rev)
    except _StoreBusy:
        with _cache_lock:
            entry = _cache.get(key)
        if entry:
            return _stale_copy(entry["payload"])
        return {"ok": False, "error": "JobsDbBusy", "llm_free": True, "continuous": True}
    except Exception as exc:
        with _cache_lock:
            entry = _cache.get(key)
        if entry and not force:
            return _stale_copy(entry["payload"])
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "llm_free": True}
    with _cache_lock:
        _cache[key] = {"ts": now, "revision": rev, "payload": payload}
    return payload
