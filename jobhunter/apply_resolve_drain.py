"""One background drip for unresolved Apply URLs (any source).

Ingest does not wait on Apply-URL resolve. Two prune paths:

1. Listing already shows Easy Apply, a dead link, or an existing tag/filter
   → prune at write. Do not put the row in Open.
2. The signal appears only after the Apply hop or JD fetch → write Open
   immediately. This drip resolves and fetches later, then prune runs on
   that new information. Incomplete pre-hop guesses do not prune.

A bot wall or a missed Apply URL leaves the job Open (``discovered``).
This worker tick retries a small batch later. It does not block
poll/Discover, does not submit, and does not solve CAPTCHA.

LinkedIn rows that still need a live resolve session wait until
``session_ready``. They stay in this same Open + drip model — not a separate
product rule.

Cadence (not poll cadence): about 90s, 3 jobs, no pause between enqueues.
A bot-check / WAF / login / rate-limit backs off only the host that walled
us (15 minutes). Other hosts keep dripping. No global sleep.

Non-wall resolve misses cool that job down for 15 minutes so the newest-
first selector cannot sticky-loop the same failures (Soho / Cars.com
pattern) while Adzuna and other unresolved wait.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from urllib.parse import urlparse
from pathlib import Path
from typing import Any, Callable

from jobhunter.platform.paths import logs_dir, repo_root

_ROOT = repo_root()
if str(_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_ROOT / "scripts"))

# Not poll cadence — independent worker interval.
_DEFAULT_INTERVAL_S = 90.0
_DEFAULT_BATCH = 3
_DEFAULT_PAUSE_S = 0.0
# After a non-wall miss (low_confidence, no_ats_host, …), skip that job for
# this long so newer/other unresolved rows get turns. Walls use per-host
# backoff (see note_wall); job cooldown is only a safety net when host
# backoff did not stick.
_DEFAULT_COOLDOWN_S = 900.0
# Per-host pause after bot-check / WAF / login / rate limit.
_DEFAULT_BACKOFF_S = 900.0
_KIND = "enrich"
_STATE_NAME = "apply_resolve_drain.json"

_OPEN_STATUSES = frozenset({"discovered", ""})

_WALL_REASONS = frozenset({
    "blocked_captcha",
    "captcha",
    "challenge",
    "site_blocked",
    "not_logged_in",
    "authwall",
    "rate_limited",
    "rate_limit",
    "http_429",
    "waf",
    "too_many_requests",
})

# host (no www) -> unix time when that site may be retried. Not global.
_HOST_BACKOFF: dict[str, float] = {}
_BACKOFF_LOADED = False


def drain_enabled() -> bool:
    raw = (os.environ.get("JOBHUNTER_APPLY_RESOLVE_DRAIN") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def drain_interval_s() -> float:
    try:
        v = float(
            os.environ.get("JOBHUNTER_APPLY_RESOLVE_DRAIN_INTERVAL_S")
            or _DEFAULT_INTERVAL_S
        )
    except (TypeError, ValueError):
        v = _DEFAULT_INTERVAL_S
    return max(15.0, v)


def drain_batch_size() -> int:
    try:
        v = int(os.environ.get("JOBHUNTER_APPLY_RESOLVE_DRAIN_BATCH") or _DEFAULT_BATCH)
    except (TypeError, ValueError):
        v = _DEFAULT_BATCH
    return max(1, min(v, 10))


def drain_pause_s() -> float:
    try:
        v = float(
            os.environ.get("JOBHUNTER_APPLY_RESOLVE_DRAIN_PAUSE_S") or _DEFAULT_PAUSE_S
        )
    except (TypeError, ValueError):
        v = _DEFAULT_PAUSE_S
    return max(0.0, min(v, 30.0))


def drain_cooldown_s() -> float:
    try:
        v = float(
            os.environ.get("JOBHUNTER_APPLY_RESOLVE_DRAIN_COOLDOWN_S")
            or _DEFAULT_COOLDOWN_S
        )
    except (TypeError, ValueError):
        v = _DEFAULT_COOLDOWN_S
    return max(0.0, v)


def drain_backoff_s() -> float:
    try:
        v = float(
            os.environ.get("JOBHUNTER_APPLY_RESOLVE_DRAIN_BACKOFF_S")
            or _DEFAULT_BACKOFF_S
        )
    except (TypeError, ValueError):
        v = _DEFAULT_BACKOFF_S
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


def _iso_from_ts(ts: float) -> str:
    return datetime.fromtimestamp(float(ts), timezone.utc).isoformat()


def is_open_job(job: dict) -> bool:
    if not isinstance(job, dict):
        return False
    status = str(job.get("status") or "").strip().lower()
    if status in ("deleted", "merged", "applied", "blocked_captcha", "ready", "stuck"):
        return False
    if status and status not in _OPEN_STATUSES and status not in ("open", "new", "pending"):
        if status in ("progress", "filling", "tailoring", "cancelled"):
            return False
    return True


def _recently_attempted(
    job: dict,
    *,
    now_ts: float,
    cooldown_s: float,
    last_enqueued_ts: float | None = None,
) -> bool:
    """True when this job should wait before another drip enqueue.

    Uses the later of ``apply_resolve_at`` and the drain's last-enqueue stamp.
    Enqueue stamps matter because some miss paths leave ``apply_resolve_at``
    stale — the Sep 19 Soho/Cars loop re-enqueued every ~90s while the
    resolve stamp stayed put.

    Non-wall failures cool down so newest-first cannot burn every tick on the
    same misses. Bot walls prefer per-host backoff; if that host is not
    currently backed off, the same per-job window still applies.
    """
    if cooldown_s <= 0:
        return False
    resolve_ts = _parse_iso(job.get("apply_resolve_at"))
    ts = resolve_ts
    if last_enqueued_ts is not None:
        enq = float(last_enqueued_ts)
        ts = enq if ts is None else max(float(ts), enq)
    if ts is None:
        return False
    if (now_ts - float(ts)) >= cooldown_s:
        return False
    # Just enqueued (or stamp never wrote) — cool regardless of reason.
    if resolve_ts is None and last_enqueued_ts is not None:
        return True
    status = str(job.get("apply_resolve_status") or "").strip().lower()
    if status in ("ok", "resolved", "upgraded", "easy_apply"):
        return False
    reason = str(job.get("apply_resolve_reason") or "").strip().lower()
    if reason in _WALL_REASONS:
        return not job_blocked_by_host_backoff(job, now_ts=now_ts)
    return True


def _load_job_cooldown_times() -> dict[str, float]:
    """job_id -> unix time of last drip enqueue (from state file)."""
    st = read_drain_state()
    raw = st.get("job_cooldown") if isinstance(st.get("job_cooldown"), dict) else {}
    out: dict[str, float] = {}
    for jid, iso in raw.items():
        key = str(jid or "").strip()
        parsed = _parse_iso(str(iso or ""))
        if key and parsed:
            out[key] = parsed
    return out


def _prune_job_cooldown_map(
    stored: dict[str, str],
    *,
    now_ts: float,
    cooldown_s: float,
) -> dict[str, str]:
    """Drop enqueue stamps older than the cooldown window."""
    keep_for = max(float(cooldown_s), drain_backoff_s(), 900.0) * 2.0
    out: dict[str, str] = {}
    for jid, iso in (stored or {}).items():
        key = str(jid or "").strip()
        parsed = _parse_iso(str(iso or ""))
        if key and parsed and (now_ts - parsed) < keep_for:
            out[key] = _iso_from_ts(parsed)
    return out


def result_is_bot_wall(result: dict | None) -> bool:
    """True for bot-check / WAF / login / rate-limit. Never a solve signal."""
    if not isinstance(result, dict):
        return False
    if result.get("captcha") is True:
        return True
    reason = str(
        result.get("reason") or result.get("apply_resolve_reason") or ""
    ).strip().lower()
    if reason in _WALL_REASONS:
        return True
    blob = " ".join(
        str(result.get(k) or "")
        for k in ("error", "message", "apply_resolve_message")
    ).lower()
    needles = (
        "bot check",
        "bot-check",
        "captcha",
        "challenge page",
        "rate limit",
        "rate-limit",
        "too many requests",
        "http 429",
        " 429",
        "waf",
        "authwall",
        "not logged in",
    )
    return any(n in blob for n in needles)


def keep_open_after_resolve_miss(job: dict, result: dict | None = None) -> dict:
    """Ingest/resolve miss: stay Open (discovered) and stamp unresolved.

    Does not delete, hide, or prune. Easy Apply is left untouched so the
    existing prune path can still soft-delete it.
    """
    if not isinstance(job, dict):
        return job
    reason = str((result or {}).get("reason") or "").strip().lower()
    resolve_status = str(job.get("apply_resolve_status") or "").strip().lower()
    if (
        reason == "easy_apply"
        or resolve_status == "easy_apply"
        or job.get("easy_apply") is True
    ):
        return job
    cur = str(job.get("status") or "").strip().lower()
    if cur in ("deleted", "merged", "applied", "blocked_captcha", "ready", "stuck"):
        return job
    job["status"] = "discovered"
    job["unresolved_apply_url"] = True
    job.pop("deleted_reason", None)
    job.pop("deleted_at", None)
    if reason and reason not in ("", "not_needed", "upgraded"):
        job["apply_resolve_reason"] = reason[:80]
    if not str(job.get("apply_resolve_status") or "").strip():
        job["apply_resolve_status"] = "failed"
    message = (result or {}).get("message") if isinstance(result, dict) else None
    if message and not job.get("apply_resolve_message"):
        job["apply_resolve_message"] = str(message)[:200]
    return job


# Title/location/stale already ran at ingest. Contract and JD filters can
# still match once the drip has a real page.
_DEAD_LINK_REASONS = frozenset({
    "closed_posting",
    "dead_apply_url",
    "dead_link",
    "closed",
    "http_404",
    "http_410",
    "gone",
    "not_found",
})

_INGEST_ALREADY_APPLIED = frozenset({
    "management_track",
    "non_us_location",
    "stale_listing",
})


def listing_clearly_easy_apply(item: dict | None) -> bool:
    """True only when the listing itself says Easy Apply.

    A LinkedIn or aggregator URL is not enough — that signal appears after
    the Apply hop (or not at all).
    """
    if not isinstance(item, dict):
        return False
    if item.get("easy_apply") is True:
        return True
    for key in ("apply_kind", "apply_type"):
        kind = str(item.get(key) or "").strip().lower().replace("-", "_")
        if kind == "easy_apply":
            return True
    for key in ("reason", "apply_resolve_reason", "deleted_reason"):
        if str(item.get(key) or "").strip().lower() == "easy_apply":
            return True
    if str(item.get("apply_resolve_status") or "").strip().lower() == "easy_apply":
        return True
    return False


def listing_clearly_dead_reason(item: dict | None) -> str | None:
    """Canonical ``closed_posting`` when the listing already says the link is dead.

    Does not probe HTTP. A missing Apply URL is unresolved, not dead.
    """
    if not isinstance(item, dict):
        return None
    if item.get("closed_posting") is True or item.get("dead_link") is True:
        return "closed_posting"
    if item.get("expired") is True or item.get("is_expired") is True:
        return "closed_posting"
    for key in ("http_status", "status_code"):
        try:
            code = int(item.get(key))
        except (TypeError, ValueError):
            code = 0
        if code in (404, 410):
            return "closed_posting"
    for key in ("deleted_reason", "reason", "apply_resolve_reason"):
        raw = str(item.get(key) or "").strip().lower()
        if raw in _DEAD_LINK_REASONS or raw.startswith("dead/") or raw.startswith("closed/"):
            return "closed_posting"
    return None


def description_is_known(text: str | None) -> bool:
    """True when text is already a usable JD, not a truncated pre-hop stub."""
    cleaned = (text or "").strip()
    if len(cleaned) < 200:
        return False
    try:
        from jd_quality import classify_jd_text

        return classify_jd_text(cleaned) == "ok"
    except Exception:
        return len(cleaned) >= 1800


def finalize_ingest_prune_reason(
    item: dict | None,
    *,
    filter_reason: str | None,
    description: str | None,
) -> str | None:
    """Prune reason from information already on the listing. None → stay Open.

    Easy Apply, dead link, and title/location/contract/stale filters apply
    immediately. ``not_relevant`` applies only when the listing description
    is already a real JD — a stub is not a relevance verdict.
    """
    if listing_clearly_easy_apply(item):
        return "easy_apply"
    dead = listing_clearly_dead_reason(item)
    if dead:
        return dead
    reason = str(filter_reason or "").strip() or None
    if reason:
        return reason
    if not description_is_known(description):
        return None
    try:
        from discovery_filters import not_relevant_prune_reason
    except Exception:
        return None
    title = (item or {}).get("title") if isinstance(item, dict) else None
    return not_relevant_prune_reason(title=title, description=description)


def prune_reason_after_drip(job: dict | None, result: dict | None) -> str | None:
    """Prune reason once the drip has new Apply URL or page information.

    Bot walls stay Open. Title/location/stale already ran at ingest.
    """
    if not isinstance(job, dict) or not isinstance(result, dict):
        return None
    if result_is_bot_wall(result):
        return None
    status = str(job.get("status") or "discovered").strip().lower()
    if status not in ("discovered", "open", "new", "pending", ""):
        return None
    reason = str(
        result.get("reason") or result.get("deleted_reason") or ""
    ).strip().lower()
    if (
        reason == "easy_apply"
        or result.get("easy_apply") is True
        or listing_clearly_easy_apply(result)
    ):
        return "easy_apply"
    if reason in _DEAD_LINK_REASONS or listing_clearly_dead_reason(result):
        return "closed_posting"
    brought_new = bool(
        result.get("resolved")
        or result.get("jd_filled")
        or result.get("job_description")
        or (result.get("confidence") in ("high", "medium") and result.get("url"))
    )
    if not brought_new:
        return None
    desc = str(result.get("job_description") or job.get("job_description") or "")
    try:
        from discovery_filters import auto_delete_reason, not_relevant_prune_reason
    except Exception:
        return None
    filt = auto_delete_reason(
        title=job.get("title"),
        location=job.get("location"),
        company=job.get("company"),
        description=desc,
        url=result.get("apply_url") or result.get("url") or job.get("apply_url") or job.get("job_url"),
        job_type=job.get("job_type"),
        date_posted=job.get("date_posted"),
    )
    if filt in _INGEST_ALREADY_APPLIED:
        filt = None
    if filt:
        return filt
    if description_is_known(desc):
        return not_relevant_prune_reason(title=job.get("title"), description=desc)
    return None


def job_needs_unresolved_drip(job: dict, *, session_ready: bool) -> bool:
    """Open job whose Apply URL is still unresolved. Any source.

    A real Apply destination (ATS, company careers, Dice, Jooble, …) is done.
    Easy Apply is not dripped (prune owns it). LinkedIn shells wait for
    ``session_ready`` and otherwise stay Open.
    """
    if not is_open_job(job):
        return False
    try:
        from apply_urls import is_easy_apply_job
    except ImportError:
        is_easy_apply_job = lambda _j: False  # type: ignore[assignment]
    if is_easy_apply_job(job):
        return False
    resolve_status = str(job.get("apply_resolve_status") or "").strip().lower()
    if resolve_status == "easy_apply":
        return False
    try:
        import resolve_apply_urls as rau
    except ImportError:
        return bool(job.get("unresolved_apply_url"))
    try:
        still_li = bool(rau.apply_url_still_linkedin(job))
    except Exception:
        still_li = False
    if still_li:
        if resolve_status in ("easy_apply", "no_external"):
            return False
        return bool(session_ready)
    try:
        return bool(rau.needs_apply_resolution(job))
    except Exception:
        return bool(job.get("unresolved_apply_url"))


def _latest_open_sort_key(job: dict) -> tuple:
    """Newest Open-list pull first.

    Matches dashboard ``compareByPulled`` and ``jobs.db`` ``ORDER BY created_at
    DESC, id ASC``: ``created_at``, else ``discovered_at``, else ``first_seen``.
    Newest ingested wins over ``date_posted``. Missing timestamps sort last.
    """
    raw = (
        job.get("created_at")
        or job.get("discovered_at")
        or job.get("first_seen")
        or ""
    )
    ts = _parse_iso(str(raw))
    recency = ts if ts is not None else float("-inf")
    return (-recency, str(job.get("id") or ""))


def select_unresolved_drain_candidates(
    jobs: list,
    *,
    limit: int | None = None,
    skip_ids: set[str] | None = None,
    now_ts: float | None = None,
    cooldown_s: float | None = None,
    session_ready: bool = False,
    enqueue_times: dict[str, float] | None = None,
) -> list[dict]:
    """Open jobs that still need an Apply URL, any source.

    Newest ingested first (Open-list pulled order). Does not change cadence
    or per-host bot-wall backoff.
    """
    skip = {str(x) for x in (skip_ids or ()) if x}
    now = time.time() if now_ts is None else float(now_ts)
    cool = drain_cooldown_s() if cooldown_s is None else float(cooldown_s)
    enq_times = enqueue_times if enqueue_times is not None else (
        _load_job_cooldown_times() if cool > 0 else {}
    )
    out: list[dict] = []
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        jid = str(job.get("id") or "").strip()
        if not jid or jid in skip:
            continue
        try:
            if not job_needs_unresolved_drip(job, session_ready=session_ready):
                continue
        except Exception:
            continue
        if _recently_attempted(
            job,
            now_ts=now,
            cooldown_s=cool,
            last_enqueued_ts=enq_times.get(jid),
        ):
            continue
        if job_blocked_by_host_backoff(job, now_ts=now):
            continue
        out.append(job)
    out.sort(key=_latest_open_sort_key)
    if limit is not None and limit > 0 and len(out) > limit:
        out = out[:limit]
    return out


def count_unresolved_drain_candidates(
    jobs: list,
    *,
    now_ts: float | None = None,
    cooldown_s: float | None = None,
    session_ready: bool = False,
) -> int:
    return len(
        select_unresolved_drain_candidates(
            jobs,
            limit=None,
            now_ts=now_ts,
            cooldown_s=cooldown_s,
            session_ready=session_ready,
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
    """Persist drip tick status without wiping live per-host backoff.

    ``drain_once`` writes a small summary each tick. ``note_wall`` stores
    ``host_backoff``. Merging keeps walls effective across ticks and
    worker restarts (via the state file).
    """
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    prev: dict[str, Any] = {}
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                prev = raw
        except (OSError, json.JSONDecodeError, UnicodeError):
            prev = {}
    body = dict(payload)
    body["updated_at"] = _now_iso()
    if "host_backoff" not in body:
        now = time.time()
        _load_host_backoff()
        merged: dict[str, str] = {}
        stored = prev.get("host_backoff") if isinstance(prev.get("host_backoff"), dict) else {}
        for host, iso in stored.items():
            key = wall_host_key(str(host))
            parsed = _parse_iso(str(iso or ""))
            if key and parsed and parsed > now:
                merged[key] = _iso_from_ts(parsed)
        for host, until in _HOST_BACKOFF.items():
            key = wall_host_key(str(host))
            if not key or float(until or 0.0) <= now:
                continue
            prev_ts = _parse_iso(merged.get(key)) or 0.0
            if float(until) > prev_ts:
                merged[key] = _iso_from_ts(float(until))
        body["host_backoff"] = merged
        if merged and "backoff_until" not in body:
            body["backoff_until"] = _iso_from_ts(
                max((_parse_iso(v) or 0.0) for v in merged.values())
            )
        for key in ("last_wall_reason", "last_wall_host", "last_wall_at"):
            if key not in body and prev.get(key):
                body[key] = prev[key]
    if "job_cooldown" not in body:
        prev_cool = prev.get("job_cooldown") if isinstance(prev.get("job_cooldown"), dict) else {}
        body["job_cooldown"] = _prune_job_cooldown_map(
            {str(k): str(v) for k, v in prev_cool.items()},
            now_ts=time.time(),
            cooldown_s=drain_cooldown_s(),
        )
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_drain_state() -> dict[str, Any]:
    path = state_path()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def wall_host_key(url_or_host: str | None) -> str:
    """Normalize a URL or host to the site we back off (no www, no port)."""
    raw = str(url_or_host or "").strip().lower()
    if not raw:
        return ""
    if "://" in raw or raw.startswith("//"):
        host = (urlparse(raw).hostname or "").lower()
    else:
        host = raw.split("/")[0].split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host


def _job_wall_host(job: dict) -> str:
    for key in ("apply_url", "job_url", "source_url"):
        host = wall_host_key(str(job.get(key) or ""))
        if host:
            return host
    return ""


def _load_host_backoff() -> None:
    global _BACKOFF_LOADED
    if _BACKOFF_LOADED:
        return
    st = read_drain_state()
    hosts = st.get("host_backoff") if isinstance(st.get("host_backoff"), dict) else {}
    for host, iso in hosts.items():
        parsed = _parse_iso(str(iso or ""))
        key = wall_host_key(str(host))
        if key and parsed:
            prev = float(_HOST_BACKOFF.get(key) or 0.0)
            if parsed > prev:
                _HOST_BACKOFF[key] = parsed
    _BACKOFF_LOADED = True


def host_backoff_until(host: str, *, now_ts: float | None = None) -> float:
    """Unix time when ``host`` may be retried. 0 if that site is not backed off."""
    _load_host_backoff()
    key = wall_host_key(host)
    if not key:
        return 0.0
    return float(_HOST_BACKOFF.get(key) or 0.0)


def job_blocked_by_host_backoff(job: dict, *, now_ts: float | None = None) -> bool:
    now = time.time() if now_ts is None else float(now_ts)
    host = _job_wall_host(job)
    if not host:
        return False
    return host_backoff_until(host) > now


def backoff_until_ts(*, now_ts: float | None = None) -> float:
    """Latest per-host backoff end (status display). 0 if none are active."""
    _load_host_backoff()
    if not _HOST_BACKOFF:
        return 0.0
    return max(float(v or 0.0) for v in _HOST_BACKOFF.values())


def backoff_remaining_s(*, now_ts: float | None = None) -> float:
    now = time.time() if now_ts is None else float(now_ts)
    until = backoff_until_ts()
    if until <= 0:
        return 0.0
    return max(0.0, until - now)


def note_wall(
    reason: str,
    *,
    host: str | None = None,
    now_ts: float | None = None,
    write_state: bool = True,
) -> float:
    """Back off one host. Unknown host does not freeze other sites.

    Returns the unix time that host may be retried, or 0 if no host was given.
    """
    global _BACKOFF_LOADED
    key = wall_host_key(host)
    now = time.time() if now_ts is None else float(now_ts)
    if not key:
        return 0.0
    until = now + drain_backoff_s()
    prev = float(_HOST_BACKOFF.get(key) or 0.0)
    if until > prev:
        _HOST_BACKOFF[key] = until
    _BACKOFF_LOADED = True
    if write_state:
        prev_state = read_drain_state()
        stored = prev_state.get("host_backoff") if isinstance(prev_state.get("host_backoff"), dict) else {}
        stored = {
            wall_host_key(h): iso
            for h, iso in stored.items()
            if wall_host_key(h)
        }
        stored[key] = _iso_from_ts(_HOST_BACKOFF[key])
        # Drop expired hosts so the file does not grow forever.
        live = {
            h: iso
            for h, iso in stored.items()
            if (_parse_iso(iso) or 0) > now
        }
        write_drain_state(
            {
                **prev_state,
                "enabled": drain_enabled(),
                "last_wall_reason": str(reason or "bot_wall")[:80],
                "last_wall_host": key,
                "last_wall_at": _iso_from_ts(now),
                "host_backoff": live,
                "backoff_until": _iso_from_ts(max(_parse_iso(v) or 0 for v in live.values()) if live else now),
                "last_skip_reason": "host_backoff",
            }
        )
    return float(_HOST_BACKOFF[key])


def _wall_host_from_result(result: dict) -> str:
    for key in ("wall_host", "host", "final_url", "url", "apply_url"):
        host = wall_host_key(str(result.get(key) or ""))
        if host and "." in host:
            return host
    return wall_host_key(str(result.get("wall_host") or result.get("host") or ""))


def maybe_note_wall_from_result(result: dict | None) -> float | None:
    """If ``result`` is a wall, back off that host only. Returns until-ts or None."""
    if not result_is_bot_wall(result):
        return None
    host = _wall_host_from_result(result or {})
    if not host:
        return None
    reason = str(
        (result or {}).get("reason")
        or (result or {}).get("apply_resolve_reason")
        or "bot_wall"
    )
    return note_wall(reason, host=host)


def due(last_mono: float, *, now_mono: float | None = None, now_ts: float | None = None) -> bool:
    """True when the interval elapsed. Host backoff does not stop other sites."""
    if not drain_enabled():
        return False
    now_m = time.monotonic() if now_mono is None else float(now_mono)
    return (now_m - float(last_mono)) >= drain_interval_s()


def drain_status_for_api() -> dict[str, Any]:
    st = read_drain_state()
    remaining = backoff_remaining_s()
    return {
        "enabled": bool(st.get("enabled", drain_enabled())),
        "sources": "all",
        "pending_estimate": st.get("pending_estimate"),
        "last_tick_at": st.get("last_tick_at"),
        "last_skip_reason": st.get("last_skip_reason"),
        "last_enqueued": int(st.get("last_enqueued") or 0),
        "last_wall_reason": st.get("last_wall_reason"),
        "last_wall_host": st.get("last_wall_host"),
        "host_backoff": st.get("host_backoff") if isinstance(st.get("host_backoff"), dict) else {},
        "backoff_until": st.get("backoff_until"),
        "backoff_remaining_s": round(remaining, 1),
        "batch_size": drain_batch_size(),
        "interval_s": drain_interval_s(),
        "backoff_s": drain_backoff_s(),
        "cooldown_s": drain_cooldown_s(),
    }


def drain_once(
    *,
    session_ready_fn: Callable[[], bool] | None = None,
    load_jobs_fn: Callable[[], list] | None = None,
    enqueue_fn: Callable[[str, str, dict], int] | None = None,
    active_ids_fn: Callable[[], set[str]] | None = None,
    batch_size: int | None = None,
    pause_s: float | None = None,
    now_ts: float | None = None,
    cooldown_s: float | None = None,
    write_state: bool = True,
) -> dict[str, Any]:
    """One pass: backoff check → select unresolved (any source) → enqueue enrich."""
    now = time.time() if now_ts is None else float(now_ts)
    summary: dict[str, Any] = {
        "ok": True,
        "enabled": drain_enabled(),
        "sources": "all",
        "session_ready": False,
        "enqueued": 0,
        "task_ids": [],
        "job_ids": [],
        "pending_estimate": 0,
        "skipped": None,
        "next_tick_in_s": drain_interval_s(),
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

    try:
        from jobhunter.linkedin_resolve_drain import session_is_ready
    except Exception:
        session_is_ready = lambda **_k: False  # type: ignore[assignment]

    ready = bool(session_is_ready(session_ready_fn=session_ready_fn))
    summary["session_ready"] = ready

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
    selected = select_unresolved_drain_candidates(
        jobs,
        limit=limit + 1,
        skip_ids=skip,
        now_ts=now,
        cooldown_s=cooldown_s,
        session_ready=ready,
    )
    more = len(selected) > limit
    batch = selected[:limit]
    pending = count_unresolved_drain_candidates(
        jobs, now_ts=now, cooldown_s=cooldown_s, session_ready=ready
    )
    # LinkedIn shells waiting on a session are still Open; count them too.
    waiting_li = 0
    if not ready:
        waiting_li = count_unresolved_drain_candidates(
            jobs, now_ts=now, cooldown_s=0, session_ready=True
        ) - count_unresolved_drain_candidates(
            jobs, now_ts=now, cooldown_s=0, session_ready=False
        )
        waiting_li = max(0, waiting_li)
    summary["pending_estimate"] = pending
    summary["linkedin_waiting_session"] = waiting_li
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

    for i, job in enumerate(batch):
        jid = str(job.get("id") or "").strip()
        if not jid:
            continue
        try:
            tid = enqueue_fn(_KIND, jid, {"source": "apply_resolve_drain"})
        except Exception as e:
            summary["ok"] = False
            summary["error"] = str(e)[:200]
            summary["skipped"] = "enqueue_failed"
            break
        summary["enqueued"] += 1
        summary["task_ids"].append(tid)
        summary["job_ids"].append(jid)

    if write_state:
        prev = read_drain_state()
        prev_cool = prev.get("job_cooldown") if isinstance(prev.get("job_cooldown"), dict) else {}
        cool_map = _prune_job_cooldown_map(
            {str(k): str(v) for k, v in prev_cool.items()},
            now_ts=now,
            cooldown_s=drain_cooldown_s() if cooldown_s is None else float(cooldown_s),
        )
        stamp = _iso_from_ts(now)
        for jid in summary["job_ids"]:
            cool_map[str(jid)] = stamp
        write_drain_state(
            {
                **summary,
                "last_tick_at": _now_iso(),
                "last_skip_reason": summary.get("skipped"),
                "last_enqueued": summary["enqueued"],
                "job_cooldown": cool_map,
            }
        )
    return summary


def maybe_drain(last_mono: float) -> float:
    """Worker helper. Returns a monotonic stamp for the next interval check.

    After a wall backoff the returned stamp is pushed forward so the next
    tick is the backoff, not the 90s interval.
    """
    if not drain_enabled():
        return last_mono
    now_m = time.monotonic()
    if now_m - last_mono < drain_interval_s():
        return last_mono
    try:
        summary = drain_once()
        enq = int(summary.get("enqueued") or 0)
        skip = summary.get("skipped")
        if enq or skip not in (None, "no_candidates"):
            print(
                f"apply_resolve_drain: enqueued={enq} "
                f"pending~{summary.get('pending_estimate')} "
                f"skip={skip} next~{summary.get('next_tick_in_s')}s",
                flush=True,
            )
    except Exception as e:
        print(f"warn: apply_resolve_drain failed: {e}", file=sys.stderr, flush=True)
    return time.monotonic()
