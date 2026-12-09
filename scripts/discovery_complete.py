#!/usr/bin/env python3
"""Post-scrape discovery completion helpers (merge → dedup → backfill → tag → prune).

Shared by dashboard startup recovery and ``scripts/discovery_complete.py`` CLI.
Checkpoint ``completion`` tracks which phases finished so reopen can resume safely.

Default Discover auto-path: ``backfill_jd`` → tag → prune → linkedin_enrich
→ adzuna_enrich (no batch apply-URL resolve). Resolve is manual only
(per-job Resolve ATS/URL or Discover → Resolve /
``POST /api/discover/resolve-links``). Opt in to auto-resolve with
``JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1`` (then overlaps backfill unless
``JOBHUNTER_DISCOVERY_SERIAL_COMPLETION=1``). Opt out of JD backfill with
``JOBHUNTER_DISCOVERY_BACKFILL_JD=0``. New LinkedIn / Adzuna jobs stamped
``*_auto_enrich_pending`` get one Resolve & Fetch after prune (default on;
``JOBHUNTER_LINKEDIN_AUTO_ENRICH=0`` / ``JOBHUNTER_ADZUNA_AUTO_ENRICH=0``
to disable).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent.parent

# scout.py logs: ``regions: us, india; hours_old=48`` or ``regions: india``
_SCOUT_REGIONS_LOG_RE = re.compile(
    r"(?im)^(?:\[[^\]]+\]\s*)?regions:\s*([^;\n]+)"
)

# Ordered pipeline after listings are on disk.
# linkedin_enrich / adzuna_enrich are LAST before Open — pending new rows only.
COMPLETION_PHASES: tuple[str, ...] = (
    "merge",
    "dedup_jobs",
    "backfill_jd",
    "resolve",
    "tag",
    "prune",
    "linkedin_enrich",
    "adzuna_enrich",
)

# Statuses where Discover may hold the pipeline. Poll yield uses
# ``discovery_blocks_poll`` — bare disk ``incomplete`` alone must NOT block
# forever (stranded checkpoint starvation / P0).
DISCOVERY_ACTIVE_STATUSES = frozenset({"running", "completing", "incomplete"})
DISCOVERY_LIVE_STATUSES = frozenset({"running", "completing"})

CHECKPOINT_VERSION = 2

# Always-on hard catalog prune. Soft-delete keeps the jobs.db row
# (status=deleted) so rediscovery stays deleted. Not a hard row wipe.
#
# - stale_listing → exact date_posted, or ~ fallback when no exact day, ≥ 15d
# - missing_url → no http(s) apply/listing URL after URL projection
# - missing_jd → no plain JD / jd_full / description after JD backfill
# Duplicates stay on the dedup path (not a checkbox reason).
# Personal fit (clearance, YOE, citizenship, management, non-US, contract)
# is a per-user filter and must not be unioned back on.
ALWAYS_ON_PRUNE_REASONS: tuple[str, ...] = (
    "stale_listing",
    "missing_url",
    "missing_jd",
)
# Age tombstones still swallow a new URL for the same company + title.
# Personal fit (YOE, clearance, citizenship, management, non-US, contract)
# must not. A deleted row with one of those reasons does not keep a fresh
# listing deleted.
ORG_TITLE_TOMBSTONE_REASONS: frozenset[str] = frozenset({"stale_listing"})
PERSONAL_FIT_PRUNE_REASONS: frozenset[str] = frozenset(
    {
        "management_track",
        "non_us_location",
        "clearance_or_intel",
        "excessive_yoe",
        "citizenship_or_greencard",
        "contract",
    }
)

# Always-on permanent tombstones that stay in jobs.db / blocked_urls for
# rematch, but are omitted from OmniDex Deleted queue counts, list pages,
# and Empty-category UI (noise — not actionable). Yogesh: exactly these
# three; excessive_yoe stays visible unless he opts in later.
HIDDEN_FROM_DELETED_UI_REASONS: frozenset[str] = frozenset(
    {
        "management_track",
        "non_us_location",
        "stale_listing",
    }
)

# Ingest: block URL/identity and drop (no soft-deleted jobs.db row). Same three
# as HIDDEN_FROM_DELETED_UI_REASONS — noise Yogesh does not want in Deleted UI.
SILENT_PRUNE_REASONS: frozenset[str] = HIDDEN_FROM_DELETED_UI_REASONS

# Empty Deleted (bulk): purge visible trash but keep excessive_yoe until the
# category Empty action — Yogesh still reviews YOE false positives.
KEEP_ON_BULK_EMPTY_DELETED_REASONS: frozenset[str] = frozenset({"excessive_yoe"})

# Match dashboard/static/app.js normalizeDeletedReasonCode so sidebar counts
# and expanded rows share one key (clearance vs clearance_or_intel, etc.).
_LIST_DELETED_REASON_ALIASES = {
    "seniority": "management_track",
    "non_us": "non_us_location",
    "clearance": "clearance_or_intel",
    "manual": "user",
    "apply_resolve_failed": "unresolved_apply_url",
}


def _normalize_list_deleted_reason(code: str) -> str:
    key = str(code or "").strip().lower()
    if not key:
        return ""
    if key in ("closed_posting", "dead_apply_url", "dead_link"):
        return "closed_posting"
    if key.startswith("dead/") or key.startswith("closed/"):
        return "closed_posting"
    return _LIST_DELETED_REASON_ALIASES.get(key, key)


def deleted_reason_group_key_from_raw(
    deleted_reason: str = "",
    *,
    closed_posting: bool = False,
) -> str:
    """Sidebar group key from a raw ``deleted_reason`` string (+ closed flag)."""
    raw = str(deleted_reason or "").strip()
    if raw:
        # First code only when comma/pipe joined (mirrors app.js).
        first = re.split(r"[,|;]+", raw)[0].strip() if raw else ""
        key = _normalize_list_deleted_reason(first)
        if key:
            return key
    if closed_posting:
        return "closed_posting"
    return ""


def is_silent_deleted_job(job: dict | None) -> bool:
    """True when a deleted row must stay for rematch but not appear in Deleted UI.

    Formerly ``job_hidden_from_deleted_ui`` in ``dashboard/jobs_list.py``;
    moved here so list + SQL rollups share one definition. Missing this
    export crashed ``dashboard/server.py`` import and left :8787 down after
    reboot while poll/worker kept running.
    """
    if not isinstance(job, dict):
        return False
    status = str(job.get("status") or "").strip().lower()
    if status != "deleted" and not status.startswith("skipped_"):
        return False
    key = deleted_reason_group_key_from_raw(
        str(job.get("deleted_reason") or ""),
        closed_posting=bool(job.get("closed_posting")),
    )
    if not key:
        raw = job.get("deleted_reasons")
        if isinstance(raw, (list, tuple)) and raw:
            key = _normalize_list_deleted_reason(str(raw[0]))
    return key in HIDDEN_FROM_DELETED_UI_REASONS


# Back-compat alias used by older call sites / tests.
job_hidden_from_deleted_ui = is_silent_deleted_job


def rollup_deleted_reason_counts(
    raw_rows: list[tuple[str, bool, int]] | None,
) -> dict[str, int]:
    """Roll SQL ``(deleted_reason, closed_posting, n)`` into visible UI groups.

    Hidden always-on reasons (management_track / non_us_location /
    stale_listing) are omitted entirely.
    """
    out: dict[str, int] = {}
    for dr, cp, n in raw_rows or ():
        n_i = int(n or 0)
        if n_i <= 0:
            continue
        key = deleted_reason_group_key_from_raw(str(dr or ""), closed_posting=bool(cp))
        if key in HIDDEN_FROM_DELETED_UI_REASONS:
            continue
        out[key] = out.get(key, 0) + n_i
    return out


def deleted_reason_counts_from_jobs(jobs: list) -> dict[str, int]:
    """In-memory rollup for JSON-store / tests (same visibility rules as SQL)."""
    rows: list[tuple[str, bool, int]] = []
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        status = str(job.get("status") or "").strip().lower()
        if status != "deleted" and not status.startswith("skipped_"):
            continue
        rows.append(
            (
                str(job.get("deleted_reason") or ""),
                bool(job.get("closed_posting")),
                1,
            )
        )
    return rollup_deleted_reason_counts(rows)


# Personal title/location deletes are retired. Kept as an empty tuple so
# older sweep code that subtracts this set stays a no-op.
INGEST_TITLE_LOCATION_PRUNE_REASONS: tuple[str, ...] = ()

# Run when JD text newly appears. Personal-fit codes are not in this set.
JD_DEPENDENT_PRUNE_REASONS: tuple[str, ...] = (
    "not_relevant",
    "missing_jd",
)

STALE_PRUNE_REASON = "stale_listing"
STALE_PRUNE_TZ = "America/New_York"

# Rule-based prune only — no HTTP closed-posting liveness on auto paths.
# unresolved_apply_url stays opt-in. Personal-fit codes are not auto deletes.
# not_relevant stays: the shared catalog is AI/ML/data roles (global scope).
AUTO_PRUNE_REASONS: tuple[str, ...] = (
    "not_relevant",
    "stale_listing",
    "missing_url",
    "missing_jd",
)

def awaiting_auto_enrich(job: dict | None) -> bool:
    """True when last-stage LinkedIn/Adzuna enrich has not run yet.

    Generic JD backfill skips these rows on purpose. ``missing_jd`` must not
    delete them in the prune step that runs before that enrich.
    """
    if not isinstance(job, dict):
        return False
    if job.get("linkedin_auto_enrich_pending") and not str(
        job.get("linkedin_auto_enrich_at") or ""
    ).strip():
        return True
    if job.get("adzuna_auto_enrich_pending") and not str(
        job.get("adzuna_auto_enrich_at") or ""
    ).strip():
        return True
    return False


# Completion prune (after JD backfill + apply resolve). Not the immediate
# post-write event, which must not delete a row whose JD has not been fetched.
POST_ENRICH_PRUNE_REASONS: tuple[str, ...] = (
    "not_relevant",
    "stale_listing",
    "missing_url",
    "missing_jd",
)

# Post-ingest event prune (completion / streaming / on-JD): JD-dependent +
# soft AUTO reasons, without redundant title/location or daily-stale rescans.
POST_INGEST_EVENT_PRUNE_REASONS: tuple[str, ...] = tuple(
    r
    for r in AUTO_PRUNE_REASONS
    if r not in INGEST_TITLE_LOCATION_PRUNE_REASONS
    and r not in (STALE_PRUNE_REASON, "missing_url", "missing_jd")
)


def with_always_on_prune_reasons(reasons=None) -> set[str]:
    """Union ``ALWAYS_ON_PRUNE_REASONS`` onto a caller reason set."""
    return set(reasons or ()) | set(ALWAYS_ON_PRUNE_REASONS)


def soft_nest_prune_reasons(reasons=None) -> set[str]:
    """Nest schedule reasons without redundant title/location/stale/YOE rescans.

    Soft Nest may still run closed_posting HTTP and not_relevant.
    Stale age is the daily ET sweep. Personal fit (clearance, YOE,
    citizenship, management, non-US, contract) is not a delete.
    """
    out = {str(r).strip() for r in (reasons or ()) if str(r).strip()}
    out -= set(INGEST_TITLE_LOCATION_PRUNE_REASONS)
    out -= set(PERSONAL_FIT_PRUNE_REASONS)
    out.discard(STALE_PRUNE_REASON)
    out.discard("excessive_yoe")
    # URL/JD hard prune runs after backfill/resolve and on the daily sweep,
    # not on the early heal pass that can race a JD fetch.
    out.discard("missing_url")
    out.discard("missing_jd")
    return out


def et_today_iso(*, now=None) -> str:
    """Calendar date in ``STALE_PRUNE_TZ`` (America/New_York)."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    tz = ZoneInfo(STALE_PRUNE_TZ)
    if now is None:
        now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(tz).date().isoformat()


def seconds_until_next_midnight_et(*, now=None) -> float:
    """Seconds until next local midnight in ``STALE_PRUNE_TZ`` (≥ 1s)."""
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo

    tz = ZoneInfo(STALE_PRUNE_TZ)
    if now is None:
        now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    local = now.astimezone(tz)
    nxt = (local + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return max(1.0, (nxt - local).total_seconds())

# JobSpy listing-path ids (Indeed/LinkedIn are the only ones Discover scrapes;
# glassdoor/etc. kept for orphan path inference from older listing files).
SCOUT_SOURCE_IDS = frozenset({
    "indeed", "linkedin", "glassdoor", "ziprecruiter", "simplyhired",
})
# Per-region resume applies only to Indeed/LinkedIn (US / India JobSpy runs).
REGION_SCOUT_SOURCE_IDS = frozenset({"indeed", "linkedin"})
ATS_SOURCE_IDS = frozenset({
    "greenhouse", "lever", "ashby", "workday", "smartrecruiters",
    "icims", "jobvite", "bamboohr", "rippling", "workable",
})
US_FEED_SOURCE_IDS = frozenset({
    "remoteok", "remotive", "himalayas", "jobicy", "rss_feeds", "adzuna_us",
})
INDIA_ONLY_SOURCE_IDS = frozenset({"adzuna"})


def discovery_backfill_jd_enabled() -> bool:
    """Automatic JD backfill during Discover/Cleanup and background loop.

    Default on. Opt out with ``JOBHUNTER_DISCOVERY_BACKFILL_JD=0``.
    Per-job Fetch JD (``POST /api/jobs/{id}/fetch-jd``) always remains available.
    """
    v = (os.environ.get("JOBHUNTER_DISCOVERY_BACKFILL_JD") or "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def discovery_auto_resolve_enabled() -> bool:
    """Opt-in apply-URL resolve during Discover completion / streaming.

    Default off — resolve is manual (per-job Resolve ATS/URL or Discover →
    Resolve). Set ``JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1`` to restore batch
    resolve in the Discover auto-path.
    """
    v = (os.environ.get("JOBHUNTER_DISCOVERY_AUTO_RESOLVE") or "").strip().lower()
    return v in ("1", "true", "yes", "on")


def default_completion() -> dict[str, bool]:
    return {phase: False for phase in COMPLETION_PHASES}


def normalize_completion(raw) -> dict[str, bool]:
    """Merge persisted checkpoint completion with defaults."""
    out = default_completion()
    if not isinstance(raw, dict):
        return out
    for phase in COMPLETION_PHASES:
        if phase in raw:
            out[phase] = bool(raw[phase])
    return out


def completion_all_done(completion: dict[str, bool] | None) -> bool:
    comp = normalize_completion(completion)
    return all(comp[p] for p in COMPLETION_PHASES)


def next_incomplete_phase(completion: dict[str, bool] | None) -> str | None:
    comp = normalize_completion(completion)
    for phase in COMPLETION_PHASES:
        if not comp[phase]:
            return phase
    return None


def mark_phase_done(completion: dict[str, bool] | None, phase: str) -> dict[str, bool]:
    comp = normalize_completion(completion)
    if phase in comp:
        comp[phase] = True
    return comp


def listing_path_key(path: Path | str) -> str:
    """Stable identity for listing paths (symlink vs realpath, rel vs abs)."""
    p = Path(path)
    try:
        return str(p.resolve())
    except OSError:
        return os.path.normpath(str(p))


def listing_file_nonempty(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except OSError:
        return False
    if not raw or raw in ("[]", "{}"):
        return False
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return bool(raw)
    if isinstance(data, list):
        return len(data) > 0
    if isinstance(data, dict):
        return bool(data)
    return bool(raw)


def source_listing_path(listings_dir: Path, day: str, source_id: str) -> Path:
    if source_id in SCOUT_SOURCE_IDS:
        return listings_dir / f"{day}-{source_id}.json"
    if source_id in ATS_SOURCE_IDS:
        return listings_dir / f"{day}-ats-{source_id}.json"
    if source_id == "builtin":
        return listings_dir / f"{day}-builtin.json"
    if source_id == "adzuna":
        return listings_dir / f"{day}-adzuna-in.json"
    if source_id == "adzuna_us":
        return listings_dir / f"{day}-adzuna-us.json"
    if source_id == "remoteok":
        return listings_dir / f"{day}-remoteok.json"
    if source_id == "remotive":
        return listings_dir / f"{day}-remotive.json"
    if source_id == "jobicy":
        return listings_dir / f"{day}-jobicy.json"
    if source_id == "rss_feeds":
        return listings_dir / f"{day}-rss_feeds.json"
    if source_id == "expresskaam":
        return listings_dir / f"{day}-expresskaam.json"
    return listings_dir / f"{day}-{source_id}.json"


def _infer_source_id_from_listing(name: str, day: str) -> str | None:
    prefix = f"{day}-"
    if not name.startswith(prefix) or not name.endswith(".json"):
        return None
    body = name[len(prefix):-5]
    if body.startswith("qualified-") or "-qualified-" in body:
        return None
    # Poller writes under listings/poll/; never treat those names as Discover sources.
    if body.startswith("poll-") or body == "poll":
        return None
    if body.startswith("ats-"):
        return body[4:]
    if body == "builtin":
        return "builtin"
    if body == "adzuna-in":
        return "adzuna"
    if body == "adzuna-us":
        return "adzuna_us"
    return body


def scan_orphan_listings(
    listings_dir: Path,
    *,
    date: str,
    merged_paths: Iterable[str] | None = None,
    enabled_ids: Iterable[str] | None = None,
) -> list[tuple[str, Path]]:
    """Nonempty source listing files for *date* not yet in *merged_paths*."""
    merged = {listing_path_key(p) for p in (merged_paths or ())}
    seen: set[str] = set()
    out: list[tuple[str, Path]] = []

    def _add(sid: str, path: Path) -> None:
        key = listing_path_key(path)
        if key in merged or key in seen:
            return
        if not listing_file_nonempty(path):
            return
        seen.add(key)
        out.append((sid, path))

    if enabled_ids:
        for sid in enabled_ids:
            try:
                _add(str(sid), source_listing_path(listings_dir, date, str(sid)))
            except Exception:
                continue

    enabled_set = set(enabled_ids) if enabled_ids is not None else None
    if listings_dir.is_dir():
        for path in sorted(listings_dir.glob(f"{date}-*.json")):
            # listings/poll/ is a subdirectory; this glob is non-recursive on
            # purpose so poll outputs never merge into Discover.
            if path.parent.name == "poll":
                continue
            sid = _infer_source_id_from_listing(path.name, date)
            if not sid:
                continue
            if enabled_set is not None and sid not in enabled_set:
                continue
            _add(sid, path)
    return out


def parse_scout_regions_log_text(text: str) -> tuple[str, ...] | None:
    """Parse scout log ``regions: …`` line into ``('us',)`` / ``('india',)`` / both."""
    m = _SCOUT_REGIONS_LOG_RE.search(text or "")
    if not m:
        return None
    parts = [p.strip().lower() for p in m.group(1).split(",") if p.strip()]
    out = tuple(p for p in parts if p in ("us", "india"))
    return out or None


def load_scout_regions_from_log(log_path: Path | None) -> tuple[str, ...] | None:
    """Read regions scraped from a scout_*.log file (tail-friendly)."""
    if not log_path:
        return None
    try:
        if not log_path.is_file():
            return None
        raw = log_path.read_bytes()
        text = raw[:20_000].decode("utf-8", errors="replace")
    except OSError:
        return None
    return parse_scout_regions_log_text(text)


def regions_scraped_for_scout_source(
    info: dict | None,
    *,
    log_path: Path | None = None,
) -> frozenset[str] | None:
    """Regions already covered for a scout source, or None if unknown.

    Checkpoint ``regions_scraped`` wins. For completed/merged/skipped rows
    without that annotation, do **not** fall back to ``scout_*.log`` — those
    logs are process-global and a prior India-only run would falsely reopen
    US scrape work and block overnight completion resume.
    """
    if isinstance(info, dict):
        raw = info.get("regions_scraped")
        if isinstance(raw, (list, tuple)) and raw:
            return frozenset(
                str(r).strip().lower() for r in raw if str(r).strip().lower() in ("us", "india")
            )
        st = str(info.get("status") or "").strip().lower()
        if st in ("completed", "merged", "skipped"):
            return None
    from_log = load_scout_regions_from_log(log_path)
    if from_log is not None:
        return frozenset(from_log)
    return None


def scout_missing_regions(
    sid: str,
    info: dict | None,
    enabled_regions: Iterable[str],
    *,
    log_path: Path | None = None,
) -> list[str]:
    """Enabled regions not yet scraped for Indeed/LinkedIn (empty if unknown/ok).

    Used so resume after an India-only scout does not skip US when US is on.
    """
    if sid not in REGION_SCOUT_SOURCE_IDS:
        return []
    enabled = [
        str(r).strip().lower()
        for r in enabled_regions
        if str(r).strip().lower() in ("us", "india")
    ]
    if not enabled:
        return []
    scraped = regions_scraped_for_scout_source(info, log_path=log_path)
    if scraped is None:
        return []
    return [r for r in enabled if r not in scraped]


def scrape_work_remaining(
    checkpoint: dict | None,
    enabled_ids: Iterable[str] | None = None,
    *,
    enabled_regions: Iterable[str] | None = None,
    logs_dir: Path | None = None,
) -> bool:
    """True when checkpoint has incomplete same-day source scrape work."""
    if not checkpoint or not isinstance(checkpoint, dict):
        return False
    if checkpoint.get("status") not in ("running", "incomplete", "completing"):
        return False
    sources = checkpoint.get("sources") or {}
    if not isinstance(sources, dict) or not sources:
        return False
    enabled = set(enabled_ids) if enabled_ids is not None else set(sources.keys())
    incomplete = frozenset({"pending", "collecting", "stopped", "failed"})
    regions = list(enabled_regions) if enabled_regions is not None else None
    for sid in enabled:
        info = sources.get(sid) or {}
        st = info.get("status") or "pending"
        if st in incomplete:
            # Listing already merged mid-scrape — completion can ingest;
            # do not force a full re-scrape after write-phase interrupt.
            if info.get("merged"):
                listing_raw = info.get("listing_path")
                if listing_raw and listing_file_nonempty(Path(str(listing_raw))):
                    continue
            return True
        if sid not in sources:
            return True
        if regions is not None and sid in REGION_SCOUT_SOURCE_IDS:
            log_path = (Path(logs_dir) / f"scout_{sid}.log") if logs_dir else None
            if scout_missing_regions(sid, info, regions, log_path=log_path):
                return True
    return False


def needs_completion(checkpoint: dict | None) -> bool:
    """True when merge/post-merge completion phases remain."""
    if not checkpoint or not isinstance(checkpoint, dict):
        return False
    completion = normalize_completion(checkpoint.get("completion"))
    return not completion_all_done(completion)


def maintenance_needs_work(
    *,
    checkpoint: dict | None,
    listings_dir: Path,
    today: str,
    merged_paths: Iterable[str] | None = None,
    enabled_ids: Iterable[str] | None = None,
) -> bool:
    """True when post-scrape completion work remains (not active source scrape).

    Used by dashboard periodic maintenance and headless ``discovery_complete.py``.
    Does not trigger scrape resume — only merge/dedup/backfill/resolve/tag/prune.
    """
    if checkpoint and scrape_work_remaining(checkpoint, enabled_ids):
        return False
    orphans = scan_orphan_listings(
        listings_dir,
        date=today,
        merged_paths=merged_paths,
        enabled_ids=enabled_ids,
    )
    if orphans:
        return True
    if checkpoint is not None and needs_completion(checkpoint):
        return True
    return False


def cleanup_needs_work(
    *,
    checkpoint: dict | None,
    listings_dir: Path,
    today: str,
    merged_paths: Iterable[str] | None = None,
    enabled_ids: Iterable[str] | None = None,
    jobs: Iterable[dict] | None = None,
) -> bool:
    """True when manual Cleanup should run (live scan; checkpoint optional).

    Extends ``maintenance_needs_work`` with open jobs missing JDs (when
    backfill is enabled). Apply-URL resolve is manual — not a Cleanup trigger.
    Tag/prune sweeps are cheap and idempotent — not pre-checked.
    """
    if maintenance_needs_work(
        checkpoint=checkpoint,
        listings_dir=listings_dir,
        today=today,
        merged_paths=merged_paths,
        enabled_ids=enabled_ids,
    ):
        return True
    if not discovery_backfill_jd_enabled():
        return False
    for job in jobs or ():
        if not isinstance(job, dict):
            continue
        if str(job.get("status") or "").strip().lower() == "deleted":
            continue
        try:
            from backfill_missing_jds import needs_jd  # noqa: WPS433

            if needs_jd(job):
                return True
        except ImportError:
            pass
    return False


def main() -> int:
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description="Run discovery completion pipeline (headless fallback).",
    )
    parser.add_argument(
        "--from-phase",
        choices=COMPLETION_PHASES,
        help="Start at this phase (earlier phases assumed done).",
    )
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=ROOT / "logs" / "discovery_checkpoint.json",
        help="Checkpoint file (default: logs/discovery_checkpoint.json)",
    )
    parser.add_argument(
        "--resume-scrape",
        action="store_true",
        help="Resume full scrape if checkpoint has leftover sources.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress non-error log noise (for cron).",
    )
    args = parser.parse_args()

    sys.path.insert(0, str(ROOT / "dashboard"))
    import server as srv  # noqa: E402

    if args.quiet:
        import logging

        logging.getLogger().setLevel(logging.ERROR)

    srv.DISCOVERY_CHECKPOINT_FILE = args.checkpoint
    ck = srv._load_discovery_checkpoint()
    if args.resume_scrape and ck and scrape_work_remaining(ck):
        enabled = srv.enabled_sources_from_settings()
        if srv._begin_discovery(enabled):
            srv.run_scout_scrape_then_dedup()
        return 0

    if not ck:
        if not args.quiet:
            print("no incomplete discovery checkpoint")
        return 0

    if not scrape_work_remaining(ck) and not needs_completion(ck):
        # Scrape + completion already done (e.g. soft-fail source still
        # marked failed). Close the checkpoint instead of leaving incomplete.
        today = srv._today_local_iso()
        srv._prepare_checkpoint_meta_from_disk(ck, today=today)
        srv._close_idle_completed_checkpoint(ck, trigger="cli")
        return 0

    if ck:
        today = str(ck.get("date") or srv._today_local_iso())
        srv._prepare_checkpoint_meta_from_disk(ck, today=today)
        if not srv._begin_completion_only(resumed=True):
            if not args.quiet:
                print("discovery already running — not starting completion", file=sys.stderr)
            return 1
    ok = srv._run_discovery_completion_pipeline(from_phase=args.from_phase)
    srv._finish_completion_recovery_run(ok=ok, trigger="cli")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
