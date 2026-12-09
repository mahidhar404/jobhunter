"""LLM-free applicant dashboard payload — checklist, ATS difficulty, aging alerts.

Read-only over job dicts (jobs.db via ``application_checklist.load_jobs``).
No network, no LLM, no profile/resume/log reads.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

from application_checklist import build_snapshot, load_jobs
from stats_aggregate import aggregate_stats, queue_bucket, _is_needs_url_stub

import market_stats

CACHE_TTL_S = 120.0
AGING_DAYS = (14, 30, 90)
_ACTIVE_BUCKETS = frozenset({"open", "progress", "ready", "stuck"})

_cache_lock = threading.Lock()
_cache: dict[str, Any] = {}


def _as_utc(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _age_days(job: dict, *, now: datetime) -> int | None:
    dt = _as_utc(job.get("created_at"))
    if dt is None:
        return None
    return max(0, (now - dt).days)


def _active_open(job: dict) -> bool:
    if not isinstance(job, dict):
        return False
    b = queue_bucket(job.get("status"))
    return b == "open" and not _is_needs_url_stub(job)


def _active_pipeline(job: dict) -> bool:
    if not isinstance(job, dict):
        return False
    return queue_bucket(job.get("status")) in _ACTIVE_BUCKETS and not _is_needs_url_stub(job)


def _job_row(job: dict, *, age_days: int | None = None) -> dict[str, Any]:
    return {
        "id": job.get("id"),
        "company": job.get("company"),
        "title": job.get("title"),
        "status": job.get("status"),
        "age_days": age_days,
    }


def build_aging_alerts(
    jobs: list[dict[str, Any]],
    *,
    now: datetime | None = None,
    sample_limit: int = 8,
) -> dict[str, Any]:
    """Open-queue aging from ``created_at`` (matches ``/api/stats`` open_aging)."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    sample_limit = max(1, min(int(sample_limit), 40))

    open_jobs = [j for j in jobs if _active_open(j)]
    n_open = len(open_jobs)
    n_dated = 0
    buckets: dict[int, list[dict[str, Any]]] = {d: [] for d in AGING_DAYS}
    alerts: list[dict[str, Any]] = []

    for job in open_jobs:
        age = _age_days(job, now=now)
        if age is None:
            continue
        n_dated += 1
        row = _job_row(job, age_days=age)
        for threshold in AGING_DAYS:
            if age >= threshold:
                buckets[threshold].append(row)

    for threshold in sorted(AGING_DAYS, reverse=True):
        rows = buckets[threshold]
        if not rows:
            continue
        rows.sort(key=lambda r: (-(r["age_days"] or 0), str(r.get("company") or "").lower(), str(r.get("id") or "")))
        level = "warn" if threshold >= 30 else "info"
        alerts.append({
            "kind": "open_aging",
            "level": level,
            "threshold_days": threshold,
            "count": len(rows),
            "share_pct": round(100 * len(rows) / n_open, 1) if n_open else None,
            "message": (
                f"{len(rows)} open job(s) have been in queue ≥ {threshold} days since discovery "
                f"({round(100 * len(rows) / n_open, 1) if n_open else 0}% of open)."
            ),
            "sample": rows[:sample_limit],
        })

    stats_aging = aggregate_stats(jobs, now=now).get("open_aging") or {}
    return {
        "n_open": n_open,
        "n_dated": n_dated,
        "dated_coverage_pct": round(100 * n_dated / n_open, 1) if n_open else None,
        "thresholds_days": list(AGING_DAYS),
        "counts": stats_aging,
        "alerts": alerts,
        "basis": "Open queue age = days since created_at (UTC); undated rows excluded from alerts.",
        "note": "Advisory only — old discovery date does not mean the posting is dead; cross-check posting date.",
    }


def build_ats_difficulty(
    jobs: list[dict[str, Any]],
    *,
    limit: int = 15,
) -> dict[str, Any]:
    """ATS apply difficulty for active pipeline jobs (apply URL host classification)."""
    limit = max(1, min(int(limit), 50))
    pool = [j for j in jobs if _active_pipeline(j)]
    ease = market_stats.build_apply_ease(pool, top_n=12, hardest_n=limit)
    hardest = ease.get("hardest_jobs") or []
    return {
        "n_pipeline": len(pool),
        "coverage_pct": ease.get("coverage_pct"),
        "median_ease": ease.get("median_ease"),
        "mean_ease": ease.get("mean_ease"),
        "by_tier": ease.get("by_tier") or [],
        "by_ats": ease.get("by_ats") or [],
        "hardest_jobs": hardest,
        "note": ease.get("note") or "Static ease scores from apply-URL ATS host — not a fill outcome.",
    }


def build_checklist_summary(
    jobs: list[dict[str, Any]],
    *,
    scope: str = "pipeline",
    limit: int = 12,
) -> dict[str, Any]:
    snap = build_snapshot(jobs, scope=scope, limit=limit)
    return {
        "scope": snap.get("scope"),
        "summary": snap.get("summary"),
        "jobs": snap.get("jobs") or [],
        "truncated": snap.get("truncated"),
        "rows_in_scope": snap.get("rows_in_scope"),
        "basis": snap.get("basis"),
    }


def build_payload(
    jobs: list[dict[str, Any]],
    *,
    scope: str = "pipeline",
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    checklist = build_checklist_summary(jobs, scope=scope)
    aging = build_aging_alerts(jobs, now=now)
    ats = build_ats_difficulty(jobs)
    return {
        "ok": True,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "llm_free": True,
        "checklist": checklist,
        "aging": aging,
        "ats": ats,
        "filter_presets_key": "jh.ops_filter_presets.v1",
        "basis": "jobs.db metadata — checklist steps, ATS host tables, open-queue discovery age.",
    }


def reset_cache() -> None:
    with _cache_lock:
        _cache.clear()


def cached_payload(
    *,
    scope: str = "pipeline",
    force: bool = False,
    read_jobs: Callable[[], dict] | None = None,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any]:
    key = f"dashboard:{scope}"
    now = clock()
    with _cache_lock:
        entry = _cache.get(key)
        if entry and not force and now - entry["ts"] < CACHE_TTL_S:
            return entry["payload"]
    try:
        jobs = load_jobs(read_jobs)
        payload = build_payload(jobs, scope=scope)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    with _cache_lock:
        _cache[key] = {"ts": now, "payload": payload}
    return payload
