#!/usr/bin/env python3
"""Last-stage LinkedIn Resolve & Fetch for newly written Open candidates.

After dedup / merge / prune (not earlier): if a *new* LinkedIn job still needs
JD or an external apply URL, run ``run_enrich`` once (LinkedIn JD first, ATS
fallback, auth Easy Apply soft-delete). Existing Open LinkedIn rows are never
selected — only jobs stamped ``linkedin_auto_enrich_pending`` at write time.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any


PENDING_KEY = "linkedin_auto_enrich_pending"
AT_KEY = "linkedin_auto_enrich_at"


def linkedin_auto_enrich_enabled() -> bool:
    """Default on. Opt out with ``JOBHUNTER_LINKEDIN_AUTO_ENRICH=0``."""
    v = (os.environ.get("JOBHUNTER_LINKEDIN_AUTO_ENRICH") or "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def is_linkedin_job(job: dict | None) -> bool:
    if not isinstance(job, dict):
        return False
    site = str(job.get("site") or "").strip().lower()
    if site == "linkedin":
        return True
    for name in job.get("source_names") or []:
        if str(name or "").strip().lower() == "linkedin":
            return True
    source = str(job.get("source") or "").strip().lower()
    if source == "linkedin":
        return True
    try:
        from linkedin_resolve_apply import job_linkedin_url
    except ImportError:
        return False
    return bool(job_linkedin_url(job))


def linkedin_missing_jd(job: dict) -> bool:
    if job.get("jd_incomplete"):
        return True
    try:
        from backfill_missing_jds import needs_jd
    except ImportError:
        text = str(job.get("job_description") or "").strip()
        return len(text) < 200
    return bool(needs_jd(job))


def linkedin_unresolved_external_url(job: dict) -> bool:
    """True when apply URL is still LinkedIn / unresolved (needs Resolve)."""
    if job.get("unresolved_apply_url"):
        return True
    try:
        import resolve_apply_urls as rau
    except ImportError:
        apply = str(job.get("apply_url") or "").strip().lower()
        return "linkedin.com" in apply
    if rau.is_easy_apply_job(job):
        return False
    if rau.apply_url_still_linkedin(job):
        return True
    return bool(rau.needs_apply_resolution(job))


def linkedin_job_needs_enrich(job: dict | None) -> bool:
    """Missing JD or unresolved external/ATS apply URL."""
    if not isinstance(job, dict):
        return False
    if not is_linkedin_job(job):
        return False
    try:
        import resolve_apply_urls as rau

        if rau.is_easy_apply_job(job):
            return False
    except ImportError:
        pass
    return linkedin_missing_jd(job) or linkedin_unresolved_external_url(job)


def should_stamp_pending_on_write(job: dict | None) -> bool:
    """Stamp only brand-new LinkedIn rows that still need enrich."""
    if not linkedin_auto_enrich_enabled():
        return False
    if not isinstance(job, dict):
        return False
    if str(job.get("status") or "").strip().lower() != "discovered":
        return False
    return linkedin_job_needs_enrich(job)


def should_auto_enrich_linkedin_job(job: dict | None) -> bool:
    """Gate for last-stage auto Resolve & Fetch (new pending jobs only)."""
    if not linkedin_auto_enrich_enabled():
        return False
    if not isinstance(job, dict):
        return False
    if not job.get(PENDING_KEY):
        return False
    if job.get(AT_KEY):
        return False
    status = str(job.get("status") or "").strip().lower()
    if status in ("deleted", "merged", "applied", "blocked_captcha"):
        return False
    if status and status != "discovered":
        return False
    return linkedin_job_needs_enrich(job)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def mark_enrich_attempted(job_id: str, *, result: dict | None = None) -> None:
    """Clear pending and stamp once — never auto-retry / never backfill."""
    from jobs_lock import locked_job_for_write

    now = _now_iso()
    with locked_job_for_write(str(job_id)) as job:
        if not job:
            return
        job.pop(PENDING_KEY, None)
        job[AT_KEY] = now
        if isinstance(result, dict):
            reason = str(result.get("reason") or result.get("deleted_reason") or "")
            if reason:
                job["linkedin_auto_enrich_reason"] = reason[:120]
        job["updated_at"] = now


def enrich_linkedin_job_once(job_id: str) -> dict[str, Any]:
    """Run Resolve & Fetch once; Easy Apply prune lives inside run_enrich."""
    from jobhunter import tasks

    snap = tasks._read_job(str(job_id))  # noqa: SLF001
    if snap is None:
        return {"ok": False, "error": "not found", "skipped": True}
    if not should_auto_enrich_linkedin_job(snap):
        if snap.get(PENDING_KEY) and not snap.get(AT_KEY):
            mark_enrich_attempted(str(job_id), result={"reason": "not_needed"})
        return {"ok": True, "skipped": True, "reason": "gate"}

    code, body = tasks.run_enrich(str(job_id), {"force": False, "write": True})
    out = dict(body) if isinstance(body, dict) else {"ok": code == 200}
    out.setdefault("ok", code == 200 and not out.get("error"))
    out["http_status"] = code
    mark_enrich_attempted(str(job_id), result=out)
    return out


def _jobs_for_ids(ids: list[str]) -> list[dict]:
    """Rows for these ids only. Never hydrates the full jobs store."""
    wanted = [str(x) for x in ids if x]
    if not wanted:
        return []
    try:
        from jobs_lock import use_jobs_db
        import jobs_db

        if use_jobs_db():
            try:
                return jobs_db.get_jobs_by_ids(wanted, readonly=True, fast=True)
            except Exception:
                out: list[dict] = []
                for jid in wanted:
                    try:
                        job = jobs_db.get_job(jid, readonly=True)
                    except Exception:
                        job = None
                    if isinstance(job, dict):
                        out.append(job)
                return out
    except Exception:
        pass
    from jobs_lock import locked_jobs_for_read

    want = set(wanted)
    with locked_jobs_for_read() as data:
        return [
            j
            for j in (data.get("jobs") or [])
            if isinstance(j, dict) and str(j.get("id") or "") in want
        ]


def _newest_first_key(job: dict) -> tuple:
    for key in (
        "created_at",
        "discovered_at",
        "first_seen",
        "first_seen_at",
        "date_posted",
        "updated_at",
    ):
        raw = str((job or {}).get(key) or "").strip()
        if not raw:
            continue
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return (-dt.timestamp(), str((job or {}).get("id") or ""))
        except ValueError:
            continue
    return (float("inf"), str((job or {}).get("id") or ""))


def enrich_linkedin_ids(job_ids: list[str]) -> dict[str, Any]:
    """Last-stage enrich for a batch of newly added ids (poll / completion)."""
    ids = [str(x) for x in job_ids if x]
    summary: dict[str, Any] = {
        "ok": True,
        "attempted": 0,
        "enriched": 0,
        "pruned_easy_apply": 0,
        "pruned_closed_posting": 0,
        "skipped": 0,
        "errors": [],
    }
    if not linkedin_auto_enrich_enabled() or not ids:
        summary["skipped"] = len(ids)
        return summary

    eligible_jobs: list[dict] = []
    for job in _jobs_for_ids(ids):
        jid = str(job.get("id") or "")
        if jid and should_auto_enrich_linkedin_job(job):
            eligible_jobs.append(job)
    eligible_jobs.sort(key=_newest_first_key)
    candidates = [str(job.get("id") or "") for job in eligible_jobs]

    summary["skipped"] = len(ids) - len(candidates)
    for jid in candidates:
        summary["attempted"] += 1
        try:
            out = enrich_linkedin_job_once(jid)
        except Exception as exc:  # pragma: no cover
            summary["errors"].append(f"{jid}:{exc}")
            summary["ok"] = False
            continue
        if out.get("skipped"):
            summary["skipped"] += 1
            continue
        if out.get("deleted_reason") == "closed_posting" or out.get("reason") == "closed_posting":
            summary["pruned_closed_posting"] += 1
            continue
        if out.get("pruned") or out.get("deleted_reason") == "easy_apply":
            summary["pruned_easy_apply"] += 1
            continue
        if out.get("captcha") or out.get("reason") == "blocked_captcha":
            summary["errors"].append(f"{jid}:blocked_captcha")
            continue
        if out.get("ok"):
            summary["enriched"] += 1
        elif out.get("error"):
            summary["errors"].append(f"{jid}:{out.get('error')}")
    if summary["errors"]:
        summary["errors"] = summary["errors"][:8]
    return summary
