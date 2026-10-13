#!/usr/bin/env python3
"""Per-batch post-merge pipeline for continuous poll (N new jobs only).

After a poll source merge that adds N jobs: the rows are already Open.
Apply-URL resolve does not run on this tick — the drip resolver fetches
Apply URL and JD later, then prunes if that new page matches a rule.
JD backfill → tag → prune → linkedin_enrich → adzuna_enrich still run for
those IDs (JD deferred off the tick by default). Never-submit; soft-skip on
429/CAPTCHA.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
LOGS = ROOT / "logs"
DEFERRED_LOG = LOGS / "poll_batch_deferred.log"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

_ADDED_ID_RE = re.compile(r"\badded_id:\s*(\S+)")


def poll_batch_pipeline_enabled() -> bool:
    raw = (os.environ.get("JOBHUNTER_POLL_BATCH_PIPELINE") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def poll_jd_defer_enabled() -> bool:
    """When on, JD backfill (+ tag/prune that need JD) run off the poll tick.

    Apply-URL resolve never runs here. The drip handles it. Opt out of JD
    defer with ``JOBHUNTER_POLL_DEFER_JD=0``.
    """
    raw = (os.environ.get("JOBHUNTER_POLL_DEFER_JD") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _python_bin() -> str:
    from jobhunter.platform.paths import python_bin as _jh_python_bin

    return str(_jh_python_bin())


def spawn_deferred_enrichment(job_ids: list[str]) -> dict[str, Any]:
    """Spawn JD → tag → prune → linkedin/adzuna enrich in a detached subprocess."""
    ids = [str(x) for x in job_ids if x]
    if not ids:
        return {"deferred": False, "n": 0}
    LOGS.mkdir(parents=True, exist_ok=True)
    cmd = [
        _python_bin(),
        "-u",
        str(SCRIPTS / "poll_batch_pipeline.py"),
        "--ids",
        *ids,
        "--enrichment-only",
    ]
    log_file = open(DEFERRED_LOG, "a", encoding="utf-8")
    try:
        from jobhunter.platform.spawn import hidden_child_kwargs

        proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            stdout=log_file,
            stderr=subprocess.STDOUT,
            **hidden_child_kwargs(),
        )
    except OSError as e:
        return {"deferred": False, "error": str(e), "n": len(ids)}
    finally:
        # The detached child inherits its descriptor; the poll parent must
        # close its copy or every deferred batch leaks one FD in the poller.
        log_file.close()
    _log(f"deferred enrichment pid={proc.pid} n={len(ids)}")
    return {"deferred": True, "pid": proc.pid, "n": len(ids), "log": str(DEFERRED_LOG)}


def parse_added_job_ids(text: str | None) -> list[str]:
    """Extract ``added_id: <id>`` lines from write_discovered_jobs stdout."""
    if not text:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for m in _ADDED_ID_RE.finditer(text):
        jid = (m.group(1) or "").strip()
        if jid and jid not in seen:
            seen.add(jid)
            out.append(jid)
    return out


def _log(msg: str) -> None:
    print(f"poll_batch: {msg}", flush=True)


def backfill_jd_for_ids(job_ids: list[str], *, force: bool = True) -> dict[str, Any]:
    """Fetch missing JDs for the given job ids only."""
    if not job_ids:
        return {"ok": True, "attempted": 0, "filled": 0}
    try:
        import backfill_missing_jds as bj
        from jobs_lock import locked_jobs_for_write
    except Exception as e:
        return {"ok": False, "error": f"import: {e}"}

    want = {str(x) for x in job_ids if x}
    filled = 0
    attempted = 0
    errors: list[str] = []
    try:
        with locked_jobs_for_write() as data:
            for job in data.get("jobs") or []:
                jid = str(job.get("id") or "")
                if jid not in want:
                    continue
                # Defer LinkedIn / Adzuna pending rows to last-stage *_enrich.
                if job.get("linkedin_auto_enrich_pending") and not job.get(
                    "linkedin_auto_enrich_at"
                ):
                    continue
                if job.get("adzuna_auto_enrich_pending") and not job.get(
                    "adzuna_auto_enrich_at"
                ):
                    continue
                if not force and not bj.needs_jd(job):
                    continue
                attempted += 1
                try:
                    result = bj.fetch_jd_for_job_record(job, force=force)
                except Exception as e:
                    err = str(e).lower()
                    if "429" in err or "captcha" in err or "rate" in err:
                        errors.append(f"backoff:{jid}:{e}")
                        _log(f"JD backoff on {jid}: {e}")
                        break
                    errors.append(f"{jid}:{e}")
                    continue
                if not result.get("ok"):
                    reason = str(result.get("reason") or result.get("error") or "")
                    if any(x in reason.lower() for x in ("429", "captcha", "rate")):
                        errors.append(f"backoff:{jid}:{reason}")
                        break
                    continue
                text = result.get("text")
                if text:
                    prune = bj.apply_jd_fields(job, text)
                    if prune:
                        # apply_jd_fields may mark deleted — count as filled+pruned
                        pass
                    filled += 1
    except Exception as e:
        return {"ok": False, "error": str(e), "attempted": attempted, "filled": filled}
    return {
        # A partial fill is still a backoff: report it so callers/ops can
        # distinguish incomplete enrichment from a fully successful batch.
        "ok": not any(str(e).startswith("backoff:") for e in errors),
        "attempted": attempted,
        "filled": filled,
        "errors": errors[:5],
    }


def resolve_apply_urls_for_ids(job_ids: list[str]) -> dict[str, Any]:
    if not job_ids:
        return {"ok": True, "resolved": 0}
    try:
        import resolve_apply_urls as rau
    except Exception as e:
        return {"ok": False, "error": f"import resolve_apply_urls: {e}"}
    try:
        result = rau.resolve_discovery_apply_urls(job_ids=set(job_ids))
        if isinstance(result, dict):
            return {"ok": True, **{k: result.get(k) for k in ("resolved", "skipped", "failed") if k in result}}
        return {"ok": True, "result": result}
    except Exception as e:
        err = str(e).lower()
        if "429" in err or "captcha" in err:
            _log(f"resolve backoff: {e}")
            return {"ok": False, "error": f"backoff:{e}", "backoff": True}
        return {"ok": False, "error": str(e)}


def tag_jobs_for_ids(job_ids: list[str]) -> dict[str, Any]:
    """Stamp yoe / work_mode / clearance / salary for specific discovered jobs."""
    if not job_ids:
        return {"ok": True, "changed": 0}
    want = {str(x) for x in job_ids if x}
    try:
        from discovery_filters import (
            detect_work_mode,
            detect_work_mode_fallback,
            extract_min_required_yoe,
            extract_min_required_yoe_fallback,
            stamp_clearance_us_person_tags,
        )
        from jobs_lock import locked_jobs_for_write
        from datetime import datetime, timezone
    except Exception as e:
        return {"ok": False, "error": str(e)}

    def _desc(job: dict) -> str:
        d = (job.get("job_description") or "").strip()
        if d:
            return d
        try:
            from backfill_missing_jds import stored_jd_text
            return (stored_jd_text(job) or "").strip()
        except Exception:
            return ""

    changed = 0
    now = datetime.now(timezone.utc).isoformat()
    try:
        with locked_jobs_for_write() as data:
            for job in data.get("jobs") or []:
                jid = str(job.get("id") or "")
                if jid not in want or job.get("status") != "discovered":
                    continue
                desc = _desc(job)
                title = job.get("title") or ""
                location = job.get("location") or ""
                touched = False
                if desc:
                    mode = detect_work_mode(title=title, location=location, description=desc)
                    if mode and mode != job.get("work_mode"):
                        job["work_mode"] = mode
                        touched = True
                    yoe = extract_min_required_yoe(title=title, description=desc)
                    if yoe is not None and yoe != job.get("min_yoe"):
                        job["min_yoe"] = yoe
                        touched = True
                    if job.get("min_yoe") is None:
                        yoe_fb = extract_min_required_yoe_fallback(title=title, description=desc)
                        if yoe_fb is not None and yoe_fb != job.get("min_yoe_fallback"):
                            job["min_yoe_fallback"] = yoe_fb
                            touched = True
                    if job.get("work_mode") in (None, "unknown"):
                        mode_fb = detect_work_mode_fallback(
                            title=title, location=location, description=desc,
                        )
                        if mode_fb and mode_fb != job.get("work_mode_fallback"):
                            job["work_mode_fallback"] = mode_fb
                            touched = True
                    tags = stamp_clearance_us_person_tags(
                        title=title,
                        company=job.get("company"),
                        location=location,
                        description=desc,
                        url=job.get("apply_url") or job.get("job_url"),
                        job_type=job.get("job_type"),
                    )
                    for k, v in tags.items():
                        if job.get(k) != v:
                            job[k] = v
                            touched = True
                if touched:
                    job["updated_at"] = now
                    changed += 1
    except Exception as e:
        return {"ok": False, "error": str(e), "changed": changed}
    return {"ok": True, "changed": changed}


def prune_jobs_for_ids(job_ids: list[str]) -> dict[str, Any]:
    """Apply rule-based prune to specific discovered jobs only."""
    if not job_ids:
        return {"ok": True, "moved": 0}
    want = {str(x) for x in job_ids if x}
    try:
        from discovery_filters import (
            auto_delete_reason,
            job_stamp_requires_excessive_yoe,
            not_relevant_prune_reason,
            stamp_clearance_us_person_tags,
        )
        from discovery_complete import (
            ALWAYS_ON_PRUNE_REASONS,
            POST_INGEST_EVENT_PRUNE_REASONS,
        )
        from jobs_lock import locked_jobs_for_write
        from datetime import datetime, timezone
    except Exception as e:
        return {"ok": False, "error": str(e)}

    # ID-scoped post-JD prune: JD-dependent + contract; title/location/stale
    # already applied at ingest / daily ET.
    enabled = set(POST_INGEST_EVENT_PRUNE_REASONS) | {"contract"}
    # Keep always-on excessive_yoe in the enabled set (it's JD-dependent).
    enabled |= {"excessive_yoe"} & set(ALWAYS_ON_PRUNE_REASONS)
    moved = 0
    by_reason: dict[str, int] = {}
    now = datetime.now(timezone.utc).isoformat()
    to_block: list[dict] = []

    def _desc(job: dict) -> str:
        d = (job.get("job_description") or "").strip()
        if d:
            return d
        try:
            from backfill_missing_jds import stored_jd_text
            return (stored_jd_text(job) or "").strip()
        except Exception:
            return ""

    try:
        regions = None
        try:
            # Optional; prune works without region context.
            from discovery_settings import enabled_discovery_regions  # type: ignore
            regions = enabled_discovery_regions()
        except Exception:
            regions = None
        with locked_jobs_for_write() as data:
            for job in data.get("jobs") or []:
                jid = str(job.get("id") or "")
                if jid not in want or job.get("status") != "discovered":
                    continue
                desc = _desc(job)
                tags = stamp_clearance_us_person_tags(
                    title=job.get("title"),
                    company=job.get("company"),
                    location=job.get("location"),
                    description=desc,
                    url=job.get("apply_url") or job.get("job_url"),
                    job_type=job.get("job_type"),
                )
                for k, v in tags.items():
                    job[k] = v
                kwargs = dict(
                    title=job.get("title"),
                    location=job.get("location"),
                    company=job.get("company"),
                    description=desc,
                    url=job.get("apply_url") or job.get("job_url"),
                    job_type=job.get("job_type"),
                )
                if regions is not None:
                    kwargs["regions"] = regions
                kwargs["date_posted"] = job.get("date_posted")
                try:
                    reason = auto_delete_reason(**kwargs)
                except TypeError:
                    kwargs.pop("regions", None)
                    kwargs.pop("date_posted", None)
                    reason = auto_delete_reason(**kwargs)
                # Ingest-static / daily-stale: not re-applied on post-JD id prune.
                if reason in (
                    "management_track",
                    "non_us_location",
                    "stale_listing",
                ):
                    reason = None
                if (
                    not reason
                    and "excessive_yoe" in enabled
                    and job_stamp_requires_excessive_yoe(job)
                ):
                    reason = "excessive_yoe"
                if (
                    not reason
                    and "not_relevant" in enabled
                ):
                    reason = not_relevant_prune_reason(
                        title=job.get("title"),
                        description=desc,
                    )
                if reason == "contract" or reason in enabled:
                    job["status"] = "deleted"
                    job["deleted_reason"] = reason
                    job["deleted_at"] = now
                    job["status_detail"] = f"Pruned at poll ingest ({reason})."
                    moved += 1
                    by_reason[reason] = by_reason.get(reason, 0) + 1
                    to_block.append({
                        "id": job.get("id"),
                        "company": job.get("company"),
                        "title": job.get("title"),
                        "apply_url": job.get("apply_url"),
                        "job_url": job.get("job_url"),
                        "alternate_urls": list(job.get("alternate_urls") or []),
                    })
    except Exception as e:
        return {"ok": False, "error": str(e), "moved": moved, "by_reason": by_reason}
    if to_block:
        try:
            from blocked_urls import block_deleted_job
        except Exception:
            block_deleted_job = None
        if block_deleted_job is not None:
            for snap in to_block:
                try:
                    block_deleted_job(snap, keep_tombstone=True)
                except TypeError:
                    try:
                        block_deleted_job(snap)
                    except Exception:
                        pass
                except Exception:
                    pass
    return {"ok": True, "moved": moved, "by_reason": by_reason}



def enrich_linkedin_for_ids(job_ids: list[str]) -> dict[str, Any]:
    """Last-stage LinkedIn Resolve & Fetch for newly added ids only."""
    try:
        from linkedin_auto_enrich import enrich_linkedin_ids
    except Exception as e:
        return {"ok": False, "error": f"import: {e}"}
    try:
        return enrich_linkedin_ids(job_ids)
    except Exception as e:
        return {"ok": False, "error": str(e)}


def enrich_adzuna_for_ids(job_ids: list[str]) -> dict[str, Any]:
    """Last-stage Adzuna Resolve & Fetch for newly added ids only."""
    try:
        from adzuna_auto_enrich import enrich_adzuna_ids
    except Exception as e:
        return {"ok": False, "error": f"import: {e}"}
    try:
        return enrich_adzuna_ids(job_ids)
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _run_resolve_step(ids: list[str], summary: dict[str, Any], log: Callable[[str], None]) -> bool:
    """Do not resolve on the poll tick. Jobs are already Open; the drip resolves.

    ``ids`` is unused on purpose — ingest must not wait on Apply-URL resolve
    for any source. Fast HTTP in the drip still returns immediately.
    """
    del ids  # ingest does not block on resolve
    summary["resolve"] = {"skipped": True, "reason": "drip"}
    log("resolve skipped (drip handles Apply URL)")
    return True


def run_poll_batch_pipeline(
    job_ids: list[str],
    *,
    do_jd: bool = True,
    do_resolve: bool = True,
    do_tag: bool = True,
    do_prune: bool = True,
    defer_jd: bool | None = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Run JD → tag → prune for new job ids. Resolve is the drip, not this tick."""
    log = log or _log
    ids = [str(x) for x in job_ids if x]
    summary: dict[str, Any] = {"job_ids": ids, "n": len(ids)}
    if not ids:
        return summary
    if not poll_batch_pipeline_enabled():
        summary["skipped"] = "JOBHUNTER_POLL_BATCH_PIPELINE=0"
        return summary

    use_defer = defer_jd if defer_jd is not None else poll_jd_defer_enabled()

    # LinkedIn/Adzuna shells need ATS apply URLs before JD extract can succeed.
    if do_resolve:
        if not _run_resolve_step(ids, summary, log):
            return summary
        do_resolve = False

    if use_defer and do_jd:
        summary["deferred_enrichment"] = spawn_deferred_enrichment(ids)
        do_jd = False
        do_tag = False
        do_prune = False

    log(f"pipeline start n={len(ids)} defer_jd={use_defer and bool(summary.get('deferred_enrichment'))}")
    if do_jd:
        summary["backfill_jd"] = backfill_jd_for_ids(ids)
        log(f"jd {summary['backfill_jd']}")
        if summary["backfill_jd"].get("errors"):
            # Continue to tag/prune for jobs that already have JDs.
            pass
    if do_tag:
        summary["tag"] = tag_jobs_for_ids(ids)
        log(f"tag {summary['tag']}")
    if do_prune:
        summary["prune"] = prune_jobs_for_ids(ids)
        log(f"prune {summary['prune']}")
        # LAST stage before Open — only after prune on this process path.
        # When JD/tag/prune are deferred, the child runs enrich after prune.
        summary["linkedin_enrich"] = enrich_linkedin_for_ids(ids)
        log(f"linkedin_enrich {summary['linkedin_enrich']}")
        summary["adzuna_enrich"] = enrich_adzuna_for_ids(ids)
        log(f"adzuna_enrich {summary['adzuna_enrich']}")
    log(f"pipeline done n={len(ids)}")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Per-batch poll enrichment pipeline")
    parser.add_argument("--ids", nargs="+", required=True, help="Job ids to process")
    parser.add_argument(
        "--enrichment-only",
        action="store_true",
        help="JD + tag + prune + linkedin/adzuna enrich (deferred; no resolve)",
    )
    parser.add_argument("--no-jd", action="store_true")
    parser.add_argument("--no-resolve", action="store_true")
    parser.add_argument("--no-tag", action="store_true")
    parser.add_argument("--no-prune", action="store_true")
    args = parser.parse_args(argv)
    if args.enrichment_only:
        summary = run_poll_batch_pipeline(
            args.ids,
            do_jd=True,
            do_resolve=False,
            do_tag=True,
            do_prune=True,
            defer_jd=False,
        )
    else:
        summary = run_poll_batch_pipeline(
            args.ids,
            do_jd=not args.no_jd,
            do_resolve=not args.no_resolve,
            do_tag=not args.no_tag,
            do_prune=not args.no_prune,
            defer_jd=False,
        )
    print(json.dumps(summary, default=str), flush=True)
    ok = summary.get("skipped") or summary.get("stopped_early") is None
    if summary.get("deferred_enrichment", {}).get("error"):
        ok = False
    for phase in (
        "backfill_jd",
        "resolve",
        "tag",
        "prune",
        "linkedin_enrich",
        "adzuna_enrich",
    ):
        part = summary.get(phase)
        if isinstance(part, dict) and part.get("ok") is False and not part.get("skipped"):
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
