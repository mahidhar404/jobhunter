"""Worker-side JD / resolve / enrich. Never imported by web at module load.

No CAPTCHA solve. No submit. No profile/credentials reads.
"""

from __future__ import annotations

import html
import re
import sys
from typing import Any

from jobhunter.platform.paths import repo_root

_ROOT = repo_root()
_SCRIPTS = _ROOT / "scripts"
_DASH = _ROOT / "dashboard"
for _p in (_SCRIPTS, _DASH):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def _safe_jd_text(text: str) -> str:
    if not text:
        return ""
    out = html.unescape(str(text))
    if "<" in out and ">" in out:
        out = re.sub(r"<[^>]+>", "", out)
    return out.strip()


def _slim(job: dict[str, Any]) -> dict[str, Any]:
    try:
        from jobs_list import slim_job_for_list

        return slim_job_for_list(job)
    except Exception:
        skip = {"job_description", "timeline", "qa_log"}
        return {k: v for k, v in job.items() if k not in skip}


def _read_job(job_id: str) -> dict[str, Any] | None:
    from jobs_lock import locked_jobs_for_read

    with locked_jobs_for_read() as data:
        for job in data.get("jobs") or []:
            if str(job.get("id") or "") == str(job_id):
                return dict(job)
    return None


def _write_jd_to_job(job_id: str, text: str) -> dict[str, Any] | None:
    """Persist jd_full + stamps. Returns slim job or None if missing."""
    from datetime import datetime, timezone

    import backfill_missing_jds as bfm
    from jobs_lock import locked_jobs_for_write

    cleaned = (text or "").strip()
    if not cleaned:
        return None
    with locked_jobs_for_write() as data:
        job = next(
            (j for j in data.get("jobs") or [] if str(j.get("id")) == str(job_id)),
            None,
        )
        if job is None:
            return None
        bfm.write_full_description(job_id, cleaned)
        bfm.apply_jd_fields(job, cleaned)
        job.pop("jd_fetch_status", None)
        job.pop("jd_fetch_reason", None)
        job.pop("jd_fetch_message", None)
        job.pop("jd_fetch_at", None)
        job["updated_at"] = datetime.now(timezone.utc).isoformat()
        return _slim(job)


def _persist_linkedin_listing(job_id: str, listing: dict[str, Any]) -> dict[str, Any] | None:
    """Write apply URL + JD from a LinkedIn listing extract. No ATS crawl."""
    out_job = None
    apply_url = str(listing.get("apply_url") or "").strip()
    if apply_url and str(listing.get("confidence") or "") == "high":
        try:
            import resolve_apply_urls as rau

            scored = {
                "confidence": "high",
                "url": apply_url,
                "reason": listing.get("reason") or "linkedin_apply_href",
                "method": listing.get("method")
                or listing.get("jd_method")
                or "linkedin_listing",
                "score": listing.get("score") or 1.0,
                "captcha": False,
            }
            for key in ("date_posted", "date_posted_fallback", "date_posted_source"):
                if listing.get(key):
                    scored[key] = listing[key]
            out_job = rau.persist_job_resolution(job_id, scored)
        except Exception:
            out_job = None
        if isinstance(out_job, dict):
            out_job = _slim(out_job)
    text = str(listing.get("jd_text") or "").strip()
    if text:
        written = _write_jd_to_job(job_id, text)
        if written is not None:
            out_job = written
    return out_job


def _json_board_url_from(*blobs: dict | None) -> str | None:
    """First Greenhouse/Lever/Ashby posting URL on a listing or job record."""
    try:
        from extract_job_posting import is_json_board_job_url
    except ImportError:
        return None
    for blob in blobs:
        if not isinstance(blob, dict):
            continue
        for key in ("apply_url", "url", "job_url", "source_url"):
            u = str(blob.get(key) or "").strip()
            if u and is_json_board_job_url(u):
                return u
        for u in blob.get("alternate_urls") or []:
            s = str(u or "").strip()
            if s and is_json_board_job_url(s):
                return s
    return None


def job_needs_enrich_resolve(job: dict) -> bool:
    try:
        import resolve_apply_urls as rau
    except ImportError:
        return False
    if rau.is_easy_apply_job(job):
        return False
    if job.get("unresolved_apply_url"):
        return True
    if rau.apply_url_still_linkedin(job):
        return True
    return bool(rau.needs_apply_resolution(job))


def run_resolve(job_id: str, payload: dict | None = None) -> tuple[int, dict[str, Any]]:
    payload = payload or {}
    write = True if "write" not in payload else bool(payload.get("write"))
    try:
        import resolve_apply_urls as rau
    except ImportError as e:
        return 500, {"error": f"resolver unavailable: {e}"}
    try:
        out = rau.resolve_job_id(str(job_id), write=write)
    except Exception as e:
        return 500, {"error": str(e)[:300]}
    if not isinstance(out, dict):
        return 500, {"error": "resolver returned nothing"}
    if not out.get("ok"):
        err = str(out.get("error") or "resolve failed")
        code = 404 if "no job found" in err.lower() else 400
        return code, out
    return 200, out


def run_fetch_jd(job_id: str, payload: dict | None = None) -> tuple[int, dict[str, Any]]:
    payload = payload or {}
    force = bool(payload.get("force"))
    try:
        import backfill_missing_jds as bfm
    except ImportError as e:
        return 500, {"error": f"fetch unavailable: {e}"}
    snap = _read_job(job_id)
    if snap is None:
        return 404, {"error": "not found"}
    try:
        out = bfm.fetch_jd_for_job_record(snap, force=force)
    except Exception as e:
        return 500, {"ok": False, "error": str(e)[:300]}
    if out.get("skipped"):
        return 200, {**out, "job": _slim(snap)}
    if not out.get("ok"):
        reason = str(out.get("reason") or "")
        stamp_kind = out.get("stamp_quality") or (
            "blocked"
            if out.get("stamp_blocked")
            or reason
            in (
                "blocked",
                "challenge",
                "captcha",
                "jd_fetch_blocked",
                "jd_fetch_challenge",
            )
            else None
        )
        if stamp_kind:
            from jobs_lock import locked_jobs_for_write

            with locked_jobs_for_write() as data:
                job = next(
                    (j for j in data.get("jobs") or [] if str(j.get("id")) == str(job_id)),
                    None,
                )
                if job is not None:
                    bfm.stamp_jd_quality(job, str(stamp_kind), reason=reason)
                    response_job = _slim(job)
                else:
                    response_job = None
            return 400, {**out, "job": response_job}
        code = 404 if reason == "missing job id" else 400
        return code, out
    text = (out.get("text") or "").strip()
    response_job = _write_jd_to_job(job_id, text)
    if response_job is None:
        return 404, {"error": "not found"}
    return 200, {
        "ok": True,
        "method": out.get("method"),
        "chars": out.get("chars"),
        "job_description": _safe_jd_text(text),
        "source": "jd_full.txt",
        "job": response_job,
    }


def run_enrich(job_id: str, payload: dict | None = None) -> tuple[int, dict[str, Any]]:
    payload = payload or {}
    force_jd = bool(payload.get("force"))
    write = True if "write" not in payload else bool(payload.get("write"))
    result: dict[str, Any] = {
        "ok": True,
        "resolved": False,
        "jd_filled": False,
        "resolve_method": None,
        "jd_method": None,
        "error": None,
    }
    snap = _read_job(job_id)
    if snap is None:
        return 404, {"error": "not found"}

    listing: dict[str, Any] | None = None
    skip_resolve = False
    skip_jd = False
    try:
        from linkedin_resolve_apply import extract_linkedin_listing, job_linkedin_url

        li_url = job_linkedin_url(snap)
    except ImportError:
        li_url = None
    if li_url:
        try:
            # CDP only when LINKEDIN_ALLOW_CDP=1 (env hard kill-switch).
            listing = extract_linkedin_listing(
                li_url, allow_cdp=None, follow_ats=False
            )
        except Exception:
            listing = None
    if listing:
        if listing.get("captcha") or listing.get("reason") == "blocked_captcha":
            msg = listing.get("message") or "CAPTCHA / bot check — stopped (never solve)."
            return 400, {
                **result,
                "ok": False,
                "error": msg,
                "reason": "blocked_captcha",
                "captcha": True,
            }
        listing_reason = str(listing.get("reason") or "")
        if listing_reason in ("chrome_not_attached", "profile_in_use", "browser_error"):
            msg = (
                listing.get("message")
                or listing.get("error")
                or (
                    "Chrome not attached"
                    if listing_reason == "chrome_not_attached"
                    else listing_reason
                )
            )
            code = 504 if listing_reason == "chrome_not_attached" else 400
            return code, {
                **result,
                "ok": False,
                "error": str(msg)[:300],
                "reason": listing_reason,
            }
        persisted = _persist_linkedin_listing(job_id, listing)
        if listing.get("apply_url") and listing.get("confidence") == "high":
            result["resolved"] = True
            result["resolve_method"] = listing.get("method") or listing.get("reason")
            result["url"] = listing.get("apply_url")
            result["apply_url"] = listing.get("apply_url")
            result["confidence"] = listing.get("confidence")
            skip_resolve = True
        if listing.get("reason") in ("easy_apply", "blocked_captcha"):
            skip_resolve = True
        jd_text = str(listing.get("jd_text") or "").strip()
        json_ats = _json_board_url_from(listing, snap)
        if jd_text:
            result["jd_filled"] = True
            result["jd_method"] = listing.get("jd_method")
            result["job_description"] = _safe_jd_text(jd_text)
            result["source"] = "jd_full.txt"
            result["chars"] = len(jd_text)
            # Listing snippets are not a substitute for Greenhouse/Lever/Ashby JSON.
            skip_jd = not json_ats
        if persisted:
            result["job"] = persisted if isinstance(persisted, dict) else None
        snap = _read_job(job_id) or snap
        json_ats = json_ats or _json_board_url_from(listing, snap)
        if json_ats:
            skip_jd = False
        if skip_jd and (skip_resolve or not job_needs_enrich_resolve(snap)):
            if listing.get("followed_ats"):
                result["error"] = "listing extract followed ATS unexpectedly"
            return 200, result

    resolve_out: dict | None = None
    if (not skip_resolve) and job_needs_enrich_resolve(snap):
        code, resolve_out = run_resolve(job_id, {"write": write})
        if code != 200:
            return code, {**result, "ok": False, "error": resolve_out.get("error")}
        result["resolve_method"] = resolve_out.get("method") or resolve_out.get("reason")
        conf = str(resolve_out.get("confidence") or "")
        if conf == "high" and resolve_out.get("url"):
            result["resolved"] = True
        elif str(resolve_out.get("reason") or "") not in ("", "not_needed"):
            result["error"] = resolve_out.get("message") or resolve_out.get("reason")
        snap = _read_job(job_id) or snap

    try:
        import backfill_missing_jds as bfm
    except ImportError as e:
        return 500, {"error": f"fetch unavailable: {e}"}

    if (not skip_jd) and (force_jd or bfm.needs_jd(snap)):
        jd_code, jd_out = run_fetch_jd(job_id, {"force": force_jd})
        if jd_out.get("skipped"):
            pass
        elif not jd_out.get("ok") and jd_code != 200:
            reason = str(jd_out.get("reason") or "")
            result["jd_method"] = jd_out.get("method") or reason or None
            result["error"] = result["error"] or jd_out.get("message") or reason or "fetch failed"
            result["job"] = jd_out.get("job")
            if not result["resolved"]:
                return jd_code, {**result, **jd_out}
        else:
            result["jd_filled"] = bool(jd_out.get("ok") and jd_out.get("job_description"))
            result["jd_method"] = jd_out.get("method")
            result["job"] = jd_out.get("job")
            result["job_description"] = jd_out.get("job_description")
            result["source"] = jd_out.get("source")
            result["chars"] = jd_out.get("chars")

    if resolve_out:
        for key in (
            "apply_url",
            "confidence",
            "url",
            "apply_resolve_status",
            "apply_resolve_reason",
            "apply_resolve_at",
            "apply_resolve_message",
        ):
            if key in resolve_out:
                result[key] = resolve_out[key]

    if (
        not result["resolved"]
        and not result["jd_filled"]
        and not force_jd
        and not job_needs_enrich_resolve(snap)
        and not bfm.needs_jd(snap)
    ):
        result["message"] = "Apply URL and JD already look complete."
    return 200, result


def run_backfill_batch(limit: int = 5, *, force: bool = True) -> tuple[int, dict[str, Any]]:
    """One missing-JD backfill pass via the existing script (subprocess)."""
    from jobhunter.platform.paths import python_bin
    from jobhunter.platform.spawn import run_cmd

    script = _SCRIPTS / "backfill_missing_jds.py"
    if not script.is_file():
        return 500, {"ok": False, "error": "backfill_missing_jds.py missing"}
    argv = [str(python_bin()), str(script)]
    if force:
        argv.append("--force")
    argv.extend(["--limit", str(int(limit))])
    proc = run_cmd(argv, cwd=_ROOT, timeout_s=600)
    return (
        200 if proc.returncode == 0 else 500,
        {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout_tail": (proc.stdout or "")[-2000:],
            "stderr_tail": (proc.stderr or "")[-500:],
        },
    )


HANDLERS = {
    "enrich": run_enrich,
    "fetch-jd": run_fetch_jd,
    "resolve-apply": run_resolve,
    "backfill": lambda _jid, payload: run_backfill_batch(
        int((payload or {}).get("limit") or 5),
        force=bool((payload or {}).get("force", True)),
    ),
}
