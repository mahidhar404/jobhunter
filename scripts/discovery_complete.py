#!/usr/bin/env python3
"""Post-scrape discovery completion helpers (merge → dedup → backfill → resolve → tag → prune).

Shared by dashboard startup recovery and ``scripts/discovery_complete.py`` CLI.
Checkpoint ``completion`` tracks which phases finished so reopen can resume safely.

By default the dashboard runs ``backfill_jd`` and ``resolve`` concurrently after
``dedup_jobs`` (short SQLite write locks). Set
``JOBHUNTER_DISCOVERY_SERIAL_COMPLETION=1`` to force serial order.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent.parent

# Ordered pipeline after listings are on disk.
COMPLETION_PHASES: tuple[str, ...] = (
    "merge",
    "dedup_jobs",
    "backfill_jd",
    "resolve",
    "tag",
    "prune",
)

CHECKPOINT_VERSION = 2

# Rule-based prune only — no HTTP closed-posting liveness on auto paths.
AUTO_PRUNE_REASONS: tuple[str, ...] = (
    "management_track",
    "non_us_location",
    "clearance_or_intel",
    "excessive_yoe",
    "citizenship_or_greencard",
    "staffing",
    "stale_listing",
    "unresolved_apply_url",
)

SCOUT_SOURCE_IDS = frozenset({
    "indeed", "linkedin", "glassdoor", "ziprecruiter", "simplyhired",
})
ATS_SOURCE_IDS = frozenset({
    "greenhouse", "lever", "ashby", "workday", "smartrecruiters",
    "icims", "jobvite", "bamboohr", "rippling", "workable",
})
US_FEED_SOURCE_IDS = frozenset({
    "remoteok", "remotive", "jobicy", "rss_feeds", "adzuna_us",
})
INDIA_ONLY_SOURCE_IDS = frozenset({"adzuna"})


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
    if "-qualified-" in body:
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
    merged = {str(p) for p in (merged_paths or ())}
    seen: set[str] = set()
    out: list[tuple[str, Path]] = []

    def _add(sid: str, path: Path) -> None:
        key = str(path)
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

    if listings_dir.is_dir():
        for path in sorted(listings_dir.glob(f"{date}-*.json")):
            sid = _infer_source_id_from_listing(path.name, date)
            if sid:
                _add(sid, path)
    return out


def scrape_work_remaining(
    checkpoint: dict | None,
    enabled_ids: Iterable[str] | None = None,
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
    for sid in enabled:
        info = sources.get(sid) or {}
        st = info.get("status") or "pending"
        if st in incomplete:
            return True
        if sid not in sources:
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

    Extends ``maintenance_needs_work`` with open jobs missing JDs or needing
    apply-url resolve. Tag/prune sweeps are cheap and idempotent — not pre-checked.
    """
    if maintenance_needs_work(
        checkpoint=checkpoint,
        listings_dir=listings_dir,
        today=today,
        merged_paths=merged_paths,
        enabled_ids=enabled_ids,
    ):
        return True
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
        try:
            from resolve_apply_urls import should_auto_resolve_job  # noqa: WPS433

            if should_auto_resolve_job(job):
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
        enabled_raw = ck.get("enabled_sources") or list(srv.DISCOVERY_SOURCE_IDS)
        enabled = {s for s in enabled_raw if s in srv.DISCOVERY_SOURCE_IDS}
        if srv._begin_discovery(enabled):
            srv.run_scout_scrape_then_dedup()
        return 0

    srv._run_discovery_completion_pipeline(from_phase=args.from_phase)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
