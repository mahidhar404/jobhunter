#!/usr/bin/env python3
"""Local-only command-center dashboard for the job-hunter agent.

No external deps (stdlib http.server). Reads/writes jobs.json as the
source of truth. Answering a stuck job resumes that job's own agent
session via `openclaw agent --agent job-hunter --session-key <key> --message <answer>`.
"""
from __future__ import annotations

import concurrent.futures
import contextvars
import hashlib
import hmac
import html
import gzip
import json
import os
import re
import secrets
import urllib.error
import urllib.request
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).parent.parent
DASHBOARD_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(DASHBOARD_DIR))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))
from jobhunter.platform.lock import LOCK_EX, LOCK_SH, LOCK_UN, flock  # noqa: E402
from jobhunter.platform.paths import python_bin as _python_bin  # noqa: E402
from partyrock_config import (  # noqa: E402
    load_partyrock_urls,
    partyrock_mode_label,
    partyrock_url,
)
from partyrock_tabs import (  # noqa: E402
    close_idle_partyrock_tabs,
    close_job_partyrock_tab,
)
from chrome_for_testing import (  # noqa: E402
    ensure_partyrock_browser_direct,
    partyrock_exclude_markers,
    partyrock_user_data_dir,
)
# OpenClaw-free replacement modules (sibling files in dashboard/). These make
# the whole pipeline run with the `openclaw` binary/runtime completely absent:
#   agent_runner   → direct DeepSeek tool-loop (replaces `openclaw agent`)
#   scheduler_mod  → in-process daily discovery (replaces `openclaw cron`)
#   run_guard      → local flock double-start guard (replaces `sessions list`)
#   approvals_store→ local exec-approvals JSON (replaces `approvals allowlist add`)
import agent_runner  # noqa: E402
import approvals_store  # noqa: E402
import run_guard  # noqa: E402
import scheduler as scheduler_mod  # noqa: E402
from stats_aggregate import aggregate_stats  # noqa: E402
from copy_kit import build_copy_kit  # noqa: E402
from discovery_sources import (  # noqa: E402
    ADZUNA_MISSING_KEYS_DETAIL,
    ATS_SOURCE_IDS,
    BROKEN_SOURCE_DETAIL,
    BROKEN_SOURCE_IDS,
    DISCOVERY_SOURCE_DEFS,
    DISCOVERY_SOURCE_IDS,
    INDIA_ONLY_SOURCE_IDS,
    INDIA_SOURCE_SCRIPTS,
    PRE_ATS_SOURCE_IDS,
    RECENCY_SOURCE_IDS,
    SCOUT_SOURCE_IDS,
    US_FEED_LOG_LABEL_TO_ID,
    US_FEED_SOURCE_IDS,
    US_FEED_SOURCE_SCRIPTS,
    EXPRESSKAAM_SCRIPT,
    adzuna_api_keys_present,
    discovery_source_health,
)
from discovery_normalize import (  # noqa: E402
    BUILTIN_DEFAULT_DAYS,
    BUILTIN_SUPPORTED_DAYS,
    SOURCE_DAYS_DEFAULT,
    SOURCE_DAYS_MAX,
    SOURCE_DAYS_MIN,
    clamp_source_days as _clamp_source_days,
    coerce_bool as _coerce_bool,
    load_source_days_from_raw as _load_source_days_from_raw,
    normalize_ats_fetch_mode as _normalize_ats_fetch_mode,
    normalize_builtin_days_since_updated,
    normalize_default_days,
    normalize_source_days,
    normalize_source_days_map,
)
import poll_discovery_pause as _poll_discovery_pause  # noqa: E402
import poll_orchestrator as _poll_orchestrator  # noqa: E402
from http_enrich import try_enqueue_job_action as _try_enqueue_job_action  # noqa: E402
from http_health import (  # noqa: E402
    handle_get_build as _http_get_build,
    handle_get_health as _http_get_health,
    handle_head_probe as _http_head_probe,
)
from http_jobs import (  # noqa: E402
    handle_get_jobs as _http_get_jobs,
    handle_head_jobs as _http_head_jobs,
)
from jobs_list import (  # noqa: E402
    DEFAULT_PAGE_SIZE as _JOBS_LIST_DEFAULT_PAGE_SIZE,
    cached_jobs_list_response as _cached_jobs_list_response_impl,
    invalidate_jobs_list_cache as _invalidate_jobs_list_cache_impl,
    jobs_list_response as _jobs_list_response_impl,
    parse_jobs_list_query as _parse_jobs_list_query,
    slim_job_for_list as _slim_job_for_list_impl,
)
from jd_search import search_jobs_jd_tokens as _search_jobs_jd_tokens_impl  # noqa: E402
from jobs_export import (  # noqa: E402
    build_jobs_export_pdf,
    build_jobs_export_xlsx,
    filter_jobs_for_export,
)
from apply_urls import is_aggregator_url, normalize_url  # noqa: E402
from blocked_urls import (  # noqa: E402
    block_deleted_job,
    block_deleted_jobs_batch,
    is_url_blocked,
    unblock_job,
)
from resume_publish import (  # noqa: E402
    conventional_resume_filename,
    publish_resume_to_by_company,
)
from jobs_lock import (  # noqa: E402
    JobsWriteRefused,
    backup_jobs_file,
    jobs_list_count,
    locked_jobs_for_write as _jl_locked_jobs_for_write,
    refuse_jobs_collapse,
    use_jobs_db as _jl_use_jobs_db,
)
import jobs_lock as _jobs_lock_mod  # noqa: E402
import jobs_db as _jobs_db_mod  # noqa: E402
from text_normalize import stamp_company_key, backfill_company_keys  # noqa: E402
from adaptive_recency import (  # noqa: E402
    ADAPTIVE_DAYS_CAP,
    ADAPTIVE_DAYS_FLOOR,
    adaptive_recency_days,
    newest_job_age_days_from_file,
    parse_iso_datetime,
    snap_builtin_days,
)
from jd_quality import looks_truncated_jd  # noqa: E402
import dashboard_auth as _dashboard_auth_mod  # noqa: E402
from discovery_complete import (  # noqa: E402
    cleanup_needs_work,
    AUTO_PRUNE_REASONS,
    COMPLETION_PHASES,
    CHECKPOINT_VERSION,
    completion_all_done,
    default_completion,
    discovery_auto_resolve_enabled,
    discovery_backfill_jd_enabled,
    listing_path_key,
    maintenance_needs_work,
    mark_phase_done,
    needs_completion,
    next_incomplete_phase,
    normalize_completion,
    scan_orphan_listings,
    scout_missing_regions,
    scrape_work_remaining,
)
import discovery_streaming as _discovery_streaming  # noqa: E402


def _discovery_backfill_jd_enabled() -> bool:
    """Server wrapper — default on; opt out via JOBHUNTER_DISCOVERY_BACKFILL_JD=0."""
    return discovery_backfill_jd_enabled()


def _discovery_auto_resolve_enabled() -> bool:
    """Server wrapper — default off; opt in via JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1."""
    return discovery_auto_resolve_enabled()

JOBS_FILE = ROOT / "jobs.json"
# Same lock file scripts/jobs_lock.py uses - update_job.py and
# write_discovered_jobs.py run as separate OS processes with no visibility
# into this server's in-memory _lock, so a real file lock is what actually
# keeps a status update here from racing a discovery run's bulk write (or
# vice versa). _lock still serializes this process's own threads; this
# additionally guards against every other process that touches the file.
JOBS_LOCK_FILE = JOBS_FILE.with_suffix(".json.lock")
# SQLite store (data/jobs.db) — preferred when populated; see TOOLS.md.
JOBS_DB_FILE = _jobs_db_mod.DEFAULT_DB_PATH
# Keep module paths aligned so flock + RMW hit the same files as scripts/.
_jobs_lock_mod.JOBS_FILE = JOBS_FILE
_jobs_lock_mod.LOCK_FILE = JOBS_LOCK_FILE
_jobs_db_mod.set_db_path(JOBS_DB_FILE)


def jobs_cache_stamp_path() -> Path:
    """mtime gate for /api/jobs list cache (DB file when SQLite is active)."""
    if _jl_use_jobs_db():
        return Path(_jobs_db_mod.get_db_path())
    return JOBS_FILE
PROFILE_FILE = ROOT / "profile.json"
STATIC_DIR = Path(__file__).parent / "static"
DASHBOARD_PORT_FILE = ROOT / "logs" / "dashboard_port"
DASHBOARD_STARTED_AT = datetime.now(timezone.utc).isoformat()
_dashboard_bound_port: int = 8787


def _compute_dashboard_build_id() -> str:
    """Short stamp for cache-bust + /api/build (git + static digest)."""
    return _dashboard_auth_mod.compute_dashboard_build_id(ROOT, STATIC_DIR)


# Auth helpers (tests + launch scripts import these from server).
SESSION_IDLE_TIMEOUT_S = _dashboard_auth_mod.SESSION_IDLE_TIMEOUT_S


def _dashboard_password() -> str | None:
    return _dashboard_auth_mod.dashboard_password(ROOT)


def _dashboard_guest_password() -> str | None:
    return _dashboard_auth_mod.dashboard_guest_password(ROOT)


def _auth_required() -> bool:
    return _dashboard_auth_mod.auth_required(ROOT)


def _open_bind_needs_auth(host: str) -> bool:
    return _dashboard_auth_mod.open_bind_needs_auth(host, ROOT)


def _assert_bind_allowed(host: str) -> None:
    _dashboard_auth_mod.assert_bind_allowed(host, ROOT)


def _session_signing_key() -> bytes:
    return _dashboard_auth_mod.session_signing_key(ROOT)


def _issue_session_token(role: str) -> str:
    return _dashboard_auth_mod.issue_session_token(ROOT, role)


def _parse_session_token(token: str) -> tuple[bool, str | None]:
    return _dashboard_auth_mod.parse_session_token(ROOT, token)


def _session_token_valid(token: str) -> bool:
    return _dashboard_auth_mod.session_token_valid(ROOT, token)


def _session_token_role(token: str) -> str | None:
    return _dashboard_auth_mod.session_token_role(ROOT, token)


def _session_token_idle_exp(token: str) -> int | None:
    return _dashboard_auth_mod.session_token_idle_exp(token)


def _guest_runtime_status() -> dict:
    return _dashboard_auth_mod.guest_runtime_status()


def _guest_discovery_status() -> dict:
    return _dashboard_auth_mod.guest_discovery_status()


DASHBOARD_BUILD_ID = _compute_dashboard_build_id()


class DashboardHTTPServer(ThreadingHTTPServer):
    """Bind with SO_REUSEADDR *before* listen so Refresh can reclaim :8787."""

    allow_reuse_address = True


def _remember_bound_port(port: int) -> None:
    global _dashboard_bound_port
    _dashboard_bound_port = int(port)
    _dashboard_auth_mod.remember_bound_port(port)
    try:
        DASHBOARD_PORT_FILE.parent.mkdir(parents=True, exist_ok=True)
        DASHBOARD_PORT_FILE.write_text(str(int(port)), encoding="utf-8")
    except OSError as e:
        print(f"warn: could not write dashboard_port: {e}")


def dashboard_build_info(*, port: int | None = None) -> dict:
    return {
        "build_id": DASHBOARD_BUILD_ID,
        "started_at": DASHBOARD_STARTED_AT,
        "port": port
        or int((os.environ.get("JOBHUNTER_DASHBOARD_PORT") or "8787").strip() or "8787"),
        "sticky_port": 8787,
    }


def _resolve_bin(env_var: str, name: str, default: str) -> str:
    """Resolve an external binary: explicit env override → PATH lookup →
    the macOS Homebrew default. Keeps the existing macOS behavior as the
    final fallback while letting Linux/containers point at their own path
    (or find it on PATH). A missing binary is not fatal here — the value is
    only invoked on demand, so the dashboard still starts if it's absent."""
    override = (os.environ.get(env_var) or "").strip()
    if override:
        return override
    found = shutil.which(name)
    if found:
        return found
    return default


TECTONIC_BIN = _resolve_bin("JOBHUNTER_TECTONIC_BIN", "tectonic", "/opt/homebrew/bin/tectonic")
PYTHON_BIN = str(_python_bin())
SKYVERN_PYTHON = ROOT / "skyvern_runtime" / "venv" / "bin" / "python"
FASTFILL_SCRIPT = ROOT / "scripts" / "fastfill" / "fast_fill.py"
HYBRID_FILL_SCRIPT = ROOT / "skyvern_runtime" / "scripts" / "hybrid_fill.py"
SCOUT_SCRIPT = ROOT / "scripts" / "scout.py"
LISTINGS_DIR = ROOT / "listings"
EXEC_APPROVALS_FILE = Path.home() / ".openclaw" / "exec-approvals.json"
CRON_JOB_NAME = "job-hunter-daily"
DISCOVERY_SESSION_KEY = "agent:job-hunter:discovery"
DISCOVERY_LAST_RUN_FILE = Path(__file__).parent / "discovery_last_run.json"
DISCOVERY_SETTINGS_FILE = ROOT / "logs" / "discovery_settings.json"
# SOURCE_DAYS_* / BUILTIN_* imported from discovery_normalize (stable re-export).
# Incomplete checkpoints older than this are cleared on hydrate (not resumable).
CHECKPOINT_MAX_AGE_DAYS = 7
# Auto-abort when the same discovery phase shows no progress this long.
DISCOVERY_HUNG_PHASE_S = 20 * 60
# Force-finish when Abort has been stuck (e.g. mid-prune JSON sweep) this long.
DISCOVERY_STUCK_ABORT_S = 90
PRUNE_SETTINGS_FILE = ROOT / "logs" / "prune_settings.json"
PRUNE_REASON_CODES = (
    "management_track",
    "not_relevant",
    "non_us_location",
    "clearance_or_intel",
    "excessive_yoe",
    "citizenship_or_greencard",
    # staffing / C2C are keep+tag (staffing_agency / c2c chips), not prune codes
    "stale_listing",
    "unresolved_apply_url",
    # ATS apply/listing URL dead (404/410 / known closed page). Concrete
    # deleted_reason stamped per hit: dead/404, closed/lever, …
    "closed_posting",
)
# Default prune checkboxes: everything except opt-in unresolved_apply_url.
DEFAULT_PRUNE_REASONS = tuple(
    code for code in PRUNE_REASON_CODES if code != "unresolved_apply_url"
)
_PRUNE_REASON_ALIASES = {
    "apply_resolve_failed": "unresolved_apply_url",
    "dead_apply_url": "closed_posting",
}
# Retired prune codes still seen in old prune_settings.json / Deleted rows.
_LEGACY_PRUNE_REASON_CODES = frozenset({"staffing", "contract", "c2c"})
# Bounded HTTP liveness batch per scheduled / manual prune (oldest ATS first).
CLOSED_POSTING_PRUNE_LIMIT = 40
CLOSED_POSTING_PRUNE_BATCHES = 5
CLOSED_POSTING_PRUNE_CONCURRENCY = 6
CLOSED_POSTING_PRUNE_TIMEOUT_S = 12.0
STALE_LISTING_MAX_AGE_DAYS = 10
PRUNE_INTERVALS_S = (0, 300, 900, 3600, 86400)
# Heal scans today plus this many prior calendar days for unmerged listings.
# Day-roll otherwise strands yesterday's Discover files forever (Sep 2 orphans).
STRANDED_LISTING_LOOKBACK_DAYS = 3
LISTINGS_MERGED_STAMP_FILE = ROOT / "logs" / "listings_merged_stamp.json"
# Per-source progress for crash/quit resume (under logs/ — gitignored).
DISCOVERY_CHECKPOINT_FILE = ROOT / "logs" / "discovery_checkpoint.json"
SCOUT_TIMEOUT_S = 1500  # raised alongside SEARCH_TERMS growing from 6 to 14 terms
# Per-platform ATS board fetch. 300s was starving Greenhouse/Ashby while
# slug-guessing ran first. Known slugs fetch first; guesses use leftover budget.
ATS_SOURCE_TIMEOUT_S = 1800
ATS_GUESS_BUDGET_S = 180
# Post-merge dedup can run long on large SQLite stores; legacy 120s caused false incompletes.
DEDUP_JOBS_TIMEOUT_S = 600
DEDUP_LISTINGS_TIMEOUT_S = 180
ATS_MAX_GUESSES = 80
TAILOR_SCRIPT = ROOT / "scripts" / "tailor_resume.py"
RESUMES_DIR = ROOT / "resumes"
TAILOR_TIMEOUT_S = 700
RESUME_LATEX_MAX_CHARS = 1_000_000
RESUME_LATEX_SAMPLE = r"""\documentclass[10pt]{article}
\usepackage[margin=0.75in]{geometry}
\usepackage{setspace}
\setstretch{1.10}
\pagestyle{empty}

\begin{document}
\section*{Candidate Name}
City, ST \textbar{} candidate@example.com \textbar{} (555) 010-0000

\section*{Summary}
Data and machine learning professional focused on reliable, measurable systems.

\section*{Experience}
\textbf{Sample Company} \hfill 2023--Present\\
\textit{Data Scientist}
\begin{itemize}
  \item Built a production analytics workflow and documented measurable results.
  \item Partnered with engineering and product teams to improve data quality.
\end{itemize}

\section*{Skills}
Python, SQL, machine learning, data pipelines, cloud platforms
\end{document}
"""
INBOUND_MEDIA_DIR = Path.home() / ".openclaw" / "media" / "inbound"
INBOUND_RESUME_MAX_AGE_S = 7 * 24 * 3600
PLAYBOOK_FILE = ROOT / "PLAYBOOK.md"
# Dummy/test fill timeouts — Playwright path must cover fill + headed hold
# + Flash refill. Hold itself is indefinite (--hold-open); once hold starts
# the subprocess waiter stops applying this deadline so review isn't killed.
# Observed live fills ~114–240s elapsed including old 90s hold — 180s falsely
# killed mid-review and left jobs looking hung.
DUMMY_FILL_PLAYWRIGHT_TIMEOUT_S = 420
DUMMY_FILL_HYBRID_TIMEOUT_S = 1800
# After hold_review begins, wait this long before treating as abandoned.
DUMMY_FILL_HOLD_GRACE_S = 7 * 24 * 3600  # effectively until Cancel / browser close
# User/terminal decisions the Start/fill daemon must never clobber.
# `cancelled` is a legacy holding-pen status (migrated to Open). Live Cancel
# parks in-queue via fill_gen + ``_park_job_after_cancel`` (not this set).
# Legacy skipped_* remain until triage migration maps them to deleted.
FILL_ABORT_STATUSES = frozenset({
    "cancelled",
    "skipped_manual",
    "skipped_duplicate",
    "skipped_contract",
    "skipped_easy_apply",
    "deleted",
    "applied",
})
# Per-job fill generation: bumped on Start and on Cancel/Delete/Skip/Mark-applied
# so a pipeline thread that captured an older gen cannot clobber the parked
# status after Cancel (parked statuses are not in FILL_ABORT_STATUSES).
_fill_run_ctx: contextvars.ContextVar[tuple[str, int] | None] = contextvars.ContextVar(
    "_fill_run_ctx", default=None
)
# One active tailor+fill pipeline thread per job (parallel across jobs OK).
_fill_job_guard = threading.Lock()
_active_fill_jobs: set[str] = set()


def _job_fill_gen(job_id: str) -> int:
    with _lock:
        data = read_jobs()
        job = next((j for j in data.get("jobs") or [] if j.get("id") == job_id), None)
        if job is None:
            return 0
        return int(job.get("fill_gen") or 0)


def _bump_job_fill_gen_locked(job: dict) -> int:
    """Invalidate in-flight fill/tailor threads for this job (caller holds _lock)."""
    job["fill_gen"] = int(job.get("fill_gen") or 0) + 1
    return job["fill_gen"]


def _fill_run_stale(job_id: str, *, fill_gen: int | None = None) -> bool:
    """True when the current thread's captured fill_gen no longer matches the job.

    Pass ``fill_gen`` when the caller already holds ``_lock`` / the jobs write
    flock and has the job dict loaded — ``_job_fill_gen`` re-acquires ``_lock``
    and takes a shared flock on a second fd, which deadlocks (observed live
    after tectonic: status stuck at "Converting resume to PDF…", PDF on disk,
    fill never starts).
    """
    ctx = _fill_run_ctx.get()
    if ctx is None or ctx[0] != job_id:
        return False
    live = int(fill_gen) if fill_gen is not None else _job_fill_gen(job_id)
    return live != ctx[1]


def _persist_compiled_resume_after_tectonic(
    job_id: str,
    *,
    resume_pdf: Path,
    compile_ok: bool,
    compile_exit: int = 0,
    compile_log: Path | str | None = None,
    resume_only: bool = False,
) -> None:
    """Post-tectonic jobs.json handoff under ``_lock`` + EX flock.

    Intended lock order: ``_lock`` then ``locked_jobs_for_write``. Stale-gen
    checks MUST pass ``fill_gen=`` from the in-lock job dict — never call bare
    ``_fill_run_stale(job_id)`` here (non-reentrant ``_lock`` self-deadlock).
    """
    log_name = Path(compile_log).name if compile_log else "tectonic.log"
    with _lock:
        with locked_jobs_for_write() as data:
            job = next((j for j in data["jobs"] if j["id"] == job_id), None)
            if job is None or job.get("status") in FILL_ABORT_STATUSES:
                return
            # fill_gen from locked job — never bare _fill_run_stale(job_id).
            if _fill_run_stale(job_id, fill_gen=int(job.get("fill_gen") or 0)):
                return
            if compile_ok and resume_pdf.exists():
                job["resume_path"] = str(resume_pdf.relative_to(ROOT))
                sync_job_resume_on_disk(job)
                stamp_applied_email_if_missing(job)
                job["question"] = None
                if resume_only:
                    # Stay in tailoring until the pipeline parks on resume_ready.
                    job["status_detail"] = (
                        "Resume tailored and compiled."
                        if compile_exit == 0
                        else "Resume PDF fixed after tectonic failure."
                    )
                else:
                    job["status"] = "navigating"
                    job["status_detail"] = (
                        "Resume tailored and compiled. Preparing fill…"
                        if compile_exit == 0
                        else "Resume PDF fixed after tectonic failure. Preparing fill…"
                    )
            else:
                job["status"] = "stuck"
                job["question"] = (
                    f"resume.tex was produced but tectonic failed to "
                    f"compile it (exit {compile_exit}, see {log_name}). The LaTeX likely has "
                    "a real syntax error - can you check it, or should I have the agent fix it?"
                )
            job["updated_at"] = now_iso()


def _claim_fill_job(job_id: str) -> bool:
    """Register this job as having an active tailor/fill pipeline thread."""
    with _fill_job_guard:
        if job_id in _active_fill_jobs:
            return False
        _active_fill_jobs.add(job_id)
        return True


# Prior Cancel/Start threads may still hold the claim while exiting; wait briefly
# so a newer Start with the live fill_gen can take over instead of demoting to stuck.
_FILL_CLAIM_WAIT_S = 15.0


def _claim_fill_job_for_run(job_id: str, run_gen: int) -> bool:
    """Claim the pipeline slot for ``run_gen``, waiting out a prior thread's exit.

    Returns False when superseded (stale gen), hard-aborted, or the wait expires
    while another thread still holds the claim.
    """
    deadline = time.monotonic() + float(_FILL_CLAIM_WAIT_S)
    while True:
        if _job_fill_gen(job_id) != run_gen:
            return False
        if _claim_fill_job(job_id):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


def _release_fill_job(job_id: str) -> None:
    with _fill_job_guard:
        _active_fill_jobs.discard(job_id)


def _bind_fill_run_ctx(job_id: str, fill_run_gen: int | None = None) -> object:
    """Capture fill_gen for this pipeline thread (must match Start bump)."""
    run_gen = fill_run_gen if fill_run_gen is not None else _job_fill_gen(job_id)
    return _fill_run_ctx.set((job_id, run_gen))
# Pre-redesign holding-pen statuses (no longer a visible Skipped queue).
LEGACY_SKIP_STATUSES = frozenset({
    "skipped_manual",
    "skipped_duplicate",
    "skipped_contract",
    "skipped_easy_apply",
})
# Skip reason → (deleted_reason code, status_detail).
SKIP_REASON_TO_DELETED = {
    "duplicate": ("duplicate", "Skipped: duplicate company/role."),
    "not_us": ("non_us_location", "Skipped: not US."),
    "too_senior": ("management_track", "Skipped: too senior."),
    "contract": ("contract", "Skipped: contract/C2C."),
    "easy_apply": ("easy_apply", "Skipped: easy apply."),
    "dead_link": ("dead_link", "Skipped: dead link."),
}


def playbook_preamble() -> str:
    """PLAYBOOK.md is the agent's whole set of operating instructions for
    this project - observed live, a brand-new job session's very first
    tool call is always `read PLAYBOOK.md` before anything else happens.
    Handing it over directly in the first message (the same pre-injection
    pattern already used for the job record/address/ats_notes) skips that
    guaranteed extra round-trip. Only worth doing for a message that's
    likely to be turn 0 of a job's session - a continuation message on an
    already-running session already has this in its own history."""
    try:
        text = PLAYBOOK_FILE.read_text()
    except OSError:
        return ""
    return (
        "Here is PLAYBOOK.md in full - you haven't seen it yet this "
        "session, so this saves you the read() call you'd otherwise make "
        f"as your first action:\n\n{text}\n\n---\n\n"
    )

_lock = threading.Lock()
_running_procs: dict[str, subprocess.Popen] = {}
# _running_procs is mutated by fill/discovery threads while status/reconcile
# paths iterate it — every touchpoint takes this small dedicated lock and
# iterates only a snapshot.
_running_procs_lock = threading.Lock()
# Last job-list metadata keyed by session key. /api/status uses this in-memory
# snapshot instead of reparsing the multi-megabyte jobs.json on every poll.
_runtime_job_snapshots: dict[str, dict] = {}
# Serialized /api/jobs response. mtime catches writes from sibling processes;
# write_jobs invalidates eagerly for writes made by this server.
# Dedicated lock — never share `_lock` with JD backfills (that hung first paint
# for minutes while salary/YOE threads held `_lock` and scanned jd_full).
_jobs_list_cache_lock = threading.Lock()
_jobs_list_cache = {
    "mtime": None,
    "body_bytes": None,
    "etag": None,
    "fill_hold": None,
}
# Set after first list prewarm (or failure) so heavy backfills do not race
# cold-open /api/jobs for the GIL / disk.
_jobs_list_boot_ready = threading.Event()
_prune_settings_lock = threading.Lock()
_discovery_settings_lock = threading.Lock()
_prune_schedule_wakeup = threading.Event()
# Live fill-step stream for dashboard "Live activity" (fast fill path).
# Keyed by job_id; independent of OpenClaw session tail used by Start/agent.
_fill_activity_lock = threading.Lock()
_fill_activity: dict[str, list[dict]] = {}
_FILL_ACTIVITY_MAX = 200

# UI lifecycle: after the first dashboard tab heartbeats, the server exits when
# every client goes quiet (tab closed or crashed). Closing one of N tabs does
# not shut down while others keep heartbeating. CLI-only runs never arm.
# Set JOB_HUNTER_UI_LIFECYCLE=0 to keep a headless/dev server up forever.
UI_HEARTBEAT_TIMEOUT_S = 20
_ui_lock = threading.Lock()
_ui_clients: dict[str, float] = {}  # client_id -> last_seen (time.time)
_ui_lifecycle_armed = False
_shutdown_lock = threading.Lock()
_shutdown_requested = False
_shutdown_reason = ""
_restart_requested = False
# CHR3-001/002: Refresh with CAPTCHA/Ready hold — finally must not undo preserve.
_preserve_fill_cft_on_exit = False
_http_server: ThreadingHTTPServer | None = None
RESTART_FLAG_PATH = ROOT / "logs" / "dashboard_restart.flag"
CONTINUOUS_POLL_SUPERVISED_SH = ROOT / "scripts" / "run_continuous_poll_supervised.sh"
CONTINUOUS_POLL_PID_FILE = ROOT / "logs" / "continuous_poll_supervised.pid"
CONTINUOUS_POLL_LOCK_FILE = ROOT / "logs" / "continuous_poll_supervised.lock"
CONTINUOUS_POLL_LOG = ROOT / "logs" / "continuous_poll_supervised.out"
CONTINUOUS_POLL_STATE_FILE = ROOT / "logs" / "continuous_poll_state.json"
# While Discover runs, continuous poll is forced OFF; this file remembers
# whether to turn it back ON when Discover finishes (success/fail/abort).
CONTINUOUS_POLL_DISCOVERY_PAUSE_FILE = ROOT / "logs" / "continuous_poll_discovery_pause.json"
CONTINUOUS_POLL_ORCHESTRATOR_FILE = ROOT / "logs" / "continuous_poll_orchestrator.json"
POLL_METRICS_FILE = ROOT / "logs" / "poll_metrics.jsonl"
_continuous_poll_lock = threading.Lock()
# Catch-up lookback override for resolve_discovery_recency (days).
_catchup_lookback_override_days: int | None = None
_catchup_active = False
LAUNCHER_PID_PATH = ROOT / "logs" / "dashboard_launcher.pid"
LAUNCH_DASHBOARD_SH = Path(__file__).resolve().parent / "launch_dashboard.sh"
# Dedicated Chrome profiles / CDP — never the user's daily Chrome profile.
DASHBOARD_CHROME_PROFILE = ROOT / "dashboard_chrome_profile"  # legacy (Google Chrome era)
# The UI window runs on Chrome-for-Testing under this profile so that
# /Applications/Google Chrome.app stays free for the user's daily profile.
DASHBOARD_UI_PROFILE = ROOT / "dashboard_ui_profile"
PARTYROCK_CHROME_PROFILE = ROOT / "partyrock_chrome_profile"
# PartyRock tailor browser (Windows ChromePartyRock on WSL; OpenClaw CfT on Mac).
# Override: PARTYROCK_CHROME_USER_DATA_DIR / JOB_HUNTER_PARTYROCK_USER_DATA.
OPENCLAW_BROWSER_USER_DATA = partyrock_user_data_dir()
OPENCLAW_BROWSER_CDP_PORT = 18800
PARTYROCK_EXCLUDE_MARKERS = partyrock_exclude_markers()
# Each job gets its **own** PartyRock CDP tab via /json/new (see partyrock_tabs.py).
# Tabs close after the resume is collected; Cancel/stuck closes that job's
# target early. Parallel tailor + fill across jobs is allowed.

# Discovery progress for the dashboard status bar. Separate from
# _running_procs so the UI still shows a phase during the brief gap
# between "thread started" and the first subprocess, and after a step
# exits before the next one starts.
_discovery_lock = threading.Lock()
# Exit code returned by _run_subprocess_step when cooperatively aborted.
DISCOVERY_ABORT_EXIT = -2
FILL_ABORT_EXIT = -3
# Catalog / script maps live in discovery_sources.py (imported above).
# Polite per-source delays mean these run a few minutes at most.
INDIA_SOURCE_TIMEOUT_S = 600
US_FEED_SOURCE_TIMEOUT_S = 600
EXPRESSKAAM_SOURCE_TIMEOUT_S = 600
_SCOUT_GOT_RE = re.compile(r"got (\d+) new results from (indeed|linkedin)/")
_ATS_GOT_RE = re.compile(
    r"got (\d+) relevant results from ("
    + "|".join(ATS_SOURCE_IDS)
    + r")/"
)
_ATS_PROGRESS_RE = re.compile(r"\((\d+)/(\d+) done\)")
_INDIA_GOT_RE = re.compile(
    r"got (\d+) results from ("
    + "|".join(INDIA_ONLY_SOURCE_IDS)
    + r")/"
)
_US_FEED_GOT_RE = re.compile(
    r"got (\d+) (?:relevant )?results from ("
    + "|".join(re.escape(label) for label in US_FEED_LOG_LABEL_TO_ID)
    + r")/"
)
_BUILTIN_PROC_RE = re.compile(r"processed (\d+)/(\d+) \((\d+) usable so far\)")
_WROTE_LISTINGS_RE = re.compile(r"wrote (\d+) listings")
_WRITE_PROGRESS_RE = re.compile(r"progress:\s*(\d+)/(\d+)")
_WRITE_RICH_PROGRESS_RE = re.compile(
    r"progress:\s*(\d+)/(\d+)"
    r"(?:\s+added=(\d+))?(?:\s+pruned=(\d+))?(?:\s+skipped=(\d+))?"
)
_WRITE_PREPARING_RE = re.compile(r"preparing:\s*(\d+)\s+listings")
_WRITE_ADDED_RE = re.compile(r"\badded:\s*(\d+)\b")
_WRITE_TOMBSTONE_RE = re.compile(r"tombstoned \(([^)]+)\):\s*(\d+)")
_WRITE_SKIPPED_RE = re.compile(
    r"skipped \((already tracked|already in jobs\.json|user-deleted / blocked URL)\):\s*(\d+)"
)
_DEDUP_INPUT_RE = re.compile(r"input:\s*(\d+)\s+listings")
_DEDUP_MERGED_RE = re.compile(r"merged as duplicates:\s*(\d+)")
_DEDUP_QUALIFIED_RE = re.compile(r"qualified:\s*(\d+)")
_DEDUP_SKIPPED_RE = re.compile(r"skipped \(([^)]+)\):\s*(\d+)")
_DEDUP_JOBS_MERGED_RE = re.compile(r"merged (\d+) duplicate")
_BACKFILL_JD_PROGRESS_RE = re.compile(
    r"progress:\s*(\d+)/(\d+)"
    r"(?:\s+filled=(\d+))?(?:\s+failed=(\d+))?"
    r"(?:\s+skipped=(\d+))?(?:\s+remaining=(\d+))?"
)
_ADZUNA_SKIP_KEYS_RE = re.compile(
    r"disabled/skipped \((adzuna(?:-us)?)\): no Adzuna API keys",
    re.IGNORECASE,
)


def _empty_discovery_sources(enabled: set[str] | None = None) -> list[dict]:
    """Build per-source rows. Disabled sources start as skipped."""
    enabled = set(DISCOVERY_SOURCE_IDS) if enabled is None else set(enabled)
    rows = []
    for sid, label in DISCOVERY_SOURCE_DEFS:
        on = sid in enabled
        rows.append({
            "id": sid,
            "label": label,
            "status": "pending" if on else "skipped",
            "count": 0,
            "detail": "" if on else "Disabled",
            "enabled": on,
        })
    return rows


def _parse_enabled_sources(payload: dict | None) -> set[str] | None:
    """Return enabled source ids from a discover POST body, or None for all.

    Accepts ``sources`` as a list of ids, ``enabled_sources`` as a list or
    ``{id: bool}`` map, or ``discover_sources`` as a ``{id: bool}`` map.
    Unknown ids are ignored. Empty selection is an error at the handler (not
    here) — None means "caller omitted → use persisted settings or default all".
    """
    if not isinstance(payload, dict):
        return None
    if "discover_sources" in payload:
        raw = payload.get("discover_sources")
        if isinstance(raw, dict):
            return {sid for sid in DISCOVERY_SOURCE_IDS if raw.get(sid, False)}
    if "enabled_sources" in payload:
        raw = payload.get("enabled_sources")
        if isinstance(raw, dict):
            return {sid for sid in DISCOVERY_SOURCE_IDS if raw.get(sid, True)}
        if isinstance(raw, list):
            return {sid for sid in raw if sid in DISCOVERY_SOURCE_IDS}
        return None
    if "sources" in payload:
        raw = payload.get("sources")
        if isinstance(raw, list):
            return {sid for sid in raw if sid in DISCOVERY_SOURCE_IDS}
        if isinstance(raw, dict):
            return {sid for sid in DISCOVERY_SOURCE_IDS if raw.get(sid, True)}
    return None


_discovery_state: dict = {
    "running": False,
    "phase": None,
    "phase_label": None,
    "started_at": None,
    "finished_at": None,
    "last_finished_at": None,
    "ok": None,
    "error": None,
    # Last completed run: success | failed | interrupted | partial
    "last_outcome": None,
    "last_summary": None,
    "last_jobs_added": None,
    # Jobs added on the last fully successful run (survives incomplete finishes).
    "last_successful_jobs_added": None,
    "sources": [],
    "enabled_sources": list(DISCOVERY_SOURCE_IDS),
    "can_abort": False,
    "abort_requested": False,
    "resumed": False,
    "resume_available": False,
    "run_id": None,
    "resolve_done": None,
    "resolve_total": None,
    # Standalone POST /api/discover/resolve-links (not a full Discover scrape).
    "resolve_only": False,
    # Standalone POST /api/discover/cleanup (manual completion pipeline).
    "cleanup_only": False,
    # Current post-scrape completion step (merge, dedup_jobs, resolve, …).
    "completion_subphase": None,
    # Prior crash/abort detail for resume banner (also persisted in checkpoint).
    "last_interruption": None,
    # ISO timestamp when the current phase started (hung detection).
    "phase_entered_at": None,
    # Standardized live stats for the dashboard status bar (see
    # ``_discovery_progress_defaults`` / ``_merge_discovery_progress``).
    "progress": {},
}
# Merge bookkeeping for the active run (also persisted in the checkpoint).
_discovery_checkpoint_meta: dict = {
    "run_id": None,
    "date": None,
    "merged_paths": set(),
    "merges_ok": 0,
    "jobs_added": 0,
    "completion": default_completion(),
}
# Serialize startup auto-resume vs manual Discover clicks.
_discovery_recovery_lock = threading.Lock()
_discovery_recovery_started = False
# Periodic completion maintenance (merge/dedup/backfill/resolve/tag/prune).
_discovery_maintenance_lock = threading.Lock()
_discovery_maintenance_last_run: str | None = None


def _discovery_auto_maintenance_enabled() -> bool:
    """Periodic completion / stranded-heal loop (on by default).

    Open must stay clean without babysitting — merge orphans, finish
    missed completion phases, reconcile pause. Opt out with
    ``JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE=0``.
    """
    v = (os.environ.get("JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE") or "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def _discovery_auto_resume_enabled() -> bool:
    """Startup auto-resume of incomplete Discover (on by default).

    Opt out with ``JOBHUNTER_DISCOVERY_AUTO_RESUME=0``. Independent of
    periodic ``JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE`` (on by default).
    """
    raw = (os.environ.get("JOBHUNTER_DISCOVERY_AUTO_RESUME") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _discovery_maintenance_interval_s() -> int:
    if not _discovery_auto_maintenance_enabled():
        return 0
    raw = (os.environ.get("JOBHUNTER_DISCOVERY_MAINTENANCE_INTERVAL_SEC") or "1800").strip()
    try:
        return max(0, int(raw))
    except ValueError:
        return 1800
# Bounded missing-JD batches during completion / startup recovery.
COMPLETION_BACKFILL_JD_LIMIT = 20
COMPLETION_BACKFILL_JD_MAX_BATCHES = 5
# Active discovery procs keyed by track_key (per-source: …:src:{id}).
_discovery_procs_by_key: dict[str, subprocess.Popen] = {}
# Per-source aborts (do not set global abort_requested / do not finish discovery).
_discovery_source_aborts: set[str] = set()
_discovery_protect_proc = False  # True during write — finish write instead of killing mid-file.


class _DiscoveryProcSetView:
    """Set-like view over `_discovery_procs_by_key` values (tests + kill-all)."""

    def clear(self) -> None:
        _discovery_procs_by_key.clear()

    def __len__(self) -> int:
        return len(_discovery_procs_by_key)

    def __iter__(self):
        return iter(list(_discovery_procs_by_key.values()))

    def __bool__(self) -> bool:
        return bool(_discovery_procs_by_key)

    def discard(self, proc: subprocess.Popen) -> None:
        dead = [k for k, p in _discovery_procs_by_key.items() if p is proc]
        for k in dead:
            _discovery_procs_by_key.pop(k, None)


# Back-compat: len/list/clear/discard used by tests and older call sites.
_discovery_current_procs = _DiscoveryProcSetView()


def _discovery_source_track_key(source_id: str) -> str:
    return f"{DISCOVERY_SESSION_KEY}:src:{source_id}"


def _register_discovery_proc(track_key: str, proc: subprocess.Popen) -> None:
    with _discovery_lock:
        _discovery_procs_by_key[track_key] = proc


def _unregister_discovery_proc(track_key: str, proc: subprocess.Popen) -> None:
    with _discovery_lock:
        if _discovery_procs_by_key.get(track_key) is proc:
            _discovery_procs_by_key.pop(track_key, None)


def _kill_discovery_proc_by_key(track_key: str) -> None:
    with _discovery_lock:
        proc = _discovery_procs_by_key.get(track_key)
    if proc is not None:
        _kill_process_tree(proc)


def _source_abort_requested(source_id: str) -> bool:
    with _discovery_lock:
        return source_id in _discovery_source_aborts


DISCOVERY_PHASE_LABELS = {
    "starting": "Starting discovery…",
    "resuming": "Continuing previous run…",
    "scraping": "Scraping sources…",
    "scout": "Scouting Indeed/LinkedIn…",
    "ats": "Scraping ATS boards…",
    "builtin": "Scraping Built In…",
    "dedup": "Deduplicating listings…",
    "tracker": "Checking tracked companies…",
    "write": "Writing jobs…",
    "tagging": "Tagging & pruning jobs…",
    "dedup_jobs": "Merging duplicate jobs…",
    "resolving": "Resolving apply links…",
    "completing": "Completing discovery…",
    "backfill_jd": "Backfilling missing job descriptions…",
    "tag": "Tagging jobs from descriptions…",
    "prune": "Pruning disqualified jobs…",
    "agent_recovery": "Agent recovering from error…",
    "aborting": "Aborting discovery…",
}

# Phases that belong to the post-scrape completion pipeline.
_DISCOVERY_COMPLETION_PHASES = frozenset({
    "completing", "write", "dedup_jobs", "backfill_jd", "resolving", "tag", "prune",
})

# Statuses that mean the run still has leftover work.
_DISCOVERY_SOURCE_INCOMPLETE = frozenset({"pending", "collecting", "stopped"})
# Statuses that mean scrape+merge finished for a source (safe to skip on resume).
_DISCOVERY_SOURCE_DONE = frozenset({"completed", "merged", "skipped"})


def _source_row_is_complete(src: dict | None) -> bool:
    """True when a source should not hold Discover incomplete.

    Soft-fail (``failed``) with listings already merged is complete for the
    run — resume must not re-scrape and finish must not stay incomplete.
    """
    if not isinstance(src, dict):
        return False
    st = str(src.get("status") or "").strip().lower()
    if st in _DISCOVERY_SOURCE_DONE:
        return True
    return st == "failed" and bool(src.get("merged"))


def gateway_running_session_keys() -> set[str]:
    """Session keys with an agent turn currently running.

    Historically this shelled out to ``openclaw sessions list`` because a turn
    could outlive the local CLI client on the gateway. With OpenClaw removed,
    agent turns run in-process via ``agent_runner``, so its active-turn
    registry is authoritative — no subprocess round-trip. (Name kept for the
    call sites; there is no gateway anymore.)"""
    try:
        return agent_runner.active_turn_keys()
    except Exception as e:
        print(f"warn: gateway_running_session_keys failed: {e}")
        return set()


def is_session_running(session_key: str) -> bool:
    """Whether a specific session (one job, or the discovery run) is
    currently active. Used to stop a double-Start on the same job or a
    double-trigger of discovery - NOT a blanket "only one thing at a
    time" rule anymore. That used to be here because update_job.py and
    write_discovered_jobs.py raced each other with no coordination at all
    (see scripts/jobs_lock.py, now fixed with a real file lock) - jobs no
    longer need to be serialized against each other or against discovery
    just to keep jobs.json from getting corrupted."""
    if session_key == DISCOVERY_SESSION_KEY:
        with _discovery_lock:
            if _discovery_state["running"]:
                return True
            # Stale agent turn keys must not block Discover after reopen.
            return False
    return session_key in _running_session_keys()


def _session_running_local(session_key: str) -> bool:
    """Fast, local-only 'is this session running?' — no gateway subprocess.

    ``is_session_running`` shells out to ``openclaw sessions list`` (timeout
    15s) to catch turns still alive on the gateway after the CLI client
    exited. That authoritative check is worth it in some places, but on the
    Start request path it adds seconds of lag before tailoring can even
    begin. The double-Start race it guards is already closed by the in-lock
    status claim (``IN_PROGRESS_STATUSES``) plus this local tracked-proc
    check, so Start uses the fast path and skips the gateway round-trip."""
    if session_key == DISCOVERY_SESSION_KEY:
        with _discovery_lock:
            if _discovery_state["running"]:
                return True
    with _running_procs_lock:
        procs_snapshot = list(_running_procs.items())
    if any(k == session_key and p.poll() is None for k, p in procs_snapshot):
        return True
    try:
        return agent_runner.is_turn_active(session_key)
    except Exception:
        return False


def _prewarm_openclaw_browser_async() -> None:
    """Kick the OpenClaw CDP browser start concurrently so its subprocess
    overlaps with status writes + tailor_resume.py startup instead of
    running sequentially right before tailoring. ``openclaw browser start``
    is idempotent, so the tailor thread's own call becomes a fast no-op."""
    threading.Thread(
        target=_ensure_openclaw_managed_browser,
        daemon=True,
        name="partyrock-browser-prewarm",
    ).start()


def _running_session_keys() -> set[str]:
    with _running_procs_lock:
        local_keys = {k for k, p in _running_procs.items() if p.poll() is None}
    gateway_keys = gateway_running_session_keys()
    return local_keys | gateway_keys


def _discovery_progress_defaults() -> dict:
    """Canonical progress payload for the yellow status bar during discovery."""
    return {
        "step_total": None,
        "step_done": None,
        "added": 0,
        "pruned": 0,
        "skipped": 0,
        "merged": 0,
        "qualified": 0,
        "input_listings": 0,
        "resolve_done": 0,
        "resolve_total": 0,
        "resolve_upgraded": 0,
        "resolve_failed": 0,
        "resolve_considered": 0,
        "sources_active": 0,
        "sources_done": 0,
        "sources_total": 0,
        "listings": 0,
        "jobs_open": 0,
        "pipeline_counts": {},
        "recent_routes": [],
        "completion_pending": 0,
        "completion_inflight": 0,
        "detail": "",
        "by_reason": {},
    }


def _reset_discovery_progress_unlocked(*, jobs_added: int = 0) -> None:
    _discovery_state["progress"] = _discovery_progress_defaults()
    if jobs_added:
        _discovery_state["progress"]["added"] = int(jobs_added)


def _reset_discovery_step_progress_unlocked() -> None:
    """Clear per-step counters when discovery enters a new phase."""
    prog = _discovery_state.setdefault("progress", _discovery_progress_defaults())
    added = int(prog.get("added") or 0)
    listings = int(prog.get("listings") or 0)
    sources_active = int(prog.get("sources_active") or 0)
    sources_done = int(prog.get("sources_done") or 0)
    sources_total = int(prog.get("sources_total") or 0)
    _discovery_state["progress"] = _discovery_progress_defaults()
    prog = _discovery_state["progress"]
    prog["added"] = added
    prog["listings"] = listings
    prog["sources_active"] = sources_active
    prog["sources_done"] = sources_done
    prog["sources_total"] = sources_total


def _reset_discovery_progress(*, jobs_added: int = 0) -> None:
    with _discovery_lock:
        _reset_discovery_progress_unlocked(jobs_added=jobs_added)


def _reset_discovery_step_progress() -> None:
    with _discovery_lock:
        _reset_discovery_step_progress_unlocked()


def _merge_discovery_progress_unlocked(**fields) -> None:
    prog = _discovery_state.setdefault("progress", _discovery_progress_defaults())
    for key, val in fields.items():
        if key == "by_reason" and isinstance(val, dict):
            reasons = prog.setdefault("by_reason", {})
            for reason, count in val.items():
                reasons[str(reason)] = int(reasons.get(str(reason), 0)) + int(count)
            continue
        if key not in prog:
            continue
        if key in ("step_total", "step_done", "resolve_total", "resolve_done",
                   "resolve_upgraded", "resolve_failed", "resolve_considered",
                   "qualified", "input_listings", "listings", "sources_active",
                   "sources_done", "sources_total", "jobs_open"):
            prog[key] = None if val is None else int(val)
        elif key == "detail":
            prog[key] = str(val or "")
        elif key in ("added", "pruned", "skipped", "merged"):
            prog[key] = int(prog.get(key) or 0) + int(val or 0)
        else:
            prog[key] = val


def _merge_discovery_progress(**fields) -> None:
    with _discovery_lock:
        _merge_discovery_progress_unlocked(**fields)


def _enrich_discovery_progress_from_sources_unlocked() -> None:
    sources = list(_discovery_state.get("sources") or [])
    prog = _discovery_state.setdefault("progress", _discovery_progress_defaults())
    enabled = [s for s in sources if s.get("enabled")]
    prog["sources_active"] = sum(
        1 for s in enabled if s.get("status") == "collecting"
    )
    prog["sources_done"] = sum(
        1 for s in enabled if s.get("status") in _DISCOVERY_SOURCE_DONE
    )
    prog["sources_total"] = len(enabled)
    listings_sum = sum(int(s.get("count") or 0) for s in sources)
    # Do not clobber a known listing total with 0 when source rows were cleared
    # after scrape (write/merge/completion still need a honest listings figure).
    phase = str(_discovery_state.get("phase") or "").lower()
    scrape_phases = {
        "starting", "scraping", "scout", "builtin", "ats", "resuming", "tracker",
    }
    if listings_sum > 0:
        prog["listings"] = listings_sum
    elif phase in scrape_phases:
        prog["listings"] = listings_sum
    # else: keep prior prog["listings"] during write/dedup/completion
    jobs_added = int(_discovery_checkpoint_meta.get("jobs_added") or 0)
    if jobs_added > int(prog.get("added") or 0):
        prog["added"] = jobs_added


def _discovery_logs_dir() -> Path:
    return ROOT / "logs"


def _latest_discovery_log(mode: str) -> Path | None:
    """Best-effort newest log for a scrape/dedup mode (tests + stale-log guard)."""
    logs = _discovery_logs_dir()
    if not logs.is_dir():
        return None
    pattern = f"*{mode}*.log"
    try:
        candidates = sorted(
            logs.glob(pattern),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    except OSError:
        return None
    return candidates[0] if candidates else None


def _enrich_discovery_progress_from_logs_unlocked() -> None:
    """Fill progress counters from disk logs only when memory has none yet."""
    phase = _discovery_state.get("phase")
    if phase == "dedup":
        prog = _discovery_state.setdefault("progress", _discovery_progress_defaults())
        if int(prog.get("qualified") or 0) > 0 or int(prog.get("input_listings") or 0) > 0:
            return
        log_path = _latest_discovery_log("dedup")
        if not log_path or not log_path.is_file():
            return
        try:
            text = log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        for line in text.splitlines():
            _parse_discovery_log_line(line, "dedup")
        return
    if phase == "backfill_jd":
        prog = _discovery_state.setdefault("progress", _discovery_progress_defaults())
        if prog.get("step_done") is not None and prog.get("step_total") is not None:
            return
        # Prefer newest completion backfill log under ROOT/logs.
        logs = ROOT / "logs"
        if not logs.is_dir():
            return
        candidates = sorted(
            logs.glob("backfill_missing_jds_completion_*.log"),
            key=lambda p: p.stat().st_mtime if p.is_file() else 0,
        )
        if not candidates:
            return
        try:
            raw = candidates[-1].read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        # Apply unlocked — caller already holds ``_discovery_lock``.
        for line in raw.splitlines():
            m = _BACKFILL_JD_PROGRESS_RE.search(line)
            if not m:
                continue
            kwargs = {
                "step_done": int(m.group(1)),
                "step_total": int(m.group(2)),
            }
            if m.group(3) is not None:
                kwargs["filled"] = int(m.group(3))
            if m.group(4) is not None:
                kwargs["failed"] = int(m.group(4))
            if m.group(5) is not None:
                kwargs["skipped"] = int(m.group(5))
            if m.group(6) is not None:
                kwargs["remaining"] = int(m.group(6))
            detail_m = re.search(r"\bdetail=(\S+(?:\s+\S+)*)", line or "")
            if detail_m:
                kwargs["detail"] = detail_m.group(1)[:120]
            _set_discovery_write_progress_unlocked(**kwargs)


def _enrich_discovery_progress_from_sources() -> None:
    with _discovery_lock:
        _enrich_discovery_progress_from_sources_unlocked()


def _touch_discovery_scrape_heartbeat() -> None:
    """Lightweight progress tick while scrapers run with sparse stdout."""
    with _discovery_lock:
        if not _discovery_state.get("running"):
            return
        phase = str(_discovery_state.get("phase") or "").lower()
        if phase not in ("starting", "scraping", "scout", "builtin", "ats", "resuming", "tracker"):
            return
        _enrich_discovery_progress_from_sources_unlocked()
        prog = _discovery_state.setdefault("progress", _discovery_progress_defaults())
        active = int(prog.get("sources_active") or 0)
        done = int(prog.get("sources_done") or 0)
        total = int(prog.get("sources_total") or 0)
        listings = int(prog.get("listings") or 0)
        parts: list[str] = []
        if active:
            parts.append(f"{active} collecting")
        if total:
            parts.append(f"{done}/{total} done")
        if listings:
            parts.append(f"{listings} listings")
        if parts:
            prog["detail"] = " · ".join(parts)
        prog["heartbeat_at"] = now_iso()


def _set_discovery_write_progress_unlocked(
    *,
    step_done: int | None = None,
    step_total: int | None = None,
    added: int | None = None,
    pruned: int | None = None,
    skipped: int | None = None,
    filled: int | None = None,
    failed: int | None = None,
    remaining: int | None = None,
    detail: str | None = None,
) -> None:
    """Set write/tagging counters; caller must hold ``_discovery_lock`` when needed."""
    prog = _discovery_state.setdefault("progress", _discovery_progress_defaults())
    if step_done is not None:
        prog["step_done"] = int(step_done)
    if step_total is not None:
        prog["step_total"] = int(step_total)
    if added is not None:
        prog["added"] = int(added)
    if pruned is not None:
        prog["pruned"] = int(pruned)
    if skipped is not None:
        prog["skipped"] = int(skipped)
    if filled is not None:
        prog["filled"] = int(filled)
    if failed is not None:
        prog["failed"] = int(failed)
    if remaining is not None:
        prog["remaining"] = int(remaining)
    if detail is not None:
        prog["detail"] = str(detail)


def _set_discovery_write_progress(
    *,
    step_done: int | None = None,
    step_total: int | None = None,
    added: int | None = None,
    pruned: int | None = None,
    skipped: int | None = None,
    filled: int | None = None,
    failed: int | None = None,
    remaining: int | None = None,
    detail: str | None = None,
) -> None:
    """Set (not accumulate) write/tagging counters from live subprocess logs."""
    with _discovery_lock:
        _set_discovery_write_progress_unlocked(
            step_done=step_done,
            step_total=step_total,
            added=added,
            pruned=pruned,
            skipped=skipped,
            filled=filled,
            failed=failed,
            remaining=remaining,
            detail=detail,
        )


def _seed_tagging_progress(qualified_file: Path) -> None:
    """Prime step_total before write_discovered_jobs emits its first log line."""
    try:
        data = json.loads(qualified_file.read_text())
        total = len(data) if isinstance(data, list) else 0
    except Exception:
        total = 0
    _set_discovery_write_progress(
        step_done=0,
        step_total=total,
        detail=f"{total} listings to tag" if total else "processing listings…",
    )


def _set_discovery_phase(phase: str, error: str | None = None, *, label: str | None = None) -> None:
    with _discovery_lock:
        prev = _discovery_state.get("phase")
        _discovery_state["phase"] = phase
        _discovery_state["phase_label"] = label or DISCOVERY_PHASE_LABELS.get(phase, phase)
        if phase in _DISCOVERY_COMPLETION_PHASES:
            _discovery_state["completion_subphase"] = phase
        elif phase not in ("resuming", "scraping", "starting", "dedup", "tracker", "tagging"):
            _discovery_state["completion_subphase"] = None
        if error is not None:
            _discovery_state["error"] = error
        if prev != phase:
            _discovery_state["phase_entered_at"] = now_iso()
            _reset_discovery_step_progress_unlocked()
            _enrich_discovery_progress_from_sources_unlocked()


def _set_discovery_resolve_progress(
    done: int, total: int, *, own_phase: bool = True,
) -> None:
    """Status-bar label during apply-URL HTTP resolve.

    When ``own_phase`` is False (parallel backfill+resolve), only update
    resolve counters — keep the combined backfill phase label.
    """
    total = max(0, int(total))
    done = max(0, min(int(done), total)) if total else max(0, int(done))
    if own_phase:
        if total:
            label = f"Resolving apply links… {done}/{total}"
        else:
            label = DISCOVERY_PHASE_LABELS["resolving"]
        _set_discovery_phase("resolving", label=label)
    with _discovery_lock:
        _discovery_state["resolve_done"] = done
        _discovery_state["resolve_total"] = total
    _merge_discovery_progress(resolve_done=done, resolve_total=total)


def _discovery_abort_requested() -> bool:
    with _discovery_lock:
        return bool(_discovery_state.get("abort_requested"))


def _update_discovery_sources(
    source_ids: tuple[str, ...] | list[str],
    *,
    status: str | None = None,
    detail: str | None = None,
    counts: dict[str, int] | None = None,
    add_counts: dict[str, int] | None = None,
    only_if_status: tuple[str, ...] | None = None,
) -> None:
    """Update one or more source rows in _discovery_state['sources']."""
    id_set = set(source_ids)
    with _discovery_lock:
        for src in _discovery_state.get("sources") or []:
            if src.get("id") not in id_set:
                continue
            if only_if_status and src.get("status") not in only_if_status:
                continue
            if status is not None:
                src["status"] = status
            if detail is not None:
                src["detail"] = detail
            sid = src["id"]
            if counts and sid in counts:
                src["count"] = int(counts[sid])
            if add_counts and sid in add_counts:
                src["count"] = int(src.get("count") or 0) + int(add_counts[sid])


def _set_source_fields(source_id: str, **fields) -> None:
    with _discovery_lock:
        for src in _discovery_state.get("sources") or []:
            if src.get("id") == source_id:
                src.update(fields)
                return


def _mark_incomplete_sources_stopped() -> None:
    with _discovery_lock:
        for src in _discovery_state.get("sources") or []:
            if src.get("status") in ("pending", "collecting"):
                src["status"] = "stopped"
                if not src.get("detail"):
                    src["detail"] = "Stopped"


def _count_listings_by_site(path: Path) -> dict[str, int]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except Exception:
        return {}
    counts: dict[str, int] = {}
    if not isinstance(data, list):
        return counts
    for item in data:
        if not isinstance(item, dict):
            continue
        site = (item.get("site") or "").lower().strip()
        if site:
            counts[site] = counts.get(site, 0) + 1
    return counts


def _apply_site_counts(
    counts: dict[str, int],
    source_ids: tuple[str, ...] | list[str],
    *,
    status: str = "completed",
    zero_detail: str = "",
) -> None:
    for sid in source_ids:
        n = int(counts.get(sid, 0))
        detail = f"{n} listings" if n else zero_detail
        _set_source_fields(sid, status=status, count=n, detail=detail)


def _load_discovery_last_run() -> None:
    """Hydrate last discovery finish time from disk (survives server restart)."""
    try:
        if not DISCOVERY_LAST_RUN_FILE.exists():
            return
        data = json.loads(DISCOVERY_LAST_RUN_FILE.read_text())
        finished = data.get("finished_at") or data.get("last_finished_at")
        if not finished:
            return
        outcome = data.get("outcome")
        if not outcome:
            if data.get("ok") is True:
                outcome = "success"
            elif data.get("ok") is False:
                outcome = "failed"
        with _discovery_lock:
            if not _discovery_state.get("last_finished_at"):
                _discovery_state["last_finished_at"] = finished
            if not _discovery_state.get("finished_at"):
                _discovery_state["finished_at"] = finished
            if _discovery_state.get("ok") is None and "ok" in data:
                _discovery_state["ok"] = data.get("ok")
            if not _discovery_state.get("last_outcome") and outcome:
                _discovery_state["last_outcome"] = outcome
            if not _discovery_state.get("last_summary") and data.get("summary"):
                _discovery_state["last_summary"] = data.get("summary")
            if _discovery_state.get("last_jobs_added") is None and data.get("jobs_added") is not None:
                _discovery_state["last_jobs_added"] = data.get("jobs_added")
            if _discovery_state.get("last_successful_jobs_added") is None:
                tagged = data.get("last_successful_jobs_added")
                if tagged is not None:
                    _discovery_state["last_successful_jobs_added"] = tagged
                elif outcome == "success" and data.get("jobs_added") is not None:
                    _discovery_state["last_successful_jobs_added"] = data.get("jobs_added")
    except Exception as e:
        print(f"warn: load discovery_last_run failed: {e}")


def _persist_discovery_last_run(
    finished_at: str,
    ok: bool | None,
    *,
    outcome: str | None = None,
    summary: str | None = None,
    jobs_added: int | None = None,
) -> None:
    try:
        if not outcome:
            if ok is True:
                outcome = "success"
            elif ok is False:
                outcome = "failed"
        payload = {
            "finished_at": finished_at,
            "last_finished_at": finished_at,
            "ok": ok,
            "outcome": outcome,
            "summary": summary,
            "jobs_added": jobs_added,
        }
        if outcome == "success":
            payload["last_successful_discover_at"] = finished_at
            if jobs_added is not None:
                payload["last_successful_jobs_added"] = jobs_added
        DISCOVERY_LAST_RUN_FILE.write_text(json.dumps(payload, indent=2) + "\n")
    except Exception as e:
        print(f"warn: persist discovery_last_run failed: {e}")


def _parse_jobs_added_from_log(log_path: Path) -> int:
    """Parse ``added: N`` lines from write_discovered_jobs logs."""
    try:
        text = log_path.read_text()
    except OSError:
        return 0
    total = 0
    for line in text.splitlines():
        m = re.search(r"\badded:\s*(\d+)\b", line)
        if m:
            total += int(m.group(1))
    return total


def _parse_added_job_ids_from_log(log_path: Path) -> list[str]:
    try:
        text = log_path.read_text()
    except OSError:
        return []
    return _discovery_streaming.parse_added_job_ids_from_log(text)


def _discovery_streaming_enabled() -> bool:
    return _discovery_streaming.streaming_enabled()


def _sync_streaming_pipeline_to_progress_unlocked() -> None:
    pool = _discovery_streaming.get_active_pool()
    if pool is None:
        return
    snap = pool.snapshot()
    prog = _discovery_state.setdefault("progress", _discovery_progress_defaults())
    prog["pipeline_counts"] = snap.get("pipeline_counts") or {}
    prog["recent_routes"] = snap.get("recent_routes") or []
    prog["completion_pending"] = int(snap.get("completion_pending") or 0)
    prog["completion_inflight"] = int(snap.get("completion_inflight") or 0)


def _sync_streaming_pipeline_to_progress() -> None:
    with _discovery_lock:
        _sync_streaming_pipeline_to_progress_unlocked()


def _record_streaming_prune_reason(reason: str) -> None:
    with _discovery_lock:
        prog = _discovery_state.setdefault("progress", _discovery_progress_defaults())
        by_reason = dict(prog.get("by_reason") or {})
        by_reason[reason] = int(by_reason.get(reason) or 0) + 1
        prog["by_reason"] = by_reason
        prog["pruned"] = sum(int(v) for v in by_reason.values())
    _sync_streaming_pipeline_to_progress()


def _start_discovery_streaming_pool() -> None:
    if not _discovery_streaming_enabled():
        return
    pool = _discovery_streaming.start_completion_pool(
        workers=_discovery_streaming.completion_workers_from_env(),
        abort_check=_discovery_abort_requested,
        backfill_enabled=_discovery_backfill_jd_enabled(),
        resolve_enabled=_discovery_auto_resolve_enabled(),
        serial_completion=_discovery_serial_completion_enabled(),
        on_counts_changed=_sync_streaming_pipeline_to_progress,
    )
    pool._prune_reason_cb = _record_streaming_prune_reason  # noqa: SLF001


def _stop_discovery_streaming_pool(*, timeout_s: float = 600.0) -> None:
    _discovery_streaming.stop_completion_pool(timeout_s=timeout_s)
    with _discovery_lock:
        prog = _discovery_state.setdefault("progress", _discovery_progress_defaults())
        prog.pop("pipeline_counts", None)
        prog.pop("recent_routes", None)
        prog.pop("completion_pending", None)
        prog.pop("completion_inflight", None)


def _enqueue_jobs_from_write_log(log_path: Path | None, source_id: str) -> None:
    pool = _discovery_streaming.get_active_pool()
    if pool is None or log_path is None:
        return
    for job_id in _parse_added_job_ids_from_log(log_path):
        pool.enqueue(job_id, source_id)
    _sync_streaming_pipeline_to_progress()


def _flush_source_streaming(
    sid: str,
    listing: Path,
    *,
    today: str,
    skip_file: Path,
    merged_paths: set[str],
) -> bool:
    """Per-source dedup+write + enqueue streaming completion (when enabled)."""
    pool = _discovery_streaming.get_active_pool()
    count = _listing_total_count(listing)
    if pool and count:
        pool.record_listings(sid, count)
    key = str(listing)
    if key in merged_paths:
        return False
    if not _listing_file_nonempty(listing):
        return False
    tag = _source_qualified_tag(sid)
    qualified_file = _dedup_listing_to_qualified(listing, today, tag)
    if qualified_file is None:
        return False
    if not _listing_file_nonempty(qualified_file):
        merged_paths.add(key)
        return True
    ok, write_log = _write_discovered_qualified_files(
        [qualified_file], skip_file, write_tag=sid,
    )
    if ok:
        merged_paths.add(key)
        if pool and count:
            pool.record_listings(sid, count, merged=True)
        _enqueue_jobs_from_write_log(write_log, sid)
    return ok


def _discovery_compute_outcome(
    *,
    ok: bool,
    error: str | None,
    fully_done: bool,
    aborted: bool,
) -> tuple[str, str]:
    """Return (outcome, short summary) for last-run UI."""
    with _discovery_lock:
        sources = [dict(s) for s in (_discovery_state.get("sources") or [])]
        jobs_added = int(_discovery_checkpoint_meta.get("jobs_added") or 0)
    enabled = [s for s in sources if s.get("enabled")]
    completed = sum(1 for s in enabled if _source_row_is_complete(s))
    failed = sum(
        1 for s in enabled
        if s.get("status") == "failed" and not s.get("merged")
    )
    incomplete = sum(
        1 for s in enabled
        if s.get("status") in _DISCOVERY_SOURCE_INCOMPLETE
    )
    parts: list[str] = []
    if jobs_added:
        parts.append(f"+{jobs_added} jobs")
    elif fully_done and ok:
        parts.append("+0 jobs")
    if completed:
        parts.append(f"{completed} source{'s' if completed != 1 else ''} done")
    if failed:
        parts.append(f"{failed} failed")
    if incomplete:
        parts.append(f"{incomplete} incomplete")
    if error and not aborted:
        parts.append(error[:80])
    summary = " · ".join(parts) if parts else ("ok" if ok else (error or "finished"))

    if aborted and not fully_done:
        outcome = "interrupted" if jobs_added == 0 and completed == 0 else "partial"
    elif fully_done and ok and failed == 0:
        outcome = "success"
    elif fully_done and failed and completed:
        outcome = "partial"
    elif ok and not fully_done:
        outcome = "partial"
    else:
        outcome = "failed"
    return outcome, summary


def _atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, path)


def _load_discovery_checkpoint() -> dict | None:
    try:
        if not DISCOVERY_CHECKPOINT_FILE.exists():
            return None
        data = json.loads(DISCOVERY_CHECKPOINT_FILE.read_text())
        return data if isinstance(data, dict) else None
    except Exception as e:
        print(f"warn: load discovery_checkpoint failed: {e}")
        return None


def _clear_discovery_checkpoint() -> None:
    try:
        DISCOVERY_CHECKPOINT_FILE.unlink(missing_ok=True)
    except Exception as e:
        print(f"warn: clear discovery_checkpoint failed: {e}")


def _today_local_iso() -> str:
    return datetime.now(timezone.utc).astimezone().date().isoformat()


def _discovery_run_date() -> str:
    """Listing/checkpoint day for the active or resumable run."""
    ck_date = _discovery_checkpoint_meta.get("date")
    if isinstance(ck_date, str) and ck_date.strip():
        return ck_date.strip()
    ck = _load_discovery_checkpoint()
    if ck and isinstance(ck.get("date"), str) and ck.get("date").strip():
        return str(ck["date"]).strip()
    return _today_local_iso()


def _checkpoint_still_resumable(checkpoint: dict | None) -> bool:
    """True when an incomplete checkpoint may be resumed (within age cap)."""
    if not checkpoint or not isinstance(checkpoint, dict):
        return False
    if checkpoint.get("status") not in ("running", "incomplete", "completing"):
        return False
    ck_date = checkpoint.get("date")
    if not isinstance(ck_date, str) or not ck_date.strip():
        return False
    try:
        ck_day = (
            datetime.fromisoformat(ck_date).date()
            if "T" in ck_date
            else date.fromisoformat(ck_date)
        )
    except ValueError:
        return False
    today = datetime.now(timezone.utc).astimezone().date()
    age = (today - ck_day).days
    return 0 <= age <= CHECKPOINT_MAX_AGE_DAYS


def _checkpoint_scout_region_gaps(
    checkpoint: dict | None,
    enabled: set[str],
    *,
    regions: list[str] | None = None,
) -> dict[str, list[str]]:
    """Scout sources missing enabled regions (e.g. US after India-only run)."""
    if not checkpoint:
        return {}
    region_list = list(regions) if regions is not None else enabled_discovery_regions()
    sources = checkpoint.get("sources") or {}
    if not isinstance(sources, dict):
        return {}
    logs_dir = _discovery_logs_dir()
    out: dict[str, list[str]] = {}
    for sid in enabled:
        if sid not in SCOUT_SOURCE_IDS:
            continue
        info = sources.get(sid)
        if not isinstance(info, dict):
            info = {}
        missing = scout_missing_regions(
            sid,
            info,
            region_list,
            log_path=(logs_dir / f"scout_{sid}.log") if logs_dir else None,
        )
        if missing:
            out[sid] = missing
    return out


def _checkpoint_has_leftover(checkpoint: dict | None, enabled: set[str] | None = None) -> bool:
    """True if checkpoint has incomplete scrape work (incl. cross-day resume)."""
    if not _checkpoint_still_resumable(checkpoint):
        return False
    enabled_set = set(DISCOVERY_SOURCE_IDS) if enabled is None else set(enabled)
    regions = enabled_discovery_regions()
    return scrape_work_remaining(
        checkpoint,
        enabled_set,
        enabled_regions=regions,
        logs_dir=_discovery_logs_dir(),
    )


def _reset_checkpoint_meta(
    *,
    run_id: str | None = None,
    date: str | None = None,
    merged_paths: set[str] | None = None,
    merges_ok: int = 0,
    jobs_added: int = 0,
    completion: dict[str, bool] | None = None,
) -> None:
    _discovery_checkpoint_meta["run_id"] = run_id
    _discovery_checkpoint_meta["date"] = date
    _discovery_checkpoint_meta["merged_paths"] = set(merged_paths or ())
    _discovery_checkpoint_meta["merges_ok"] = int(merges_ok or 0)
    _discovery_checkpoint_meta["jobs_added"] = int(jobs_added or 0)
    if completion is not None:
        _discovery_checkpoint_meta["completion"] = normalize_completion(completion)


def _checkpoint_completion() -> dict[str, bool]:
    return normalize_completion(_discovery_checkpoint_meta.get("completion"))


def _mark_completion_phase_done(phase: str) -> None:
    _discovery_checkpoint_meta["completion"] = mark_phase_done(
        _checkpoint_completion(), phase,
    )


def _sync_completion_merge_phase(*, date: str | None = None) -> None:
    """Mark merge done when no nonempty unmerged listings remain."""
    day = date or _discovery_checkpoint_meta.get("date") or _today_local_iso()
    merged = set(_discovery_checkpoint_meta.get("merged_paths") or ())
    orphans = scan_orphan_listings(
        LISTINGS_DIR,
        date=str(day),
        merged_paths=merged,
        enabled_ids=_discovery_enabled_set(),
    )
    unmerged = _discovery_unmerged_nonempty_paths(date=str(day), merged_paths=merged)
    if not orphans and not unmerged:
        _mark_completion_phase_done("merge")


def _load_checkpoint_completion(checkpoint: dict | None) -> dict[str, bool]:
    if not checkpoint:
        return default_completion()
    return normalize_completion(checkpoint.get("completion"))


def _checkpoint_needs_completion(checkpoint: dict | None) -> bool:
    if not checkpoint:
        return False
    if scrape_work_remaining(checkpoint):
        return False
    return needs_completion(checkpoint)


def _discovery_effective_started_at(*, state: dict | None = None) -> str | None:
    """Best-effort run start time for UI runtime (checkpoint, run_id, or session)."""
    s = state if state is not None else _discovery_state
    started = s.get("started_at")
    if started:
        return str(started)
    run_id = s.get("run_id") or _discovery_checkpoint_meta.get("run_id")
    if run_id:
        return str(run_id)
    ck = _load_discovery_checkpoint()
    if ck:
        ck_started = ck.get("started_at") or ck.get("run_id")
        if ck_started:
            return str(ck_started)
    return None


def _record_last_interruption(
    *,
    kind: str,
    detail: str,
    phase: str | None = None,
    exit_code: int | None = None,
) -> None:
    """Remember why the last discovery run stopped mid-pipeline."""
    rec = {
        "at": now_iso(),
        "kind": kind,
        "detail": detail,
        "phase": phase,
        "exit_code": exit_code,
    }
    with _discovery_lock:
        _discovery_state["last_interruption"] = rec


def _sync_live_source_merge_status(*, date: str | None = None) -> None:
    """Mark live source rows merged when their listing path is in merged_paths."""
    with _discovery_lock:
        phase = _discovery_state.get("phase") or ""
    if phase not in _DISCOVERY_COMPLETION_PHASES:
        return
    day = date or _discovery_checkpoint_meta.get("date") or _today_local_iso()
    merged = set(_discovery_checkpoint_meta.get("merged_paths") or ())
    if not merged:
        return
    with _discovery_lock:
        for src in _discovery_state.get("sources") or []:
            if not src.get("enabled"):
                continue
            sid = src.get("id")
            if not sid:
                continue
            try:
                listing = str(_source_listing_path(str(day), sid))
            except ValueError:
                continue
            if listing not in merged:
                continue
            if src.get("status") in ("completed", "collecting", "pending", "stopped", "merged", "failed"):
                n = int(src.get("count") or 0)
                src["status"] = "merged"
                if "merged" not in (src.get("detail") or "").lower():
                    src["detail"] = f"{n} listings · merged" if n else "Merged"


def _sources_from_checkpoint(
    checkpoint: dict,
    enabled: set[str],
    *,
    scrape_done: bool = False,
    date: str | None = None,
    merged_paths: set[str] | None = None,
) -> list[dict]:
    """Build UI source rows from a checkpoint, applying current enabled set."""
    rows = _empty_discovery_sources(enabled)
    prior = checkpoint.get("sources") or {}
    if not isinstance(prior, dict):
        prior = {}
    day = date or checkpoint.get("date") or _today_local_iso()
    merged_set = (
        merged_paths
        if merged_paths is not None
        else set(checkpoint.get("merged_paths") or [])
    )
    for src in rows:
        sid = src["id"]
        if not src.get("enabled"):
            continue
        info = prior.get(sid)
        if not isinstance(info, dict):
            info = {}
        st = info.get("status") or "pending"
        n = int(info.get("count") or 0)
        listing = str(info.get("listing_path") or "")
        if not listing:
            try:
                listing = str(_source_listing_path(str(day), sid))
            except ValueError:
                listing = ""
        is_merged = bool(info.get("merged")) or bool(listing and listing in merged_set)

        if scrape_done and st in ("pending", "collecting"):
            if is_merged:
                st = "merged"
            elif listing and _listing_file_nonempty(Path(listing)):
                st = "completed"
            elif n > 0:
                st = "completed"
            else:
                st = "skipped"
        if scrape_done and st == "failed" and is_merged:
            st = "merged"

        if st == "merged" or (st == "completed" and is_merged and scrape_done):
            src["status"] = "merged"
            src["count"] = n
            src["merged"] = True
            src["detail"] = info.get("detail") or (
                f"{n} listings · merged" if n else "Merged"
            )
        elif st == "completed":
            src["status"] = "completed"
            src["count"] = n
            src["merged"] = is_merged
            src["detail"] = info.get("detail") or (f"{n} listings" if n else "Done")
        elif st == "skipped":
            src["status"] = "skipped"
            src["count"] = n
            src["merged"] = False
            src["detail"] = info.get("detail") or "No listings"
        elif st in ("stopped", "failed", "collecting", "pending"):
            src["status"] = "stopped" if st == "collecting" else st
            src["count"] = n
            src["merged"] = is_merged
            src["detail"] = info.get("detail") or (
                "Interrupted" if st in ("collecting", "pending", "stopped") else ""
            )
    return rows


def _flush_discovery_checkpoint(status: str = "running") -> None:
    """Persist per-source progress so a crash/quit can resume later.

    Safe to call often; uses atomic replace. Does nothing if discovery is not
    running and status is still 'running' (idle banner uses incomplete).
    """
    try:
        _sync_live_source_merge_status()
        with _discovery_lock:
            running = bool(_discovery_state.get("running"))
            sources_live = [dict(s) for s in (_discovery_state.get("sources") or [])]
            enabled = list(_discovery_state.get("enabled_sources") or DISCOVERY_SOURCE_IDS)
            started_at = _discovery_effective_started_at(state=_discovery_state)
            if started_at and not _discovery_state.get("started_at"):
                _discovery_state["started_at"] = started_at
            run_id = (
                _discovery_state.get("run_id")
                or _discovery_checkpoint_meta.get("run_id")
                or started_at
                or now_iso()
            )
            date = _discovery_checkpoint_meta.get("date") or _today_local_iso()
            merged_paths = sorted(_discovery_checkpoint_meta.get("merged_paths") or [])
            merges_ok = int(_discovery_checkpoint_meta.get("merges_ok") or 0)
            completion = _checkpoint_completion()
            last_interruption = _discovery_state.get("last_interruption")
            if not running and status == "running":
                # Only mark incomplete from an active flush path.
                status = "incomplete"
        sources_map: dict[str, dict] = {}
        for src in sources_live:
            sid = src.get("id")
            if not sid:
                continue
            listing = ""
            try:
                listing = str(_source_listing_path(date, sid))
            except ValueError:
                listing = ""
            sources_map[sid] = {
                "status": src.get("status") or "pending",
                "count": int(src.get("count") or 0),
                "detail": src.get("detail") or "",
                "enabled": bool(src.get("enabled", True)),
                "listing_path": listing,
                "merged": listing in merged_paths if listing else False,
            }
        payload = {
            "version": CHECKPOINT_VERSION,
            "run_id": run_id,
            "date": date,
            "started_at": started_at,
            "updated_at": now_iso(),
            "status": status,
            "enabled_sources": enabled,
            "sources": sources_map,
            "merged_paths": merged_paths,
            "merges_ok": merges_ok,
            "jobs_added": int(_discovery_checkpoint_meta.get("jobs_added") or 0),
            "completion": completion,
        }
        if last_interruption:
            payload["last_interruption"] = last_interruption
        _atomic_write_json(DISCOVERY_CHECKPOINT_FILE, payload)
    except Exception as e:
        print(f"warn: flush discovery_checkpoint failed: {e}")


def _hydrate_discovery_resume_banner() -> None:
    """On server start: surface incomplete discovery for click-to-resume / auto-resume.

    Normalizes stuck ``running`` / mid-flight ``completing`` to a resumable
    disk state so reopen never leaves a forever-running checkpoint.
    """
    checkpoint = _load_discovery_checkpoint()
    if not checkpoint:
        return
    if not _checkpoint_still_resumable(checkpoint):
        _clear_discovery_checkpoint()
        return
    if checkpoint.get("status") not in ("running", "incomplete", "completing"):
        return
    # Process died while status said running → normalize collecting sources.
    sources = checkpoint.get("sources") or {}
    if isinstance(sources, dict):
        changed = checkpoint.get("status") == "running"
        for sid, info in sources.items():
            if not isinstance(info, dict):
                continue
            if info.get("status") in ("pending", "collecting"):
                info["status"] = "stopped"
                if not info.get("detail"):
                    info["detail"] = "Interrupted"
                changed = True
        if changed:
            # Prefer incomplete for scrape leftover; completing when only
            # post-scrape phases remain (both are resumable).
            scrape_left = scrape_work_remaining(
                checkpoint,
                set(checkpoint.get("enabled_sources") or DISCOVERY_SOURCE_IDS),
                enabled_regions=enabled_discovery_regions(),
                logs_dir=_discovery_logs_dir(),
            )
            checkpoint["status"] = "incomplete" if scrape_left else (
                "completing" if needs_completion(checkpoint) else "incomplete"
            )
            checkpoint["updated_at"] = now_iso()
            _record_last_interruption(
                kind="shutdown",
                detail="Discovery stopped mid-run (dashboard closed or process died)",
                phase=checkpoint.get("status"),
            )
            try:
                _atomic_write_json(DISCOVERY_CHECKPOINT_FILE, checkpoint)
            except Exception as e:
                print(f"warn: normalize discovery_checkpoint failed: {e}")
    last_intr = checkpoint.get("last_interruption")
    if isinstance(last_intr, dict):
        with _discovery_lock:
            _discovery_state["last_interruption"] = last_intr
    enabled_raw = checkpoint.get("enabled_sources")
    if isinstance(enabled_raw, list) and enabled_raw:
        enabled = {sid for sid in enabled_raw if sid in DISCOVERY_SOURCE_IDS}
    else:
        enabled = set(DISCOVERY_SOURCE_IDS)
    if not _checkpoint_has_leftover(checkpoint, enabled):
        if _checkpoint_needs_completion(checkpoint):
            # Scrape finished — surface completion resume, not a full re-scrape.
            rows = _sources_from_checkpoint(
                checkpoint,
                enabled,
                scrape_done=True,
                date=checkpoint.get("date"),
                merged_paths=set(checkpoint.get("merged_paths") or []),
            )
            completion = _load_checkpoint_completion(checkpoint)
            next_phase = next_incomplete_phase(completion) or "completing"
            auto = _discovery_auto_resume_enabled()
            with _discovery_lock:
                if _discovery_state.get("running"):
                    return
                _discovery_state.update({
                    "running": False,
                    "phase": None,
                    "phase_label": None,
                    "started_at": checkpoint.get("started_at") or checkpoint.get("run_id"),
                    "finished_at": None,
                    "last_finished_at": _discovery_state.get("last_finished_at"),
                    "ok": False,
                    "error": (
                        "Completing previous run…"
                        if auto
                        else "Completing previous run — click Discover to continue"
                    ),
                    "last_outcome": "interrupted",
                    "last_summary": f"Will finish {next_phase.replace('_', ' ')}",
                    "last_jobs_added": checkpoint.get("jobs_added"),
                    "sources": rows,
                    "enabled_sources": sorted(enabled, key=lambda s: DISCOVERY_SOURCE_IDS.index(s)),
                    "can_abort": False,
                    "abort_requested": False,
                    "resumed": True,
                    "resume_available": True,
                    "run_id": checkpoint.get("run_id"),
                })
            _reset_checkpoint_meta(
                run_id=checkpoint.get("run_id"),
                date=checkpoint.get("date"),
                merged_paths=set(checkpoint.get("merged_paths") or []),
                merges_ok=int(checkpoint.get("merges_ok") or 0),
                jobs_added=int(checkpoint.get("jobs_added") or 0),
                completion=completion,
            )
            return
        _close_idle_completed_checkpoint(checkpoint, trigger="hydrate")
        return
    rows = _sources_from_checkpoint(checkpoint, enabled)
    auto = _discovery_auto_resume_enabled()
    with _discovery_lock:
        if _discovery_state.get("running"):
            return
        last_finished = _discovery_state.get("last_finished_at") or _discovery_state.get("finished_at")
        last_outcome = _discovery_state.get("last_outcome") or "interrupted"
        last_summary = _discovery_state.get("last_summary")
        jobs_added = checkpoint.get("jobs_added")
        if jobs_added is None:
            jobs_added = _discovery_state.get("last_jobs_added")
        _discovery_state.update({
            "running": False,
            "phase": None,
            "phase_label": None,
            "started_at": checkpoint.get("started_at"),
            "finished_at": None,
            "last_finished_at": last_finished,
            "ok": False,
            "error": (
                "Incomplete — auto-resuming…"
                if auto
                else "Incomplete — click Discover to continue"
            ),
            "last_outcome": last_outcome if last_outcome != "success" else "interrupted",
            "last_summary": last_summary or "Incomplete — will continue",
            "last_jobs_added": jobs_added,
            "sources": rows,
            "enabled_sources": sorted(enabled, key=lambda s: DISCOVERY_SOURCE_IDS.index(s)),
            "can_abort": False,
            "abort_requested": False,
            "resumed": False,
            "resume_available": True,
            "run_id": checkpoint.get("run_id"),
        })
    _reset_checkpoint_meta(
        run_id=checkpoint.get("run_id"),
        date=checkpoint.get("date"),
        merged_paths=set(checkpoint.get("merged_paths") or []),
        merges_ok=int(checkpoint.get("merges_ok") or 0),
        jobs_added=int(checkpoint.get("jobs_added") or 0),
        completion=_load_checkpoint_completion(checkpoint),
    )


def _discovery_unmerged_nonempty_paths(
    *,
    date: str | None = None,
    merged_paths: set[str] | None = None,
    enabled_ids: set[str] | None = None,
) -> list[str]:
    """Nonempty listing files that still need ingest (not in ``merged_paths``).

    Used to avoid reporting Discover success / clearing the checkpoint when
    scrape finished but ``write_discovered_jobs`` never ingested qualified
    listings (merge/write failure).
    """
    day = date or _discovery_checkpoint_meta.get("date") or _today_local_iso()
    merged = set(
        listing_path_key(p)
        for p in (
            merged_paths
            if merged_paths is not None
            else (_discovery_checkpoint_meta.get("merged_paths") or ())
        )
    )
    if enabled_ids is None:
        with _discovery_lock:
            enabled_ids = {
                str(s.get("id") or "")
                for s in (_discovery_state.get("sources") or [])
                if s.get("enabled") and s.get("id")
            }
    out: list[str] = []
    for sid in sorted(enabled_ids):
        try:
            listing = _source_listing_path(str(day), sid)
        except ValueError:
            continue
        key = listing_path_key(listing)
        if key in merged:
            continue
        if _listing_file_nonempty(listing):
            out.append(str(listing))
    return out


def _discovery_run_fully_complete() -> bool:
    """True when sources, merges, and completion phases are all done."""
    with _discovery_lock:
        sources = list(_discovery_state.get("sources") or [])
    enabled_rows = [s for s in sources if s.get("enabled")]
    if enabled_rows:
        for src in enabled_rows:
            if not _source_row_is_complete(src):
                return False
        merged = set(_discovery_checkpoint_meta.get("merged_paths") or ())
        date = _discovery_checkpoint_meta.get("date") or _today_local_iso()
        for src in enabled_rows:
            st = src.get("status")
            ingested = st in ("completed", "merged") or (
                st == "failed" and src.get("merged")
            )
            if not ingested:
                continue
            if int(src.get("count") or 0) <= 0:
                continue
            sid = str(src.get("id") or "")
            if not sid:
                continue
            try:
                listing = _source_listing_path(str(date), sid)
            except ValueError:
                continue
            listing_keys = {listing_path_key(p) for p in merged}
            if listing_path_key(listing) not in listing_keys and str(listing) not in merged:
                return False
    if not completion_all_done(_checkpoint_completion()):
        return False
    day = _discovery_checkpoint_meta.get("date") or _today_local_iso()
    merged = set(_discovery_checkpoint_meta.get("merged_paths") or ())
    if _discovery_unmerged_nonempty_paths(date=str(day), merged_paths=merged):
        return False
    orphans = scan_orphan_listings(
        LISTINGS_DIR,
        date=str(day),
        merged_paths=merged,
        enabled_ids=_discovery_enabled_set(),
    )
    return not orphans


def _begin_discovery(enabled: set[str] | None = None, *, fresh: bool = False) -> bool:
    """Mark discovery as running. Returns False if already running.

    Default: resume incomplete same-day checkpoint (skip completed sources).
    Pass fresh=True to clear the checkpoint and start a new pass (still
    skips already-known URLs at scrape/write time).
    """
    enabled_ids = set(DISCOVERY_SOURCE_IDS) if enabled is None else (set(enabled) & set(DISCOVERY_SOURCE_IDS))
    region_gaps: dict[str, list[str]] = {}
    if fresh:
        _clear_discovery_checkpoint()
        checkpoint = None
        resuming = False
        scrape_leftover = False
        completion_leftover = False
    else:
        checkpoint = _load_discovery_checkpoint()
        scrape_leftover = _checkpoint_has_leftover(checkpoint, enabled_ids)
        completion_leftover = bool(
            checkpoint and not scrape_leftover and _checkpoint_needs_completion(checkpoint)
        )
        resuming = scrape_leftover or completion_leftover
        if resuming and checkpoint:
            region_gaps = _checkpoint_scout_region_gaps(checkpoint, enabled_ids)
    with _discovery_lock:
        if _discovery_state["running"]:
            return False
        # Preserve last_finished_at / last_outcome across a new run so the UI
        # can still show prior status until this run completes.
        last_finished = _discovery_state.get("last_finished_at") or _discovery_state.get("finished_at")
        last_outcome = _discovery_state.get("last_outcome")
        last_summary = _discovery_state.get("last_summary")
        last_jobs_added = _discovery_state.get("last_jobs_added")
        last_successful_jobs_added = _discovery_state.get("last_successful_jobs_added")
        if resuming and checkpoint:
            sources = _sources_from_checkpoint(
                checkpoint,
                enabled_ids,
                scrape_done=not scrape_leftover,
                date=checkpoint.get("date"),
                merged_paths=set(checkpoint.get("merged_paths") or []),
            )
            if scrape_leftover:
                # Mark leftover enabled sources pending so the UI shows work ahead;
                # completed ones keep their counts from the checkpoint.
                for src in sources:
                    if not src.get("enabled"):
                        continue
                    sid = src.get("id") or ""
                    if sid in region_gaps:
                        src["status"] = "pending"
                        src["detail"] = f"Region gap: {', '.join(region_gaps[sid])}"
                        continue
                    # Soft-fail but already merged: do not re-queue scrape.
                    # scrape_work_remaining skips these; keep UI status.
                    if (
                        src.get("status") == "failed"
                        and src.get("merged")
                        and sid not in region_gaps
                    ):
                        continue
                    if src.get("status") in _DISCOVERY_SOURCE_INCOMPLETE or src.get("status") == "failed":
                        src["status"] = "pending"
                        src["detail"] = "Continuing…"
                phase = "resuming"
            else:
                phase = "completing"
            run_id = checkpoint.get("run_id") or now_iso()
            started_at = checkpoint.get("started_at") or now_iso()
            merged_paths = set(checkpoint.get("merged_paths") or [])
            merges_ok = int(checkpoint.get("merges_ok") or 0)
            jobs_added = int(checkpoint.get("jobs_added") or 0)
            date = checkpoint.get("date") or _today_local_iso()
            completion = _load_checkpoint_completion(checkpoint)
        else:
            sources = _empty_discovery_sources(enabled_ids)
            run_id = now_iso()
            started_at = run_id
            phase = "starting"
            merged_paths = set()
            merges_ok = 0
            jobs_added = 0
            date = _today_local_iso()
            completion = default_completion()
        # Parallel default: every enabled incomplete source shows collecting
        # immediately on Discover (skip-urls/tracker prep must not leave ATS
        # idle at pending/0). Serial opt-out keeps pending until each batch.
        if _discovery_parallel_ats_with_pre_enabled() and phase in (
            "starting", "resuming",
        ):
            for src in sources:
                if not src.get("enabled"):
                    continue
                if src.get("status") == "pending":
                    src["status"] = "collecting"
                    if not (src.get("detail") or "").strip():
                        src["detail"] = "Starting…"
        _discovery_state.update({
            "running": True,
            "phase": phase,
            "phase_label": DISCOVERY_PHASE_LABELS[phase],
            "started_at": started_at,
            "finished_at": None,
            "last_finished_at": last_finished,
            "last_outcome": last_outcome,
            "last_summary": last_summary,
            "last_jobs_added": last_jobs_added,
            "last_successful_jobs_added": last_successful_jobs_added,
            "ok": None,
            "error": None,
            "sources": sources,
            "enabled_sources": sorted(enabled_ids, key=lambda s: DISCOVERY_SOURCE_IDS.index(s)),
            "can_abort": True,
            "abort_requested": False,
            "resumed": resuming,
            "resume_available": False,
            "run_id": run_id,
            "resolve_done": None,
            "resolve_total": None,
            "progress": _discovery_progress_defaults(),
        })
        _reset_discovery_progress_unlocked(jobs_added=jobs_added)
        _enrich_discovery_progress_from_sources_unlocked()
        _discovery_procs_by_key.clear()
        _discovery_source_aborts.clear()
    _reset_checkpoint_meta(
        run_id=run_id, date=date, merged_paths=merged_paths, merges_ok=merges_ok,
        jobs_added=jobs_added, completion=completion,
    )
    _flush_discovery_checkpoint("running")
    # Discover and continuous poll must not run together: stop poll first and
    # remember whether to restore when this run finishes.
    try:
        _pause_continuous_poll_for_discovery()
    except Exception as e:
        print(f"warn: pause continuous poll for discovery failed: {e}")
    return True


def _discovery_enabled_set() -> set[str]:
    with _discovery_lock:
        raw = _discovery_state.get("enabled_sources")
        if isinstance(raw, list) and raw:
            return {sid for sid in raw if sid in DISCOVERY_SOURCE_IDS}
        return set(DISCOVERY_SOURCE_IDS)


def _finish_discovery(ok: bool, error: str | None = None) -> None:
    global _discovery_protect_proc
    finished = now_iso()
    fully_done = _discovery_run_fully_complete()
    aborted = _discovery_abort_requested() or (
        isinstance(error, str) and "abort" in error.lower()
    )
    outcome, summary = _discovery_compute_outcome(
        ok=ok, error=error, fully_done=fully_done, aborted=aborted,
    )
    jobs_added = int(_discovery_checkpoint_meta.get("jobs_added") or 0)
    with _discovery_lock:
        last_phase = (
            _discovery_state.get("phase")
            or _discovery_state.get("completion_subphase")
        )
        _discovery_state.update({
            "running": False,
            "phase": None,
            "phase_label": None,
            "completion_subphase": None,
            "phase_entered_at": None,
            "finished_at": finished,
            "last_finished_at": finished,
            "ok": ok,
            "error": error,
            "last_outcome": outcome,
            "last_summary": summary,
            "last_jobs_added": jobs_added,
            "can_abort": False,
            "abort_requested": False,
            "resumed": False,
            "resume_available": not fully_done,
        })
        # Keep sources for post-run hover inspection.
        _discovery_procs_by_key.clear()
        _discovery_source_aborts.clear()
        _discovery_protect_proc = False
    if outcome == "success":
        with _discovery_lock:
            _discovery_state["last_successful_jobs_added"] = jobs_added
    _persist_discovery_last_run(
        finished, ok, outcome=outcome, summary=summary, jobs_added=jobs_added,
    )
    if outcome == "success":
        _record_successful_discover(finished, jobs_added=jobs_added)
    if fully_done:
        _clear_discovery_checkpoint()
        _reset_checkpoint_meta()
    else:
        if not aborted:
            _record_last_interruption(
                kind="incomplete",
                detail=error or "Discovery incomplete — will resume on reopen",
                phase=last_phase,
            )
        _flush_discovery_checkpoint("incomplete")
        with _discovery_lock:
            if not _discovery_state.get("error"):
                if _discovery_auto_resume_enabled():
                    _discovery_state["error"] = (
                        "Incomplete — will auto-resume on reopen"
                    )
                else:
                    _discovery_state["error"] = "Incomplete — click Discover to continue"
    # Catch-up completion: never leave orch stuck in catchup when intent stays
    # ON — partial/incomplete catch-up still flips to lean polling (P0 coverage).
    global _catchup_lookback_override_days, _catchup_active
    was_catchup = _catchup_active or (
        (_discovery_state.get("mode") == "catchup")
        if isinstance(_discovery_state, dict) else False
    )
    try:
        with _discovery_lock:
            was_catchup = was_catchup or (_discovery_state.get("mode") == "catchup")
            _discovery_state.pop("mode", None)
    except Exception:
        pass
    orch = _poll_orchestrator.read_orchestrator(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
    intent_on = (orch.get("intent") == "on") or was_catchup
    if was_catchup and intent_on and not aborted:
        if fully_done:
            try:
                _seed_poll_after_catchup()
            except Exception as e:
                print(f"warn: catch-up seed failed: {e}")
        try:
            _poll_orchestrator.mark_catchup_done_polling(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
        except Exception as e:
            print(f"warn: orchestrator catchup→polling failed: {e}")
        # Partial catch-up must not strand an incomplete merge forever — clear
        # so lean poll is not blocked by a dead checkpoint waiting for resume.
        if not fully_done:
            try:
                _backup_discovery_checkpoint(suffix="catchup-partial")
                _heal_stranded_discovery_checkpoint(reason="catchup_partial")
            except Exception as e:
                print(f"warn: catch-up partial checkpoint heal failed: {e}")
    _catchup_lookback_override_days = None
    _catchup_active = False
    try:
        _restore_continuous_poll_after_discovery()
    except Exception as e:
        print(f"warn: restore continuous poll after discovery failed: {e}")
    try:
        _drain_cleanup_pending()
    except Exception as e:
        print(f"warn: drain cleanup after discovery failed: {e}")


# normalize_source_days / normalize_default_days / normalize_source_days_map /
# normalize_builtin_days_since_updated / _clamp_source_days / _coerce_bool /
# _load_source_days_from_raw / _normalize_ats_fetch_mode live in
# discovery_normalize.py (imported above; names kept for callers/tests).


def load_discovery_settings() -> dict:
    # US discovery is the default; India is opt-in (see India region model).
    defaults = {
        "builtin_days_since_updated": BUILTIN_DEFAULT_DAYS,
        "discover_us": True,
        "discover_india": False,
        "last_successful_discover_at": None,
        "last_successful_jobs_added": None,
        "source_days": {},
        "discover_sources": None,
        "ats_fetch_mode": "hot",
        "default_days": None,
    }
    with _discovery_settings_lock:
        try:
            raw = json.loads(DISCOVERY_SETTINGS_FILE.read_text())
        except (OSError, json.JSONDecodeError, TypeError):
            return dict(defaults)
    if not isinstance(raw, dict):
        return dict(defaults)
    source_days = _load_source_days_from_raw(raw)
    days = source_days.get("builtin", BUILTIN_DEFAULT_DAYS)
    last_ok = raw.get("last_successful_discover_at")
    if not isinstance(last_ok, str) or not last_ok.strip():
        last_ok = None
    last_success_jobs = raw.get("last_successful_jobs_added")
    if last_success_jobs is not None:
        try:
            last_success_jobs = int(last_success_jobs)
            if last_success_jobs < 0:
                last_success_jobs = None
        except (TypeError, ValueError):
            last_success_jobs = None
    else:
        last_success_jobs = None
    discover_sources_raw = raw.get("discover_sources")
    if isinstance(discover_sources_raw, dict):
        discover_sources = _normalize_discover_sources_map(discover_sources_raw)
    else:
        discover_sources = None
    try:
        default_days = normalize_default_days(raw.get("default_days"))
    except ValueError:
        default_days = None
    return {
        "builtin_days_since_updated": days,
        "discover_us": _coerce_bool(raw.get("discover_us"), True),
        "discover_india": _coerce_bool(raw.get("discover_india"), False),
        "last_successful_discover_at": last_ok,
        "last_successful_jobs_added": last_success_jobs,
        "source_days": source_days,
        "discover_sources": discover_sources,
        "ats_fetch_mode": _normalize_ats_fetch_mode(raw.get("ats_fetch_mode", "hot")),
        "default_days": default_days,
    }


def _default_discover_sources_map(*, enabled: bool = False) -> dict[str, bool]:
    return {sid: enabled for sid in DISCOVERY_SOURCE_IDS}


def _normalize_discover_sources_map(raw: dict) -> dict[str, bool]:
    out = _default_discover_sources_map(enabled=False)
    for sid in DISCOVERY_SOURCE_IDS:
        if sid in raw:
            out[sid] = _coerce_bool(raw[sid], False)
    for sid in INDIA_ONLY_SOURCE_IDS:
        if sid not in raw:
            out[sid] = False
    return out


# _normalize_ats_fetch_mode imported from discovery_normalize


def enabled_sources_from_settings() -> set[str]:
    """Enabled catalog ids from persisted discover_sources (or all when unset)."""
    s = load_discovery_settings()
    ds = s.get("discover_sources")
    if not isinstance(ds, dict):
        return set(DISCOVERY_SOURCE_IDS)
    enabled = {sid for sid, on in ds.items() if on and sid in DISCOVERY_SOURCE_IDS}
    regions = enabled_discovery_regions()
    if "india" not in regions:
        enabled -= set(INDIA_ONLY_SOURCE_IDS)
    return enabled if enabled else set(DISCOVERY_SOURCE_IDS)


def _apply_discover_http_env() -> None:
    """Discover never sends If-None-Match / fingerprint-gates listings."""
    os.environ["JOBHUNTER_LISTING_CONDITIONAL"] = "0"
    os.environ["JOBHUNTER_FINGERPRINT_GATE"] = "0"


def _apply_dashboard_env_defaults() -> None:
    """Sync persisted discovery settings into child-process env defaults."""
    # Only override ATS mode when the key was explicitly persisted — empty/missing
    # settings keep an operator env (e.g. JOBHUNTER_ATS_FETCH_MODE=full).
    explicit_mode = None
    try:
        raw = json.loads(DISCOVERY_SETTINGS_FILE.read_text())
        if isinstance(raw, dict) and "ats_fetch_mode" in raw:
            explicit_mode = _normalize_ats_fetch_mode(raw.get("ats_fetch_mode"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        explicit_mode = None
    if explicit_mode:
        os.environ["JOBHUNTER_ATS_FETCH_MODE"] = explicit_mode
    else:
        os.environ.setdefault("JOBHUNTER_ATS_FETCH_MODE", "hot")
    # Stamp-first write path is the dashboard default unless the operator unset it.
    os.environ.setdefault("WRITE_DISCOVERED_STAMP_FIRST", "1")
    _apply_discover_http_env()


_discovery_skip_urls_cache: dict = {"key": None}


def _discovery_skip_urls_fingerprint(
    skip_urls_file: Path, listing_paths: list[Path],
) -> tuple:
    db = ROOT / "data" / "jobs.db"
    try:
        db_mtime = db.stat().st_mtime if db.is_file() else 0.0
    except OSError:
        db_mtime = 0.0
    listing_sig = tuple(
        (str(p), (p.stat().st_mtime if p.is_file() else 0.0))
        for p in listing_paths
    )
    return (str(skip_urls_file), db_mtime, listing_sig)


def _write_discovery_skip_urls(
    skip_urls_file: Path,
    listing_paths: list[Path],
    *,
    force: bool = False,
) -> None:
    """Write skip-urls; skip rebuild when jobs.db + listing mtimes match last write."""
    key = _discovery_skip_urls_fingerprint(skip_urls_file, listing_paths)
    if (
        not force
        and skip_urls_file.is_file()
        and _discovery_skip_urls_cache.get("key") == key
    ):
        print("discovery skip-urls: reused (jobs/listings unchanged)")
        return
    from known_job_urls import load_known_url_keys, write_skip_urls_file

    known = load_known_url_keys(extra_listing_paths=listing_paths)
    write_skip_urls_file(skip_urls_file, known)
    _discovery_skip_urls_cache["key"] = key
    print(f"discovery skip-urls: {len(known)} known key(s) -> {skip_urls_file}")


def save_discovery_settings(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON object")
    current = load_discovery_settings()
    if payload.get("clear_source_day_overrides"):
        source_days: dict[str, int] = {}
    elif payload.get("apply_default_days_to_all"):
        source_days = {}
    else:
        source_days = normalize_source_days_map(
            payload.get("source_days") if "source_days" in payload else None,
            current=current.get("source_days") or {},
        )
    if "builtin_days_since_updated" in payload:
        source_days["builtin"] = normalize_builtin_days_since_updated(
            payload.get("builtin_days_since_updated")
        )
    days = source_days.get(
        "builtin", current.get("builtin_days_since_updated", BUILTIN_DEFAULT_DAYS)
    )
    discover_us = _coerce_bool(
        payload.get("discover_us"), current["discover_us"]
    ) if "discover_us" in payload else current["discover_us"]
    discover_india = _coerce_bool(
        payload.get("discover_india"), current["discover_india"]
    ) if "discover_india" in payload else current["discover_india"]
    # Guard: never persist "no regions" — that would drop every listing.
    if not discover_us and not discover_india:
        discover_us = True
    last_ok = current.get("last_successful_discover_at")
    if "last_successful_discover_at" in payload:
        raw_ok = payload.get("last_successful_discover_at")
        last_ok = raw_ok.strip() if isinstance(raw_ok, str) and raw_ok.strip() else None
    last_success_jobs = current.get("last_successful_jobs_added")
    if "last_successful_jobs_added" in payload:
        raw_jobs = payload.get("last_successful_jobs_added")
        if raw_jobs is None:
            last_success_jobs = None
        else:
            try:
                last_success_jobs = max(0, int(raw_jobs))
            except (TypeError, ValueError):
                last_success_jobs = current.get("last_successful_jobs_added")
    discover_sources = current.get("discover_sources")
    if "discover_sources" in payload:
        raw_ds = payload.get("discover_sources")
        if isinstance(raw_ds, dict):
            merged = dict(discover_sources) if isinstance(discover_sources, dict) else _default_discover_sources_map(enabled=False)
            for sid in DISCOVERY_SOURCE_IDS:
                if sid in raw_ds:
                    merged[sid] = _coerce_bool(raw_ds[sid], False)
            discover_sources = _normalize_discover_sources_map(merged)
            if not any(discover_sources.values()):
                discover_sources["linkedin"] = True
    ats_fetch_mode = (
        _normalize_ats_fetch_mode(payload.get("ats_fetch_mode"))
        if "ats_fetch_mode" in payload
        else current.get("ats_fetch_mode", "hot")
    )
    default_days = current.get("default_days")
    if "default_days" in payload:
        try:
            default_days = normalize_default_days(payload.get("default_days"))
        except ValueError as e:
            raise ValueError(str(e)) from None
    settings = {
        "builtin_days_since_updated": days,
        "discover_us": discover_us,
        "discover_india": discover_india,
        "last_successful_discover_at": last_ok,
        "last_successful_jobs_added": last_success_jobs,
        "source_days": source_days,
        "discover_sources": discover_sources,
        "ats_fetch_mode": ats_fetch_mode,
        "default_days": default_days,
    }
    with _discovery_settings_lock:
        DISCOVERY_SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = DISCOVERY_SETTINGS_FILE.with_suffix(
            DISCOVERY_SETTINGS_FILE.suffix + ".tmp"
        )
        tmp.write_text(json.dumps(settings, indent=2) + "\n")
        tmp.replace(DISCOVERY_SETTINGS_FILE)
    os.environ["JOBHUNTER_ATS_FETCH_MODE"] = ats_fetch_mode
    _apply_discover_http_env()
    return settings


def _last_successful_discover_at() -> str | None:
    """ISO timestamp of the last fully successful Discover, if known."""
    stored = load_discovery_settings().get("last_successful_discover_at")
    if isinstance(stored, str) and stored.strip():
        return stored.strip()
    try:
        if DISCOVERY_LAST_RUN_FILE.exists():
            data = json.loads(DISCOVERY_LAST_RUN_FILE.read_text())
            if isinstance(data, dict):
                tagged = data.get("last_successful_discover_at")
                if isinstance(tagged, str) and tagged.strip():
                    return tagged.strip()
                if data.get("outcome") == "success" or data.get("ok") is True:
                    finished = data.get("finished_at") or data.get("last_finished_at")
                    if isinstance(finished, str) and finished.strip():
                        return finished.strip()
    except (OSError, json.JSONDecodeError, TypeError):
        pass
    with _discovery_lock:
        if _discovery_state.get("last_outcome") == "success":
            finished = (
                _discovery_state.get("last_finished_at")
                or _discovery_state.get("finished_at")
            )
            if isinstance(finished, str) and finished.strip():
                return finished.strip()
    return None


def resolve_discovery_recency(*, now: datetime | None = None) -> dict:
    """Adaptive lookback for this Discover pass (floor 7, cap 10, N+1).

    Catch-up override: when CONTINUOUS turns ON after an off-gap, lookback is
    exactly the off-duration in days (clamped to Discover's 7–10d band via
    ``_catchup_lookback_override_days``), not the adaptive floor-7 default.
    """
    settings = load_discovery_settings()
    last_s = _last_successful_discover_at()
    last_dt = parse_iso_datetime(last_s)
    jobs_gap = None
    if last_dt is None and JOBS_FILE.exists():
        jobs_gap = newest_job_age_days_from_file(JOBS_FILE, now=now)
    days = adaptive_recency_days(last_dt, now=now, jobs_gap_days=jobs_gap)
    days = max(SOURCE_DAYS_MIN, min(SOURCE_DAYS_MAX, int(days)))
    if _catchup_lookback_override_days is not None:
        days = max(
            SOURCE_DAYS_MIN,
            min(SOURCE_DAYS_MAX, int(_catchup_lookback_override_days)),
        )
    pinned = settings.get("source_days") or {}
    blanket = settings.get("default_days")
    # During catch-up, ignore pinned source_days so off-duration wins.
    if _catchup_lookback_override_days is not None:
        pinned = {}
        blanket = days
    source_days: dict[str, int] = {}
    source_hours: dict[str, int] = {}
    for sid in RECENCY_SOURCE_IDS:
        if sid in pinned:
            chosen = int(pinned[sid])
        elif blanket is not None:
            chosen = int(blanket)
        else:
            chosen = int(days)
        source_days[sid] = chosen
        source_hours[sid] = chosen * 24
    builtin = snap_builtin_days(source_days["builtin"])
    if blanket is not None and not pinned:
        hours_old = int(blanket) * 24
    else:
        hours_old = int(days) * 24
    return {
        "days": int(days),
        "default_days": blanket,
        "builtin_days": int(builtin),
        "hours_old": hours_old,
        "source_days": source_days,
        "source_hours": source_hours,
        "last_successful_discover_at": last_s,
        "jobs_gap_days": jobs_gap,
        "floor": ADAPTIVE_DAYS_FLOOR,
        "cap": ADAPTIVE_DAYS_CAP,
        "catchup_override": _catchup_lookback_override_days is not None,
    }


def _last_successful_jobs_added() -> int | None:
    """Jobs added on the last fully successful Discover, if known."""
    stored = load_discovery_settings().get("last_successful_jobs_added")
    if stored is not None:
        try:
            n = int(stored)
            if n >= 0:
                return n
        except (TypeError, ValueError):
            pass
    try:
        if DISCOVERY_LAST_RUN_FILE.exists():
            data = json.loads(DISCOVERY_LAST_RUN_FILE.read_text())
            if isinstance(data, dict):
                tagged = data.get("last_successful_jobs_added")
                if tagged is not None:
                    n = int(tagged)
                    if n >= 0:
                        return n
                if data.get("outcome") == "success" or data.get("ok") is True:
                    jobs = data.get("jobs_added")
                    if jobs is not None:
                        n = int(jobs)
                        if n >= 0:
                            return n
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        pass
    with _discovery_lock:
        if _discovery_state.get("last_outcome") == "success":
            raw = _discovery_state.get("last_jobs_added")
            if raw is not None:
                try:
                    n = int(raw)
                    if n >= 0:
                        return n
                except (TypeError, ValueError):
                    pass
    return None


def _record_successful_discover(
    finished_at: str, *, jobs_added: int | None = None,
) -> None:
    payload: dict = {"last_successful_discover_at": finished_at}
    if jobs_added is not None:
        payload["last_successful_jobs_added"] = int(jobs_added)
    try:
        save_discovery_settings(payload)
    except Exception as e:
        print(f"warn: persist last_successful_discover failed: {e}")


def enabled_discovery_regions() -> list[str]:
    """Ordered region ids from persisted settings (US first, then India)."""
    s = load_discovery_settings()
    regions = []
    if s.get("discover_us", True):
        regions.append("us")
    if s.get("discover_india", False):
        regions.append("india")
    return regions or ["us"]


def _discovery_status_in_memory() -> dict:
    _maybe_abort_hung_discovery()
    # Healed/cleared checkpoints must not keep an Incomplete click-Discover CTA.
    try:
        _reconcile_discovery_resume_against_checkpoint()
    except Exception as e:
        print(f"warn: reconcile discovery resume CTA failed: {e}")
    # Snapshot streaming counts *before* _discovery_lock — enqueue() holds pool._lock
    # and status must never wait on it while holding _discovery_lock (deadlock).
    stream_snap: dict | None = None
    pool = _discovery_streaming.get_active_pool()
    if pool is not None:
        try:
            stream_snap = pool.snapshot()
        except Exception:
            stream_snap = None
    with _discovery_lock:
        _enrich_discovery_progress_from_sources_unlocked()
        _enrich_discovery_progress_from_logs_unlocked()
        state = dict(_discovery_state)
        state["sources"] = [dict(s) for s in (_discovery_state.get("sources") or [])]
        prog = {
            **_discovery_progress_defaults(),
            **dict(_discovery_state.get("progress") or {}),
        }
        prog["by_reason"] = dict(prog.get("by_reason") or {})
        if stream_snap is not None:
            prog["pipeline_counts"] = stream_snap.get("pipeline_counts") or {}
            prog["recent_routes"] = stream_snap.get("recent_routes") or []
            prog["completion_pending"] = int(stream_snap.get("completion_pending") or 0)
            prog["completion_inflight"] = int(stream_snap.get("completion_inflight") or 0)
        state["progress"] = prog
        state["source_catalog"] = [
            {
                "id": sid,
                "label": label,
                "india_only": sid in INDIA_ONLY_SOURCE_IDS,
                "recency": sid in RECENCY_SOURCE_IDS,
            }
            for sid, label in DISCOVERY_SOURCE_DEFS
        ]
        state["india_only_sources"] = list(INDIA_ONLY_SOURCE_IDS)
        enabled = _discovery_state.get("enabled_sources")
        state["enabled_sources"] = list(enabled) if isinstance(enabled, list) else list(DISCOVERY_SOURCE_IDS)
        # Always surface a stable last-run field for the Discover button.
        if not state.get("last_finished_at") and state.get("finished_at"):
            state["last_finished_at"] = state["finished_at"]
        effective_started = _discovery_effective_started_at(state=state)
        if effective_started:
            state["started_at"] = effective_started
        state["resume_available"] = bool(state.get("resume_available"))
        state["resumed"] = bool(state.get("resumed"))
        # Checkpoint completion map (merge/dedup_jobs/backfill_jd/resolve/tag/prune).
        state["completion"] = dict(_checkpoint_completion())
        return state


def discovery_status() -> dict:
    state = _discovery_status_in_memory()
    settings = load_discovery_settings()
    state.update(settings)
    discover_sources = settings.get("discover_sources")
    state["discover_sources_set"] = isinstance(discover_sources, dict)
    state["ats_hot_mode"] = (settings.get("ats_fetch_mode") or "hot") == "hot"
    last_ok = _last_successful_discover_at()
    state["last_successful_discover_at"] = last_ok
    last_success_jobs = _last_successful_jobs_added()
    if last_success_jobs is not None:
        state["last_successful_jobs_added"] = last_success_jobs
    state["adaptive_recency_days"] = adaptive_recency_days(
        parse_iso_datetime(last_ok)
    )
    # Loud source health (boolean / static reasons only — never leak secrets).
    state["source_health"] = discovery_source_health()
    if not adzuna_api_keys_present():
        state["adzuna_keys_configured"] = False
        state["adzuna_keys_detail"] = ADZUNA_MISSING_KEYS_DETAIL
    else:
        state["adzuna_keys_configured"] = True
        state["adzuna_keys_detail"] = None
    state["maintenance_last_run"] = _discovery_maintenance_last_run
    state["maintenance_interval_s"] = _discovery_maintenance_interval_s()
    state["auto_maintenance_enabled"] = _discovery_auto_maintenance_enabled()
    # Prefer in-memory checkpoint completion; fall back if lock path omitted it.
    if not isinstance(state.get("completion"), dict):
        state["completion"] = dict(_checkpoint_completion())
    return state


def _force_finish_stuck_discovery_abort(*, detail: str | None = None) -> None:
    """Clear a stuck abort (in-process hang mid-prune/write) so Discover can run again."""
    msg = detail or "Aborted by user (forced — stuck abort)"
    print(f"discovery: {msg}")
    try:
        _kill_all_discovery_procs()
    except Exception as e:
        print(f"warn: kill discovery procs during force-finish: {e}")
    try:
        _mark_incomplete_sources_stopped()
    except Exception as e:
        print(f"warn: mark sources stopped during force-finish: {e}")
    try:
        _flush_discovery_checkpoint("incomplete")
    except Exception as e:
        print(f"warn: flush checkpoint during force-finish: {e}")
    _finish_discovery(False, msg)


def _discovery_abort_elapsed_s() -> float | None:
    """Seconds since phase_entered_at while aborting; None if not measurable."""
    with _discovery_lock:
        if not _discovery_state.get("running"):
            return None
        if not (
            _discovery_state.get("abort_requested")
            or _discovery_state.get("phase") == "aborting"
        ):
            return None
        entered = _discovery_state.get("phase_entered_at")
    if not entered:
        return None
    entered_dt = parse_iso_datetime(str(entered))
    if not entered_dt:
        return None
    return (datetime.now(timezone.utc) - entered_dt).total_seconds()


def _maybe_abort_hung_discovery() -> None:
    """Abort hung phases; force-finish when Abort itself is stuck too long."""
    with _discovery_lock:
        if not _discovery_state.get("running"):
            return
        phase = _discovery_state.get("phase")
        entered = _discovery_state.get("phase_entered_at")
        aborting = bool(_discovery_state.get("abort_requested")) or phase == "aborting"
    if not entered:
        return
    entered_dt = parse_iso_datetime(str(entered))
    if not entered_dt:
        return
    elapsed = (datetime.now(timezone.utc) - entered_dt).total_seconds()
    if aborting:
        if elapsed < DISCOVERY_STUCK_ABORT_S:
            return
        print(
            f"discovery: abort stuck for {elapsed:.0f}s "
            f"(>{DISCOVERY_STUCK_ABORT_S}s) — force-finishing"
        )
        _force_finish_stuck_discovery_abort()
        return
    if not phase or phase is None:
        return
    if elapsed < DISCOVERY_HUNG_PHASE_S:
        return
    print(
        f"discovery: hung in phase {phase} for {elapsed:.0f}s "
        f"(>{DISCOVERY_HUNG_PHASE_S}s) — requesting abort"
    )
    request_discovery_abort()


def _kill_process_tree(proc: subprocess.Popen | None, *, wait_s: float = 8.0) -> None:
    """SIGTERM (then SIGKILL) a tracked child — prefer its process group.

    Discovery/fill/agent children are started with start_new_session=True so
    killpg only hits that tree (Chrome-for-Testing, JobSpy, etc.), never the
    user's unrelated browser.

    Prefer a longer SIGTERM wait so Chrome-for-Testing can exit cleanly;
    SIGKILL of CfT triggers macOS "quit unexpectedly".
    """
    if proc is None or proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.terminate()
        except Exception:
            pass
    try:
        proc.wait(timeout=max(1.0, float(wait_s)))
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except Exception:
            pass
    try:
        proc.wait(timeout=3)
    except Exception:
        pass


# Back-compat alias used by discovery abort paths.
_kill_discovery_process_tree = _kill_process_tree


def _pid_is_alive(pid: int) -> bool:
    """True if *pid* is a live (non-zombie) process.

    ``os.kill(pid, 0)`` succeeds for zombies; treat ``Z`` state as dead so
    supervised stop/status (continuous poll, etc.) clear after SIGTERM/KILL
    when the parent has not reaped yet.
    """
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError, OSError):
        return False
    try:
        state = subprocess.check_output(
            ["ps", "-p", str(pid), "-o", "state="],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if state.upper().startswith("Z"):
            return False
    except (OSError, subprocess.SubprocessError):
        pass
    return True


def _fill_chrome_pids_for_job(job_id: str | None) -> list[int]:
    """Fill-profile Chrome PIDs for *job_id* (never UI / PartyRock / LinkedIn)."""
    if not job_id:
        return _chrome_for_testing_main_pids()
    try:
        sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))
        from browser_launch import FILL_PROFILES_ROOT, _sanitize_profile_token

        bit = _sanitize_profile_token(job_id)
        marker = f"--user-data-dir={FILL_PROFILES_ROOT}/{bit}_"
        return _pgrep_f_pids(marker)
    except Exception:
        return _chrome_for_testing_main_pids()


def _graceful_stop_fill_session(
    session_key: str | None,
    *,
    job_id: str | None = None,
) -> None:
    """Stop fill/agent without macOS Chrome-for-Testing crash dialogs.

    Order matters: SIGTERM fill Chrome (job-scoped when possible) *before*
    hard-killing the Playwright/python process group. Killing the parent first
    breaks ``--remote-debugging-pipe`` and CfT aborts → ReportCrash dialog.
    """
    proc: subprocess.Popen | None = None
    if session_key:
        with _running_procs_lock:
            proc = _running_procs.get(session_key)

    # Phase 1 — soft-stop fill Chrome first (avoids broken-pipe abort).
    cft_pids: list[int] = []
    try:
        cft_pids = _fill_chrome_pids_for_job(job_id)
        _signal_pids(cft_pids, signal.SIGTERM)
    except Exception as e:
        print(f"warn: fill Chrome SIGTERM on session stop: {e}")

    # Phase 2 — soft-stop process group (Playwright + same-pg children).
    if proc is not None and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.terminate()
            except Exception:
                pass

    deadline = time.time() + 6.0
    while time.time() < deadline:
        proc_alive = proc is not None and proc.poll() is None
        cft_alive = [p for p in cft_pids if _pid_is_alive(p)]
        if not proc_alive and not cft_alive:
            break
        time.sleep(0.15)

    # Phase 3 — hard kill leftovers (last resort; quiet-quit flags mitigate dialog).
    if proc is not None and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except Exception:
                pass
        try:
            proc.wait(timeout=3)
        except Exception:
            pass

    leftover = [p for p in cft_pids if _pid_is_alive(p)]
    try:
        leftover = sorted({*leftover, *_fill_chrome_pids_for_job(job_id)})
        leftover = [p for p in leftover if _pid_is_alive(p)]
    except Exception:
        pass
    if leftover:
        _signal_pids(leftover, signal.SIGKILL)


def _kill_all_discovery_procs() -> None:
    """Kill every registered discovery subprocess process group."""
    with _discovery_lock:
        procs = list(_discovery_procs_by_key.values())
    for proc in procs:
        _kill_process_tree(proc)


def _kill_all_tracked_child_procs(*, preserve_fill_procs: bool = False) -> None:
    """Kill fill/agent/discovery children registered on this server.

    Only process groups we started (start_new_session=True) — never the user's
    unrelated Chrome profile. Gap: browsers/agents not registered in
    `_running_procs` / `_discovery_current_procs` are not killed — see
    `_kill_jh_associated_browsers` for orphaned Chrome-for-Testing / PartyRock.

    CHR3-002: when *preserve_fill_procs* (Refresh + CAPTCHA/Ready hold), leave
    fill/agent process groups alive so stdin wait / hold continues; still abort
    discovery scrapes. Entries are detached from this server (dict cleared).
    """
    if preserve_fill_procs:
        with _running_procs_lock:
            _running_procs.clear()
        _kill_all_discovery_procs()
        return
    # _running_procs is mutated from several threads; snapshot under its own
    # lock, then clear, then kill outside the lock.
    with _running_procs_lock:
        procs = [p for p in list(_running_procs.values()) if p is not None]
        _running_procs.clear()
    for proc in procs:
        _kill_process_tree(proc)
    _kill_all_discovery_procs()


def _pgrep_f_pids(pattern: str) -> list[int]:
    """PIDs matching a command-line pattern (adapter; no raw pgrep here)."""
    from jobhunter.platform.process import pids_matching

    return pids_matching(pattern)


def _signal_pids(pids: list[int], sig: int) -> list[int]:
    """Send *sig* to each pid; return those we signaled without ProcessLookupError."""
    signaled: list[int] = []
    for pid in pids:
        try:
            os.kill(pid, sig)
            signaled.append(pid)
        except (ProcessLookupError, PermissionError, OSError):
            continue
    return signaled


def _kill_pids_term_then_kill(pids: list[int], *, wait_s: float = 5.0) -> list[int]:
    """SIGTERM then SIGKILL lingering PIDs. Returns PIDs we attempted to kill."""
    uniq = sorted({int(p) for p in pids if p})
    if not uniq:
        return []
    _signal_pids(uniq, signal.SIGTERM)
    deadline = time.time() + wait_s
    alive = list(uniq)
    while alive and time.time() < deadline:
        still: list[int] = []
        for pid in alive:
            try:
                os.kill(pid, 0)
                still.append(pid)
            except (ProcessLookupError, PermissionError, OSError):
                continue
        alive = still
        if alive:
            time.sleep(0.15)
    if alive:
        _signal_pids(alive, signal.SIGKILL)
    return uniq


def _fill_cft_exclude_markers() -> tuple[str, ...]:
    """Argv markers for CfT mains that are NOT Playwright form-fill (CHR3-003).

    Dashboard UI and PartyRock share Chromium binaries; counting/killing them
    as fill Chrome orphans login tabs or false-caps. LinkedIn resolve profile
    is also excluded (dedicated login; not fill).
    """
    try:
        from linkedin_resolve_profile import linkedin_resolve_profile_dir

        li_profile = str(linkedin_resolve_profile_dir())
    except Exception:
        li_profile = str(ROOT / "linkedin_resolve_profile")
    markers = [
        f"--user-data-dir={DASHBOARD_UI_PROFILE}",
        "--app=http://127.0.0.1:8787",
        f"--user-data-dir={OPENCLAW_BROWSER_USER_DATA}",
        f"--remote-debugging-port={OPENCLAW_BROWSER_CDP_PORT}",
        "openclaw/user-data",
        "ChromePartyRock",
        "JobHunter\\ChromePartyRock",
        "JobHunter/ChromePartyRock",
        f"--user-data-dir={li_profile}",
        "linkedin_resolve_profile",
        "--remote-debugging-port=18801",
    ]
    try:
        markers.extend(PARTYROCK_EXCLUDE_MARKERS)
    except NameError:
        pass
    seen: set[str] = set()
    out: list[str] = []
    for m in markers:
        if m and m not in seen:
            seen.add(m)
            out.append(m)
    return tuple(out)


def _chrome_for_testing_main_pids() -> list[int]:
    """Main Google Chrome for Testing processes (Playwright / fast_fill headed).

    Excludes the dashboard UI window (``dashboard_ui_profile`` / ``--app=:8787``)
    and OpenClaw PartyRock CDP (``~/.openclaw/browser/openclaw/user-data`` /
    ``:18800``). UI teardown is ``launch_dashboard.sh``; PartyRock stop is
    ``_stop_openclaw_managed_browser`` only.
    """
    exclude = _fill_cft_exclude_markers()
    from jobhunter.platform.process import cmdlines_matching

    pids: list[int] = []
    for pid, line in cmdlines_matching("Google Chrome for Testing"):
        if "Helper" in line or "crashpad" in line:
            continue
        if "MacOS/Google Chrome for Testing" not in line and not re.search(
            r"/chrome(?:\s|$)", line
        ):
            continue
        if any(marker in line for marker in exclude):
            continue
        pids.append(int(pid))
    return pids


def _kill_chrome_for_testing() -> list[int]:
    """Tear down Playwright Chrome-for-Testing (form-fill), never daily Chrome."""
    return _kill_pids_term_then_kill(_chrome_for_testing_main_pids())


def _pids_for_user_data_dir(user_data_dir: Path | str) -> list[int]:
    """Chrome processes whose argv includes ``--user-data-dir=<path>``."""
    path = str(user_data_dir)
    return _pgrep_f_pids(f"--user-data-dir={path}")


def _kill_chrome_user_data_dir(user_data_dir: Path | str) -> list[int]:
    return _kill_pids_term_then_kill(_pids_for_user_data_dir(user_data_dir))


_openclaw_browser_start_lock = threading.Lock()


def _ensure_openclaw_managed_browser(*, required: bool = False) -> dict:
    """Start OpenClaw PartyRock CDP only when tailor needs it (CHR2-001).

    Forces Chrome for Testing / Chromium — never daily Google Chrome.app —
    via ``scripts/chrome_for_testing.py`` (pins ``browser.executablePath``
    and falls back to a direct CfT launch on the OpenClaw user-data dir).

    Dashboard launch / refresh / idle must not start PartyRock CDP.

    Serialized so the Start-path pre-warm and the tailor thread never race
    two concurrent starts.

    *required* (PR2-002): raise ``RuntimeError`` on failure instead of warn-only
    (tailor path). Prewarm / best-effort callers keep ``required=False``.
    """
    with _openclaw_browser_start_lock:
        try:
            # OpenClaw-free: launch Chrome-for-Testing directly on the same
            # persistent user-data dir + CDP :18800 (login/cookies persist as
            # before). No `openclaw browser start` call.
            result = ensure_partyrock_browser_direct()
            if not result.get("ok"):
                msg = (
                    "PartyRock Chrome-for-Testing CDP start failed: "
                    f"{result.get('error') or result}"
                )
                if required:
                    raise RuntimeError(msg)
                print(f"warn: {msg}")
            if result.get("ok"):
                # Cold start restores leftover PartyRock tabs; an already-running
                # CfT also accumulates idle app tabs from failed closes / prior
                # runs. Sweep on every tailor-path ensure (not cold-start only).
                # Live concurrent tailors are protected via in_use + live pid.
                try:
                    swept = close_idle_partyrock_tabs(resumes_dir=RESUMES_DIR)
                    if swept.get("closed"):
                        print(
                            "PartyRock cleanup closed "
                            f"{len(swept['closed'])} idle tab(s)"
                        )
                except Exception as e:
                    print(f"warn: PartyRock idle-tab cleanup failed: {e}")
            return result if isinstance(result, dict) else {"ok": bool(result)}
        except (FileNotFoundError, OSError, RuntimeError) as e:
            if required:
                raise
            print(f"warn: PartyRock browser start failed: {e}")
            return {"ok": False, "error": str(e)[:300]}


def _fill_hold_browser_active() -> bool:
    """True when a headed fill/CAPTCHA/Ready hold should protect CfT (CHR2-002/003).

    Signals: fresh captcha wait marker (TTL — CHR2-005), live fast_fill /
    run_fill_visible / hybrid_fill / real_job_test, or any Playwright fill
    Chrome-for-Testing main (excludes dashboard UI + OpenClaw PartyRock —
    CHR3-004). PartyRock-alone is never a fill hold.

    Verdict is memoized process-wide for a few seconds: jobs_list.py calls
    this before its cache-hit check, and each uncached call forks up to five
    pgrep subprocesses, so bursts of callers must not fork repeatedly.
    """
    global _fill_hold_memo_verdict, _fill_hold_memo_at
    now = time.monotonic()
    if _fill_hold_memo_at is not None and (now - _fill_hold_memo_at) < _FILL_HOLD_MEMO_S:
        return _fill_hold_memo_verdict
    verdict = _fill_hold_browser_active_uncached()
    _fill_hold_memo_verdict = verdict
    _fill_hold_memo_at = now
    return verdict


_FILL_HOLD_MEMO_S = 3.0
_fill_hold_memo_verdict = False
_fill_hold_memo_at: float | None = None


def _fill_hold_browser_active_uncached() -> bool:
    try:
        from captcha_pause import captcha_waiting_marker_active

        if captcha_waiting_marker_active():
            return True
    except Exception:
        # Fallbacks if captcha_pause import fails mid-shutdown.
        for marker in (
            ROOT / "skyvern_runtime" / "real_job_results" / ".captcha_waiting.json",
            ROOT / "logs" / ".captcha_waiting.json",
        ):
            try:
                if marker.is_file():
                    return True
            except OSError:
                pass
    from jobhunter.platform.process import pids_matching

    for pattern in (
        "fast_fill.py",
        "run_fill_visible.sh",
        "hybrid_fill.py",
        "real_job_test.py",
    ):
        if pids_matching(pattern):
            return True
    # Fill CfT only — PartyRock OpenClaw alone must not look like a fill hold.
    return bool(_chrome_for_testing_main_pids())


def _stop_openclaw_managed_browser() -> dict:
    """Stop the PartyRock tailor CDP Chrome (port 18800).

    OpenClaw-free: there is no ``openclaw browser stop`` anymore — we launched
    Chrome-for-Testing directly, so we tear it down directly too, by killing
    only processes that carry the persistent user-data-dir or
    ``--remote-debugging-port=18800`` (never the user's daily Chrome).
    """
    result: dict = {"cli_stop": False, "killed": []}
    # Match identifiable argv for the PartyRock CfT main(s) only.
    patterns = [
        f"--user-data-dir={OPENCLAW_BROWSER_USER_DATA}",
        f"--remote-debugging-port={OPENCLAW_BROWSER_CDP_PORT}",
    ]
    leftover: list[int] = []
    for pat in patterns:
        leftover.extend(_pgrep_f_pids(pat))
    # Drop helpers — killing the main Chrome is enough; helpers die with it.
    # Still include all matched PIDs: Helpers share the same user-data-dir argv
    # and can linger in Dock if the main exits oddly; SIGTERM on helpers is safe.
    killed = _kill_pids_term_then_kill(leftover)
    result["killed"] = killed
    return result


def _kill_jh_associated_browsers(
    *,
    stop_openclaw_browser: bool = True,
    preserve_fill_cft: bool = False,
) -> dict:
    """Kill JH form-fill + PartyRock browsers only (never daily Chrome).

    Identifiers:
      - Chrome-for-Testing binary (Playwright fast_fill / hybrid leftovers),
        unless *preserve_fill_cft* (CHR2-003: Refresh while CAPTCHA/Ready hold)
      - Legacy ``partyrock_chrome_profile/`` leftovers (manual window retired;
        PartyRock now uses OpenClaw CfT profile)
      - OpenClaw managed browser (``~/.openclaw/browser/openclaw/user-data``,
        CDP :18800) when *stop_openclaw_browser* is True

    Dashboard ``dashboard_ui_profile`` is left to ``launch_dashboard.sh``
    so Refresh can keep the UI window.
    """
    summary: dict = {
        "chrome_for_testing": [],
        "partyrock_chrome_profile": [],
        "openclaw_browser": None,
        "fill_cft_preserved": False,
    }
    if preserve_fill_cft:
        summary["fill_cft_preserved"] = True
        summary["chrome_for_testing"] = []
    else:
        try:
            summary["chrome_for_testing"] = _kill_chrome_for_testing()
        except Exception as e:
            print(f"warn: chrome-for-testing cleanup: {e}")
    try:
        summary["partyrock_chrome_profile"] = _kill_chrome_user_data_dir(
            PARTYROCK_CHROME_PROFILE
        )
    except Exception as e:
        print(f"warn: partyrock chrome profile cleanup: {e}")
    if stop_openclaw_browser:
        try:
            summary["openclaw_browser"] = _stop_openclaw_managed_browser()
        except Exception as e:
            print(f"warn: openclaw browser cleanup: {e}")
            summary["openclaw_browser"] = {"error": str(e)[:200]}
    return summary


def _launcher_is_alive() -> bool:
    """True if launch_dashboard.sh recorded a live PID (waiting on this server).

    Prefers ``logs/dashboard_launcher.lockdir/pid`` (single-instance lock), then
    falls back to ``logs/dashboard_launcher.pid``. Avoids spawning a second
    ``--restart`` copy that would race the primary and kill dashboard Chrome.
    """
    candidates = [
        ROOT / "logs" / "dashboard_launcher.lockdir" / "pid",
        LAUNCHER_PID_PATH,
    ]
    for path in candidates:
        try:
            raw = path.read_text().strip()
            if not raw:
                continue
            pid = int(raw)
            os.kill(pid, 0)
            return True
        except (OSError, ValueError):
            continue
    return False


def _write_restart_flag() -> None:
    RESTART_FLAG_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESTART_FLAG_PATH.write_text(f"{time.time()}\n", encoding="utf-8")


def _spawn_relaunch_fallback() -> None:
    """When no launcher is waiting, spawn launch_dashboard.sh --restart."""
    if not LAUNCH_DASHBOARD_SH.is_file():
        print(f"warn: missing launcher script: {LAUNCH_DASHBOARD_SH}")
        return
    log_path = ROOT / "logs" / "dashboard_launcher.out"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_f = None
    try:
        log_f = open(log_path, "a", encoding="utf-8")
        subprocess.Popen(
            ["/bin/bash", str(LAUNCH_DASHBOARD_SH), "--restart"],
            cwd=str(ROOT),
            stdout=log_f,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=os.environ.copy(),
        )
        print("spawned launch_dashboard.sh --restart (no live launcher)")
    except Exception as e:
        print(f"warn: could not spawn relaunch: {e}")
    finally:
        if log_f is not None:
            log_f.close()


def ui_lifecycle_enabled() -> bool:
    raw = (os.environ.get("JOB_HUNTER_UI_LIFECYCLE") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _prune_stale_ui_clients(now: float | None = None) -> None:
    """Drop clients that have not heartbeated within UI_HEARTBEAT_TIMEOUT_S.

    Caller must hold _ui_lock.
    """
    now = time.time() if now is None else now
    cutoff = now - UI_HEARTBEAT_TIMEOUT_S
    stale = [cid for cid, last in _ui_clients.items() if last < cutoff]
    for cid in stale:
        _ui_clients.pop(cid, None)


def ui_lifecycle_status() -> dict:
    with _ui_lock:
        _prune_stale_ui_clients()
        return {
            "enabled": ui_lifecycle_enabled(),
            "armed": _ui_lifecycle_armed,
            "client_count": len(_ui_clients),
            "heartbeat_timeout_s": UI_HEARTBEAT_TIMEOUT_S,
            "shutdown_requested": _shutdown_requested,
            "shutdown_reason": _shutdown_reason or None,
        }


def record_ui_heartbeat(client_id: str) -> tuple[dict, int]:
    """Register/refresh a dashboard tab. Arms UI-tied lifecycle on first pulse."""
    global _ui_lifecycle_armed
    cid = (client_id or "").strip()
    if not cid:
        return {"ok": False, "error": "client_id required"}, 400
    if not ui_lifecycle_enabled():
        return {
            "ok": True,
            "armed": False,
            "client_count": 0,
            "enabled": False,
            "heartbeat_timeout_s": UI_HEARTBEAT_TIMEOUT_S,
        }, 200
    with _ui_lock:
        _ui_clients[cid] = time.time()
        _ui_lifecycle_armed = True
        _prune_stale_ui_clients()
        count = len(_ui_clients)
        armed = _ui_lifecycle_armed
    return {
        "ok": True,
        "armed": armed,
        "client_count": count,
        "enabled": True,
        "heartbeat_timeout_s": UI_HEARTBEAT_TIMEOUT_S,
    }, 200


def request_ui_shutdown(client_id: str | None = None, *, force: bool = False) -> tuple[dict, int]:
    """Fast-path quit from sendBeacon / explicit shutdown.

    Removes this client (if given). Shuts down only when no live clients remain
    (or force=True). Other open tabs keep the stack alive.
    """
    if not ui_lifecycle_enabled():
        return {"ok": True, "shutdown": False, "enabled": False, "reason": "lifecycle disabled"}, 200
    cid = (client_id or "").strip()
    with _ui_lock:
        if cid:
            _ui_clients.pop(cid, None)
        _prune_stale_ui_clients()
        remaining = len(_ui_clients)
        armed = _ui_lifecycle_armed
    if force or (armed and remaining == 0):
        shutdown_dashboard_stack(
            "ui shutdown" if not force else "forced shutdown",
            client_id=cid or None,
        )
        return {
            "ok": True,
            "shutdown": True,
            "client_count": 0,
            "reason": _shutdown_reason,
        }, 200
    return {
        "ok": True,
        "shutdown": False,
        "client_count": remaining,
        "reason": "other clients still heartbeating",
    }, 200


def shutdown_dashboard_stack(reason: str, client_id: str | None = None) -> bool:
    """Abort discovery, kill tracked children + JH browsers, stop HTTP, exit.

    Idempotent. Returns True if this call initiated shutdown.

    Always tears down form-fill Chrome-for-Testing and legacy
    ``partyrock_chrome_profile`` on quit. On Refresh (``ui restart``): keeps
    OpenClaw PartyRock CDP (never counted as fill CfT — CHR3-003), and also
    preserves fill CfT + fill/agent procs when a CAPTCHA / Ready hold is live
    (CHR2-003 / CHR3-001 / CHR3-002). Dashboard UI Chrome is closed by
    ``launch_dashboard.sh``, not here.
    """
    global _shutdown_requested, _shutdown_reason, _preserve_fill_cft_on_exit
    with _shutdown_lock:
        if _shutdown_requested:
            return False
        _shutdown_requested = True
        _shutdown_reason = reason
    print(f"dashboard shutdown: {reason}" + (f" (client={client_id})" if client_id else ""))
    try:
        if _discovery_state.get("running"):
            request_discovery_abort()
            # Flush before process exit — discovery thread may not finish.
            _persist_discovery_interrupted_on_exit(reason)
    except Exception as e:
        print(f"warn: discovery abort on shutdown: {e}")
    # Orphaned Playwright windows left after process-group kill.
    is_restart = "restart" in (reason or "").lower() or _restart_requested
    preserve_fill = False
    if is_restart:
        try:
            preserve_fill = _fill_hold_browser_active()
        except Exception as e:
            print(f"warn: fill-hold probe on restart: {e}")
            preserve_fill = True  # fail closed — keep review window
    _preserve_fill_cft_on_exit = bool(preserve_fill)
    try:
        # CHR3-002: do not SIGTERM fill/agent while CAPTCHA/Ready hold is live.
        _kill_all_tracked_child_procs(preserve_fill_procs=preserve_fill)
    except Exception as e:
        print(f"warn: child cleanup on shutdown: {e}")
    try:
        browser_summary = _kill_jh_associated_browsers(
            stop_openclaw_browser=not is_restart,
            preserve_fill_cft=preserve_fill,
        )
        print(f"dashboard browser cleanup: {browser_summary}")
    except Exception as e:
        print(f"warn: JH browser cleanup on shutdown: {e}")

    def _stop_http() -> None:
        srv = _http_server
        if srv is not None:
            try:
                srv.shutdown()
            except Exception as e:
                print(f"warn: HTTP shutdown: {e}")

    threading.Thread(target=_stop_http, daemon=True, name="dashboard-http-shutdown").start()
    return True


def request_ui_restart(client_id: str | None = None) -> tuple[dict, int]:
    """Refresh path: same child cleanup as shutdown, then relaunch the server.

    Writes `logs/dashboard_restart.flag` so `launch_dashboard.sh` respawns the
    server after exit *without* opening a new Chrome window (UI reloads in
    place). If no launcher is waiting, spawns `launch_dashboard.sh --restart`
    as a fallback. Forces cleanup even when other tabs are open.

    Deferred while discovery is running — aborting mid-scrape is worse than
    waiting for the current pass to finish.
    """
    global _restart_requested
    cid = (client_id or "").strip() or None
    if _discovery_state.get("running"):
        return {
            "ok": False,
            "restart": False,
            "shutdown": False,
            "deferred": True,
            "error": "discovery is running — refresh deferred until discovery finishes",
            "discovery": discovery_status(),
        }, 409
    _restart_requested = True
    try:
        _write_restart_flag()
    except OSError as e:
        return {"ok": False, "error": f"could not write restart flag: {e}"}, 500
    with _ui_lock:
        _ui_clients.clear()
    launcher_alive = _launcher_is_alive()
    if not launcher_alive:
        try:
            _spawn_relaunch_fallback()
        except Exception as e:
            print(f"warn: relaunch fallback failed: {e}")
    shutdown_dashboard_stack("ui restart", client_id=cid)
    return {
        "ok": True,
        "restart": True,
        "shutdown": True,
        "launcher_will_respawn": launcher_alive,
        "reason": _shutdown_reason or "ui restart",
    }, 200


def _ui_watchdog_loop() -> None:
    """Prune stale UI heartbeats; do not auto-quit on idle.

    Heartbeats still track connected clients for multi-tab shutdown
    (last explicit Quit / pagehide / Cmd+Q). Stalled pulses alone must not
    call shutdown_dashboard_stack — laptop sleep / background tabs used to
    kill the stack after UI_HEARTBEAT_TIMEOUT_S.
    """
    while True:
        time.sleep(2)
        if _shutdown_requested or not ui_lifecycle_enabled():
            return
        with _ui_lock:
            if not _ui_lifecycle_armed:
                continue
            _prune_stale_ui_clients()


def check_ui_heartbeat_timeout_for_tests(now: float | None = None) -> bool:
    """Test helper: prune stale clients. Idle never starts shutdown (returns False)."""
    if not ui_lifecycle_enabled():
        return False
    with _ui_lock:
        if not _ui_lifecycle_armed:
            return False
        _prune_stale_ui_clients(now)
    return False


def request_discovery_abort(
    source_id: str | None = None, *, force: bool = False,
) -> tuple[dict, int]:
    """Abort discovery: all sources, or a single catalog source_id.

    Global abort (source_id None / \"all\"): flag the runner, kill all active
    scrape trees unless mid-write. Per-source: kill only that source's
    process group and mark it stopped; other scrapes continue (no global
    abort_requested / discovery stays running).

    force=True (or a second Abort after DISCOVERY_STUCK_ABORT_S): clear running
    flags immediately when cooperative abort is stuck (e.g. mid-prune).
    """
    sid = (str(source_id).strip() if source_id is not None else "") or None
    if sid and sid.lower() == "all":
        sid = None

    if sid:
        if sid not in DISCOVERY_SOURCE_IDS:
            return {"error": f"unknown source_id: {sid}", "discovery": discovery_status()}, 400
        with _discovery_lock:
            if not _discovery_state.get("running"):
                return {"error": "discovery is not running", "discovery": discovery_status()}, 409
            _discovery_source_aborts.add(sid)
        _kill_discovery_proc_by_key(_discovery_source_track_key(sid))
        _update_discovery_sources(
            (sid,), status="stopped", detail="Stopped",
            only_if_status=("pending", "collecting"),
        )
        _flush_discovery_checkpoint("running")
        return {"ok": True, "aborting": False, "source_id": sid, "discovery": discovery_status()}, 200

    with _discovery_lock:
        if not _discovery_state.get("running"):
            running = False
            already = False
            protect = False
        elif _discovery_state.get("abort_requested"):
            running = True
            already = True
            protect = False
        else:
            running = True
            already = False
            _discovery_state["abort_requested"] = True
            _discovery_state["can_abort"] = False
            _discovery_state["phase"] = "aborting"
            _discovery_state["phase_label"] = DISCOVERY_PHASE_LABELS["aborting"]
            _discovery_state["phase_entered_at"] = now_iso()
            protect = _discovery_protect_proc
    if not running:
        return {"error": "discovery is not running", "discovery": discovery_status()}, 409
    if already:
        elapsed = _discovery_abort_elapsed_s()
        stuck = force or (
            elapsed is not None and elapsed >= DISCOVERY_STUCK_ABORT_S
        )
        if stuck:
            _force_finish_stuck_discovery_abort(
                detail=(
                    "Aborted by user (forced)"
                    if force
                    else "Aborted by user (forced — stuck abort)"
                ),
            )
            return {
                "ok": True,
                "aborting": False,
                "forced": True,
                "discovery": discovery_status(),
            }, 200
        return {"ok": True, "aborting": True, "discovery": discovery_status()}, 200
    if not protect:
        _kill_all_discovery_procs()
    _flush_discovery_checkpoint("incomplete")
    return {"ok": True, "aborting": True, "discovery": discovery_status()}, 200


def _parse_discovery_log_line(line: str, mode: str | None) -> None:
    """Update live per-source counts from scout/ats/builtin stdout lines."""
    skip = _ADZUNA_SKIP_KEYS_RE.search(line or "")
    if skip:
        label = skip.group(1).lower()
        sid = US_FEED_LOG_LABEL_TO_ID.get(label, label.replace("-", "_"))
        if sid in ("adzuna", "adzuna_us"):
            _set_source_fields(
                sid,
                status="failed",
                count=0,
                detail=ADZUNA_MISSING_KEYS_DETAIL,
            )
        return
    if not mode:
        return
    if mode == "scout":
        m = _SCOUT_GOT_RE.search(line)
        if m:
            n, site = int(m.group(1)), m.group(2)
            with _discovery_lock:
                for src in _discovery_state.get("sources") or []:
                    if src.get("id") == site:
                        src["status"] = "collecting"
                        src["count"] = int(src.get("count") or 0) + n
                        src["detail"] = f"{src['count']} listings"
                        break
            _enrich_discovery_progress_from_sources()
        return
    if mode == "ats":
        m = _ATS_GOT_RE.search(line)
        if m:
            n, ats = int(m.group(1)), m.group(2)
            prog = _ATS_PROGRESS_RE.search(line)
            detail = f"{prog.group(1)}/{prog.group(2)} boards" if prog else ""
            with _discovery_lock:
                for src in _discovery_state.get("sources") or []:
                    if src.get("id") == ats:
                        src["status"] = "collecting"
                        src["count"] = int(src.get("count") or 0) + n
                        if detail:
                            src["detail"] = f"{src['count']} · {detail}"
                        else:
                            src["detail"] = f"{src['count']} listings"
                        break
            _enrich_discovery_progress_from_sources_unlocked()
        return
    if mode == "india":
        m = _INDIA_GOT_RE.search(line)
        if m:
            n, sid = int(m.group(1)), m.group(2)
            with _discovery_lock:
                for src in _discovery_state.get("sources") or []:
                    if src.get("id") == sid:
                        src["status"] = "collecting"
                        src["count"] = int(src.get("count") or 0) + n
                        src["detail"] = f"{src['count']} listings"
                        break
        return
    if mode == "us_feed":
        m = _US_FEED_GOT_RE.search(line)
        if m:
            n, label = int(m.group(1)), m.group(2)
            sid = US_FEED_LOG_LABEL_TO_ID.get(label, label)
            with _discovery_lock:
                for src in _discovery_state.get("sources") or []:
                    if src.get("id") == sid:
                        src["status"] = "collecting"
                        src["count"] = int(src.get("count") or 0) + n
                        src["detail"] = f"{src['count']} listings"
                        break
        return
    if mode == "builtin":
        m = _BUILTIN_PROC_RE.search(line)
        if m:
            done, total, usable = int(m.group(1)), int(m.group(2)), int(m.group(3))
            _set_source_fields(
                "builtin",
                status="collecting",
                count=usable,
                detail=f"{done}/{total} pages · {usable} listings",
            )
            return
        m2 = _WROTE_LISTINGS_RE.search(line)
        if m2:
            n = int(m2.group(1))
            _set_source_fields("builtin", status="collecting", count=n, detail=f"{n} listings")
        return
    if mode == "expresskaam":
        m = _WROTE_LISTINGS_RE.search(line)
        if m:
            n = int(m.group(1))
            _set_source_fields(
                "expresskaam", status="collecting", count=n, detail=f"{n} listings",
            )
        return
    if mode == "write":
        m = _WRITE_PREPARING_RE.search(line)
        if m:
            n = int(m.group(1))
            _set_discovery_write_progress(
                step_done=0,
                step_total=n,
                detail=f"preparing {n} listings…",
            )
            return
        m = _WRITE_RICH_PROGRESS_RE.search(line)
        if m:
            done, total = int(m.group(1)), int(m.group(2))
            kwargs: dict = {"step_done": done, "step_total": total}
            if m.group(3) is not None:
                kwargs["added"] = int(m.group(3))
            if m.group(4) is not None:
                kwargs["pruned"] = int(m.group(4))
            if m.group(5) is not None:
                kwargs["skipped"] = int(m.group(5))
            left = max(0, total - done)
            kwargs["detail"] = f"{left} left"
            _set_discovery_write_progress(**kwargs)
            return
        m = _WRITE_PROGRESS_RE.search(line)
        if m:
            done, total = int(m.group(1)), int(m.group(2))
            _set_discovery_write_progress(
                step_done=done,
                step_total=total,
                detail=f"{max(0, total - done)} left",
            )
            return
        m = _WRITE_ADDED_RE.search(line)
        if m:
            _set_discovery_write_progress(added=int(m.group(1)))
            return
        m = _WRITE_TOMBSTONE_RE.search(line)
        if m:
            reason, n = m.group(1), int(m.group(2))
            with _discovery_lock:
                prog = _discovery_state.setdefault("progress", _discovery_progress_defaults())
                prog["pruned"] = int(prog.get("pruned") or 0) + n
                reasons = prog.setdefault("by_reason", {})
                reasons[str(reason)] = int(reasons.get(str(reason), 0)) + n
            return
        m = _WRITE_SKIPPED_RE.search(line)
        if m:
            with _discovery_lock:
                prog = _discovery_state.setdefault("progress", _discovery_progress_defaults())
                prog["skipped"] = int(prog.get("skipped") or 0) + int(m.group(2))
            return
        return
    if mode == "dedup":
        m = _DEDUP_INPUT_RE.search(line)
        if m:
            _merge_discovery_progress(input_listings=int(m.group(1)))
            return
        m = _DEDUP_MERGED_RE.search(line)
        if m:
            _merge_discovery_progress(merged=int(m.group(1)))
            return
        m = _DEDUP_QUALIFIED_RE.search(line)
        if m:
            _merge_discovery_progress(qualified=int(m.group(1)))
            return
        m = _DEDUP_SKIPPED_RE.search(line)
        if m:
            reason, n = m.group(1), int(m.group(2))
            with _discovery_lock:
                prog = _discovery_state.setdefault("progress", _discovery_progress_defaults())
                reasons = prog.setdefault("by_reason", {})
                reasons[str(reason)] = int(reasons.get(str(reason), 0)) + n
            return
        return
    if mode == "dedup_jobs":
        m = _DEDUP_JOBS_MERGED_RE.search(line)
        if m:
            _merge_discovery_progress(merged=int(m.group(1)))
        return
    if mode == "backfill_jd":
        m = _BACKFILL_JD_PROGRESS_RE.search(line)
        if m:
            done, total = int(m.group(1)), int(m.group(2))
            kwargs: dict = {"step_done": done, "step_total": total}
            if m.group(3) is not None:
                kwargs["filled"] = int(m.group(3))
            if m.group(4) is not None:
                kwargs["failed"] = int(m.group(4))
            if m.group(5) is not None:
                kwargs["skipped"] = int(m.group(5))
            if m.group(6) is not None:
                kwargs["remaining"] = int(m.group(6))
            detail_m = re.search(r"\bdetail=(\S+(?:\s+\S+)*)", line or "")
            if detail_m:
                kwargs["detail"] = detail_m.group(1)[:120]
            _set_discovery_write_progress(**kwargs)
        return


class _LogTail:
    """Incrementally read new lines from a growing log file."""

    def __init__(self, path: Path):
        self.path = path
        self._pos = 0
        self._buf = ""

    def poll_lines(self) -> list[str]:
        try:
            with open(self.path, "r", encoding="utf-8", errors="replace") as f:
                f.seek(self._pos)
                chunk = f.read()
                self._pos = f.tell()
        except FileNotFoundError:
            return []
        if not chunk:
            return []
        self._buf += chunk
        lines = self._buf.split("\n")
        self._buf = lines.pop() if lines else ""
        return lines


def _run_subprocess_step(cmd: list[str], log_name: str, timeout_s: int,
                          track_key: str = DISCOVERY_SESSION_KEY,
                          *, allow_abort: bool = False,
                          protect_from_abort: bool = False,
                          log_parse_mode: str | None = None,
                          activity_job_id: str | None = None) -> tuple[int, Path]:
    """Run one pipeline step as a plain subprocess with real logging (not
    /dev/null - piping output away makes it impossible to check progress
    mid-run). Tracked under track_key for is_session_running()'s
    double-start check and for the dashboard's "what's currently running"
    display - callers working on a specific job should pass that job's
    own session_key, not the default, so it's attributed to the right job
    instead of reporting it as a stray discovery run.

    Discovery steps pass allow_abort=True so POST /api/discover/abort can
    kill the process group(s). Parallel scrapes use distinct track_key
    suffixes so they don't overwrite each other in _running_procs.
    protect_from_abort=True (write step) finishes the current write instead
    of killing mid-jobs.json.

    activity_job_id: when set, tee new log lines into the job's Live activity
    buffer (same feed Fast fill uses)."""
    global _discovery_protect_proc
    ROOT.joinpath("logs").mkdir(exist_ok=True)
    log_path = ROOT / "logs" / log_name
    log_file = open(log_path, "w")
    step_start = time.monotonic()
    # New session = own process group so abort can kill children (JobSpy, etc.).
    proc = subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        stdout=log_file,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    with _running_procs_lock:
        _running_procs[track_key] = proc
    if allow_abort:
        _register_discovery_proc(track_key, proc)
        with _discovery_lock:
            _discovery_protect_proc = protect_from_abort
    need_tail = bool(log_parse_mode or activity_job_id)
    tail = _LogTail(log_path) if need_tail else None

    def _consume_tail_lines() -> None:
        if tail is None:
            return
        for line in tail.poll_lines():
            if log_parse_mode:
                _parse_discovery_log_line(line, log_parse_mode)
            if activity_job_id:
                ingest_pipeline_stdout_line(activity_job_id, line)

    exit_code = -1
    last_scrape_heartbeat = time.monotonic()
    try:
        deadline = time.monotonic() + timeout_s
        while True:
            if allow_abort and _discovery_abort_requested() and not protect_from_abort:
                _kill_discovery_process_tree(proc)
                exit_code = DISCOVERY_ABORT_EXIT
                break
            if activity_job_id and _job_fill_hard_aborted(activity_job_id):
                _kill_discovery_process_tree(proc)
                exit_code = FILL_ABORT_EXIT
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _kill_discovery_process_tree(proc)
                exit_code = -1
                break
            try:
                exit_code = proc.wait(timeout=min(0.4, remaining))
                # Abort may have killed us from another thread; normalize.
                if allow_abort and _discovery_abort_requested() and not protect_from_abort:
                    exit_code = DISCOVERY_ABORT_EXIT
                break
            except subprocess.TimeoutExpired:
                _consume_tail_lines()
                if (
                    log_parse_mode
                    and time.monotonic() - last_scrape_heartbeat >= 2.0
                ):
                    last_scrape_heartbeat = time.monotonic()
                    _touch_discovery_scrape_heartbeat()
                continue
        _consume_tail_lines()
    finally:
        with _running_procs_lock:
            _running_procs.pop(track_key, None)
        if allow_abort:
            _unregister_discovery_proc(track_key, proc)
            with _discovery_lock:
                if protect_from_abort or not _discovery_procs_by_key:
                    _discovery_protect_proc = False
        log_file.close()
    _log_timing(log_name.removesuffix(".log"), time.monotonic() - step_start, f"exit={exit_code}")
    if allow_abort and exit_code in (-1, -15) and protect_from_abort:
        kind = "write_timeout" if exit_code == -1 else "shutdown"
        detail = (
            "Write step timed out — will resume on reopen"
            if exit_code == -1
            else "Write interrupted (SIGTERM) — will resume on reopen"
        )
        with _discovery_lock:
            phase = _discovery_state.get("phase")
        _record_last_interruption(kind=kind, detail=detail, phase=phase, exit_code=exit_code)
    return exit_code, log_path


def _listing_file_nonempty(path: Path) -> bool:
    """True if path exists and parses as a non-empty JSON list."""
    if not path.exists() or path.stat().st_size == 0:
        return False
    try:
        data = json.loads(path.read_text())
    except Exception:
        return False
    return isinstance(data, list) and len(data) > 0


def _source_listing_path(today: str, source_id: str) -> Path:
    if source_id in SCOUT_SOURCE_IDS:
        return LISTINGS_DIR / f"{today}-{source_id}.json"
    if source_id in ATS_SOURCE_IDS:
        return LISTINGS_DIR / f"{today}-ats-{source_id}.json"
    if source_id == "builtin":
        return LISTINGS_DIR / f"{today}-builtin.json"
    # Adzuna's file is suffixed -adzuna-in to make its India origin explicit;
    # the others use their bare source id.
    if source_id == "adzuna":
        return LISTINGS_DIR / f"{today}-adzuna-in.json"
    if source_id == "adzuna_us":
        return LISTINGS_DIR / f"{today}-adzuna-us.json"
    if source_id == "remoteok":
        return LISTINGS_DIR / f"{today}-remoteok.json"
    if source_id == "remotive":
        return LISTINGS_DIR / f"{today}-remotive.json"
    if source_id == "himalayas":
        return LISTINGS_DIR / f"{today}-himalayas.json"
    if source_id == "jobicy":
        return LISTINGS_DIR / f"{today}-jobicy.json"
    if source_id == "rss_feeds":
        return LISTINGS_DIR / f"{today}-rss_feeds.json"
    if source_id == "expresskaam":
        return LISTINGS_DIR / f"{today}-expresskaam.json"
    if source_id in INDIA_ONLY_SOURCE_IDS:
        return LISTINGS_DIR / f"{today}-{source_id}.json"
    raise ValueError(f"unknown discovery source: {source_id}")


def _source_qualified_tag(source_id: str) -> str:
    if source_id in ATS_SOURCE_IDS:
        return f"ats-{source_id}"
    return source_id


def _scout_scrape_cmd(
    listing: Path, source_id: str, *, hours_old: int | None,
    skip_urls_file: Path | None = None,
    regions: list[str] | None = None,
) -> list[str]:
    cmd = [PYTHON_BIN, "-u", str(SCOUT_SCRIPT),
           "--sites", source_id, "--out", str(listing)]
    if hours_old:
        cmd.extend(["--hours-old", str(int(hours_old))])
    if skip_urls_file is not None:
        cmd.extend(["--skip-urls", str(skip_urls_file)])
    if regions:
        cmd.extend(["--regions", ",".join(regions)])
    rpt = (os.environ.get("JOBHUNTER_SCOUT_RESULTS_PER_TERM") or "").strip()
    if rpt.isdigit():
        cmd.extend(["--results-per-term", rpt])
    return cmd


def _ats_fetch_mode() -> str:
    """Mirror scrape_ats.ats_fetch_mode for dashboard command wiring."""
    raw = (os.environ.get("JOBHUNTER_ATS_FETCH_MODE") or "").strip()
    if raw:
        return _normalize_ats_fetch_mode(raw)
    return _normalize_ats_fetch_mode(load_discovery_settings().get("ats_fetch_mode", "hot"))


def _ats_no_guess_enabled() -> bool:
    """HOT Discover skips slug guesses; or force via JOBHUNTER_ATS_NO_GUESS=1."""
    if _ats_fetch_mode() == "hot":
        return True
    v = (os.environ.get("JOBHUNTER_ATS_NO_GUESS") or "").strip().lower()
    return v in ("1", "true", "yes", "on")


def _ensure_hot_allowlist_snapshot() -> None:
    """If HOT mode and allowlist missing, snapshot current registry once."""
    if _ats_fetch_mode() != "hot":
        return
    allow = ROOT / "logs" / "ats_hot_allowlist.json"
    if allow.exists():
        return
    try:
        scripts_dir = str(ROOT / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import import_public_ats_slugs as import_slugs  # type: ignore
        import scrape_ats as sa  # type: ignore

        import_slugs.snapshot_hot_allowlist(sa.load_registry())
        print(f"discovery: wrote missing HOT allowlist → {allow}")
    except Exception as e:
        print(
            f"warn: JOBHUNTER_ATS_FETCH_MODE=hot but {allow} missing "
            f"and snapshot failed: {e}"
        )


def _ats_scrape_cmd(listing: Path, source_id: str, *, skip_urls_file: Path | None) -> list[str]:
    cmd = [PYTHON_BIN, "-u", str(ROOT / "scripts" / "scrape_ats.py"),
           "--platforms", source_id, "--out", str(listing)]
    if _ats_no_guess_enabled():
        cmd.append("--no-guess")
    else:
        cmd.extend([
            "--max-guesses", str(ATS_MAX_GUESSES),
            "--guess-budget-s", str(ATS_GUESS_BUDGET_S),
        ])
    if skip_urls_file is not None:
        cmd.extend(["--skip-urls", str(skip_urls_file)])
    return cmd


def _builtin_scrape_cmd(
    listing: Path,
    *,
    skip_urls_file: Path | None,
    days_since_updated: int,
) -> list[str]:
    days = normalize_source_days(days_since_updated)
    cmd = [
        PYTHON_BIN,
        "-u",
        str(ROOT / "scripts" / "scrape_builtin.py"),
        "--out",
        str(listing),
        "--days-since-updated",
        str(days),
    ]
    if skip_urls_file is not None:
        cmd.extend(["--skip-urls", str(skip_urls_file)])
    return cmd


def _adzuna_scrape_cmd(
    listing: Path, *, country: str, max_days: int,
    skip_urls_file: Path | None = None,
) -> list[str]:
    country = "us" if str(country).lower() == "us" else "in"
    script = (
        US_FEED_SOURCE_SCRIPTS["adzuna_us"]
        if country == "us"
        else INDIA_SOURCE_SCRIPTS["adzuna"]
    )
    cmd = [
        PYTHON_BIN, "-u", str(script),
        "--country", country,
        "--out", str(listing),
        "--max-days", str(int(max_days)),
    ]
    if skip_urls_file is not None:
        cmd.extend(["--skip-urls", str(skip_urls_file)])
    return cmd


def _feed_scrape_cmd(
    listing: Path, script: Path, *, skip_urls_file: Path | None = None,
) -> list[str]:
    cmd = [PYTHON_BIN, "-u", str(script), "--out", str(listing)]
    if skip_urls_file is not None:
        cmd.extend(["--skip-urls", str(skip_urls_file)])
    return cmd


def _expresskaam_scrape_cmd(
    listing: Path,
    *,
    skip_urls_file: Path | None,
    days: int = 7,
) -> list[str]:
    days = normalize_source_days(days)
    cmd = [
        PYTHON_BIN,
        "-u",
        str(EXPRESSKAAM_SCRIPT),
        "--out",
        str(listing),
        "--country",
        "United States",
        "--job-category",
        "Technology",
        "--days",
        str(days),
    ]
    if skip_urls_file is not None:
        cmd.extend(["--skip-urls", str(skip_urls_file)])
    return cmd


def _discovery_incremental_merge_enabled() -> bool:
    """Opt-in mid-scrape per-source merge. Default is phase-batch (faster).

    Set ``JOBHUNTER_DISCOVERY_INCREMENTAL_MERGE=1`` to merge each source as it
    finishes (jobs appear sooner in the UI; more jobs.json lock contention).
    """
    v = (os.environ.get("JOBHUNTER_DISCOVERY_INCREMENTAL_MERGE") or "").strip().lower()
    return v in ("1", "true", "yes", "on")


def _discovery_serial_completion_enabled() -> bool:
    """Force serial completion phases (backfill then resolve when auto-resolve on).

    Default overlaps backfill with resolve only when
    ``JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1``. Set
    ``JOBHUNTER_DISCOVERY_SERIAL_COMPLETION=1`` to restore serial order
    (backfill_jd → resolve → tag → prune) when diagnosing lock contention.
    """
    v = (os.environ.get("JOBHUNTER_DISCOVERY_SERIAL_COMPLETION") or "").strip().lower()
    return v in ("1", "true", "yes", "on")


def _discovery_parallel_ats_with_pre_enabled() -> bool:
    """PRE_ATS and ATS scrape batches run together (default on).

    Default overlaps phases so every enabled source starts extracting at once;
    a post-batch seed catch-up still picks up ATS slugs from today's PRE listings
    (``_ats_seed_catchup_from_pre``). Opt out with
    ``JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE=0``.
    """
    v = (os.environ.get("JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE") or "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def _scrape_phase_for_active_sources_unlocked() -> str:
    """Choose scrape phase from live source rows (parallel-safe).

    Narrow labels (scout/ats/builtin) only when a single lane remains active.
    Mixed PRE_ATS+ATS work stays on ``scraping`` so the UI keeps every lane lit.
    """
    sources = _discovery_state.get("sources") or []
    active_ids = {
        s.get("id")
        for s in sources
        if s.get("enabled")
        and s.get("id")
        and s.get("status") in ("collecting", "pending")
    }
    if not active_ids:
        return "scraping"
    feed_ids = set(US_FEED_SOURCE_IDS) | set(INDIA_ONLY_SOURCE_IDS) | {
        "builtin", "expresskaam",
    }
    has_scout = bool(active_ids & set(SCOUT_SOURCE_IDS))
    has_ats = bool(active_ids & set(ATS_SOURCE_IDS))
    has_feeds = bool(active_ids & feed_ids)
    lane_count = sum((has_scout, has_ats, has_feeds))
    if lane_count >= 2:
        return "scraping"
    if has_ats:
        return "ats"
    if has_scout:
        return "scout"
    if active_ids == {"builtin"}:
        return "builtin"
    return "scraping"


def _refresh_discovery_scrape_phase() -> None:
    """Re-label scrape phase from collecting/pending sources (after merges)."""
    with _discovery_lock:
        if not _discovery_state.get("running"):
            return
        phase = str(_discovery_state.get("phase") or "").lower()
        if phase not in (
            "starting", "scraping", "scout", "builtin", "ats", "resuming", "tracker",
            "write", "dedup",
        ):
            return
        next_phase = _scrape_phase_for_active_sources_unlocked()
    _set_discovery_phase(next_phase)


def _ats_seed_catchup_from_pre(
    today: str,
    *,
    ats_source_ids: list[str] | tuple[str, ...],
    skip_urls_file: Path | None = None,
) -> tuple[int, list[Path]]:
    """Fetch only NEW ATS board slugs found in today's PRE_ATS listings.

    Parallel discovery starts ATS on the registry as-is (no wait). After PRE
    finishes, this catch-up extracts newly seen board slugs and fetches just
    those — never re-scrapes untouched/already-known slugs. Returns
    ``(queued_slug_count, listing_paths_updated)`` so callers can rematch
    ingest for paths that grew after the main ATS batch merge.
    """
    if not ats_source_ids:
        return 0, []
    try:
        import scrape_ats as ats  # noqa: WPS433
    except ImportError as e:
        print(f"warn: ATS seed catch-up unavailable: {e}")
        return 0, []

    seed_paths: list[Path] = []
    for sid in PRE_ATS_SOURCE_IDS:
        try:
            path = _source_listing_path(today, sid)
        except ValueError:
            continue
        if path.is_file():
            seed_paths.append(path)
    if not seed_paths:
        return 0, []

    registry = ats.load_registry()
    before = {
        sid: set(registry.get(sid) or [])
        for sid in ats_source_ids
        if sid in ats.SLUG_PATTERNS
    }
    added = ats.extract_slugs(seed_paths, registry)
    if not added:
        return 0, []
    ats.save_registry(registry)
    print(
        f"discovery ATS seed catch-up: {added} new slug(s) from "
        f"{len(seed_paths)} PRE_ATS listing file(s)"
    )

    # Ensure scrapers honor skip-urls during catch-up fetches.
    ats._SKIP_URL_KEYS = ats.load_skip_urls_file(skip_urls_file) if skip_urls_file else set()
    ats._SKIPPED_KNOWN = 0

    queued = 0
    updated: list[Path] = []
    for sid in ats_source_ids:
        if sid not in ats.SCRAPERS:
            continue
        new_slugs = [
            slug for slug in (registry.get(sid) or [])
            if slug not in before.get(sid, set())
        ]
        if not new_slugs:
            continue
        listing = _source_listing_path(today, sid)
        seen = ats._seed_seen_from_out(listing)
        tasks = [(sid, slug) for slug in new_slugs]
        queued += len(tasks)
        print(
            f"discovery ATS seed catch-up: fetching {len(tasks)} new "
            f"{sid} board(s) -> {listing.name}"
        )
        try:
            ats.fetch_board_listings(tasks, seen, listing)
            updated.append(listing)
            # Refresh live count so UI reflects catch-up rows (status stays
            # completed/merged/collecting — final merge rematches ingest).
            try:
                n = _listing_total_count(listing)
            except Exception:
                n = None
            if n is not None:
                detail = f"{n} listings (+{len(tasks)} catch-up)" if n else (
                    f"+{len(tasks)} catch-up boards"
                )
                _set_source_fields(sid, count=n, detail=detail)
        except Exception as e:
            print(f"warn: ATS seed catch-up fetch failed for {sid}: {e}")
    return queued, updated


def _dedup_listing_to_qualified(
    listing_path: Path, today: str, source_tag: str,
) -> Path | None:
    """Run ``dedup_listings`` for one source. Return qualified path or None on failure."""
    if not _listing_file_nonempty(listing_path):
        return None
    qualified_file = LISTINGS_DIR / f"{today}-qualified-{source_tag}.json"
    # Pre-scrape leftover merges still have sources collecting — keep the
    # scrape phase so the UI does not collapse to "Deduplicating…" alone.
    with _discovery_lock:
        still_scraping = any(
            s.get("enabled") and s.get("status") in ("collecting", "pending")
            for s in (_discovery_state.get("sources") or [])
        )
    if still_scraping:
        _refresh_discovery_scrape_phase()
    else:
        _set_discovery_phase("dedup")
    dedup_exit, dedup_log = _run_subprocess_step(
        [PYTHON_BIN, "-u", str(ROOT / "scripts" / "dedup_listings.py"),
         str(listing_path), "--out", str(qualified_file)],
        f"dedup_listings_{source_tag}.log",
        DEDUP_LISTINGS_TIMEOUT_S,
        track_key=f"{DISCOVERY_SESSION_KEY}:dedup:{source_tag}",
        allow_abort=True,
        protect_from_abort=True,
        log_parse_mode="dedup",
    )
    if dedup_exit != 0 or not qualified_file.exists():
        print(f"warn: dedup failed for {source_tag}: exit={dedup_exit} ({dedup_log})")
        return None
    return qualified_file


def _write_discovered_qualified_files(
    qualified_files: list[Path],
    skip_file: Path,
    *,
    write_tag: str,
    timeout_s: int | None = None,
) -> tuple[bool, Path | None]:
    """One ``write_discovered_jobs`` ingest for the given qualified arrays."""
    nonempty = [p for p in qualified_files if _listing_file_nonempty(p)]
    if not nonempty:
        return True, None
    _set_discovery_phase("write")
    total = 0
    for path in nonempty:
        try:
            data = json.loads(path.read_text())
            if isinstance(data, list):
                total += len(data)
        except Exception:
            pass
    _set_discovery_write_progress(
        step_done=0,
        step_total=total,
        detail=(
            f"{total} listings to write ({len(nonempty)} file(s))"
            if total else "processing listings…"
        ),
    )
    if timeout_s is None:
        timeout_s = min(5400, max(300, 180 * len(nonempty)))
    cmd = [
        PYTHON_BIN, "-u", str(ROOT / "scripts" / "write_discovered_jobs.py"),
        *[str(p) for p in nonempty],
        "--skip-companies", str(skip_file),
    ]
    write_exit, write_log = _run_subprocess_step(
        cmd,
        f"write_discovered_jobs_{write_tag}.log",
        timeout_s,
        track_key=f"{DISCOVERY_SESSION_KEY}:write:{write_tag}",
        allow_abort=True,
        protect_from_abort=True,
        log_parse_mode="write",
    )
    if write_exit != 0:
        print(f"warn: write_discovered failed for {write_tag}: exit={write_exit} ({write_log})")
        return False, write_log
    added = _parse_jobs_added_from_log(write_log)
    if added:
        _discovery_checkpoint_meta["jobs_added"] = (
            int(_discovery_checkpoint_meta.get("jobs_added") or 0) + added
        )
        _merge_discovery_progress(added=int(_discovery_checkpoint_meta.get("jobs_added") or 0))
    with _discovery_lock:
        still_collecting = any(
            s.get("enabled") and s.get("status") in ("collecting", "pending")
            for s in (_discovery_state.get("sources") or [])
        )
    if still_collecting:
        # Parallel PRE∥ATS must not collapse the UI to "Scouting Indeed/LinkedIn…"
        # while ATS boards are still collecting.
        _refresh_discovery_scrape_phase()
    return True, write_log


def _incremental_merge_listing(listing_path: Path, today: str, skip_file: Path,
                               source_tag: str) -> bool:
    """Dedup one source listing and merge into jobs.json (opt-in mid-scrape path).

    Returns True on write success, or when dedup produced an empty qualified
    set (nothing to ingest). Used when ``JOBHUNTER_DISCOVERY_INCREMENTAL_MERGE``
    is on; default discovery uses ``_batch_merge_listings`` instead.
    """
    qualified_file = _dedup_listing_to_qualified(listing_path, today, source_tag)
    if qualified_file is None:
        return False
    if not _listing_file_nonempty(qualified_file):
        return True
    ok, write_log = _write_discovered_qualified_files(
        [qualified_file], skip_file, write_tag=source_tag,
    )
    if ok and write_log and _discovery_streaming.get_active_pool():
        _enqueue_jobs_from_write_log(write_log, source_tag)
    return ok


def _batch_merge_listings(
    items: list[tuple[str, Path]],
    today: str,
    skip_file: Path,
    *,
    phase_tag: str,
) -> list[Path]:
    """Parallel ``dedup_listings`` + one ``write_discovered_jobs`` for a phase.

    Returns listing paths that are safe to mark merged (dedup ok; write ok when
    there was anything to ingest). Does not update ``merged_paths`` itself.

    Writes are chunked so one pathological job / timeout cannot strand an
    entire ATS phase (seen as ``Merge incomplete: N listing(s)``).
    """
    pending = [(sid, listing) for sid, listing in items if _listing_file_nonempty(listing)]
    if not pending:
        return []

    qualified_ok: list[tuple[Path, Path]] = []  # (listing, qualified)

    def _dedup_one(sid: str, listing: Path) -> tuple[Path, Path | None]:
        tag = _source_qualified_tag(sid)
        return listing, _dedup_listing_to_qualified(listing, today, tag)

    workers = max(1, len(pending))
    print(
        f"discovery merge [{phase_tag}]: parallel dedup "
        f"{len(pending)} listing(s), workers={workers}"
    )
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_dedup_one, sid, listing) for sid, listing in pending]
        for fut in concurrent.futures.as_completed(futs):
            listing, qualified = fut.result()
            if qualified is not None:
                qualified_ok.append((listing, qualified))

    if not qualified_ok:
        return []

    to_write = [q for _, q in qualified_ok if _listing_file_nonempty(q)]
    empty_only = [listing for listing, q in qualified_ok if not _listing_file_nonempty(q)]
    if not to_write:
        return list(empty_only)

    q_to_listing = {
        q: listing for listing, q in qualified_ok if _listing_file_nonempty(q)
    }
    try:
        chunk_n = int((os.environ.get("JOBHUNTER_MERGE_WRITE_CHUNK") or "4").strip() or "4")
    except ValueError:
        chunk_n = 4
    chunk_n = max(1, min(16, chunk_n))
    chunks = [to_write[i : i + chunk_n] for i in range(0, len(to_write), chunk_n)]
    succeeded: list[Path] = list(empty_only)
    for idx, chunk in enumerate(chunks):
        tag = phase_tag if len(chunks) == 1 else f"{phase_tag}_w{idx}"
        print(
            f"discovery merge [{tag}]: write_discovered "
            f"({len(chunk)} qualified file(s))"
        )
        if _write_discovered_qualified_files(chunk, skip_file, write_tag=tag)[0]:
            for q in chunk:
                succeeded.append(q_to_listing[q])
            continue
        # Chunk failed — retry one file at a time so good boards still merge.
        print(f"warn: merge chunk [{tag}] failed — retrying per file")
        for q in chunk:
            one_tag = f"{tag}_{q.stem[-40:]}"
            if _write_discovered_qualified_files([q], skip_file, write_tag=one_tag)[0]:
                succeeded.append(q_to_listing[q])
            else:
                print(f"warn: merge write failed for {q.name}; leaving unmerged")
    return succeeded


def _listing_total_count(path: Path) -> int:
    """Count list items in a listing JSON file (0 if missing/invalid)."""
    if not path.exists():
        return 0
    try:
        data = json.loads(path.read_text())
    except Exception:
        return 0
    return len(data) if isinstance(data, list) else 0


# Soft-fail log signals: empty listing + these → mark source failed so resume
# re-runs (Indeed ReadTimeout, scout exit-2 soft-fail line, etc.).
_SOFT_FAIL_LOG_RE = re.compile(
    r"(?i)(?:soft-fail:|timed out after|ReadTimeout|warn:\s*scrape failed|"
    r"warn:\s*fetch_json failed|fetch_json failed|rate-limited/transient|"
    r"ConnectionError|ConnectTimeout|MaxRetryError)"
)


def discovery_log_has_soft_fail(log_path: Path | None) -> bool:
    """True when a scrape log shows timeout/error soft-fail signals."""
    if not log_path:
        return False
    try:
        if not log_path.exists():
            return False
        # Tail only — logs can be large; failures are near the end.
        raw = log_path.read_bytes()
        text = raw[-80_000:].decode("utf-8", errors="replace")
    except OSError:
        return False
    return bool(_SOFT_FAIL_LOG_RE.search(text))


def _finalize_discovery_source(
    source_id: str,
    exit_code: int,
    listing_path: Path,
    *,
    aborted: bool,
    log_path: Path | None = None,
) -> None:
    """Mark one catalog source done/failed/stopped from its exit code + listing file.

    Soft-fail rule: 0 listings AND (non-zero exit or timeout/error log
    signals) → ``failed`` (not ``completed``) so resume re-runs the source.
    Clean empty (e.g. RemoteOK all-known, no errors) stays ``completed``.
    """
    if aborted:
        if listing_path.exists():
            _apply_site_counts(
                _count_listings_by_site(listing_path), (source_id,),
                status="stopped", zero_detail="Stopped")
        else:
            _update_discovery_sources(
                (source_id,), status="stopped", detail="Stopped",
                only_if_status=("pending", "collecting", "stopped"))
        return
    # Adzuna without keys exits 0 with an empty file — fail loud in UI status.
    if source_id in ("adzuna", "adzuna_us") and not adzuna_api_keys_present():
        _set_source_fields(
            source_id,
            status="failed",
            count=0,
            detail=ADZUNA_MISSING_KEYS_DETAIL,
        )
        return
    if source_id in BROKEN_SOURCE_IDS:
        _set_source_fields(
            source_id,
            status="failed",
            count=0,
            detail=BROKEN_SOURCE_DETAIL.get(source_id) or "Broken source",
        )
        return

    total = _listing_total_count(listing_path)
    soft_fail = (
        exit_code not in (0, DISCOVERY_ABORT_EXIT)
        or discovery_log_has_soft_fail(log_path)
    )
    if soft_fail:
        if total == 0:
            detail = "Soft-fail (0 listings)"
            if exit_code not in (0, DISCOVERY_ABORT_EXIT):
                detail = f"Soft-fail (exit {exit_code}, 0 listings)"
            _set_source_fields(
                source_id, status="failed", count=0, detail=detail,
            )
            return
        # Partial listings after timeout/errors — do not mark completed; resume
        # should re-run the source instead of skipping it as done.
        detail = f"Soft-fail (partial, {total} listing(s))"
        if exit_code not in (0, DISCOVERY_ABORT_EXIT):
            detail = f"Soft-fail (exit {exit_code}, {total} listing(s))"
        _set_source_fields(
            source_id, status="failed", count=total, detail=detail,
        )
        return

    if listing_path.exists():
        _apply_site_counts(_count_listings_by_site(listing_path), (source_id,))
    elif exit_code != 0:
        _update_discovery_sources((source_id,), status="failed", detail="Failed")
    else:
        _apply_site_counts({}, (source_id,))


def _run_discovery_apply_resolve(*, own_phase: bool = True) -> dict | None:
    """After listings are merged: HTTP-resolve LinkedIn/aggregator apply URLs.

    Does not block scrape/merge. HTTP-only LinkedIn (no CDP unless
    LINKEDIN_ALLOW_CDP=1 is set for a later manual Resolve ATS). Failures
    are logged; discovery still finishes ok. Only runs from Discover when
    ``JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1`` (or from Resolve-links / per-job).
    """
    with _discovery_lock:
        since = _discovery_state.get("started_at")
    _set_discovery_resolve_progress(0, 0, own_phase=own_phase)
    try:
        import resolve_apply_urls as rau
    except ImportError as e:
        print(f"warn: discovery apply resolve unavailable: {e}")
        return None
    try:
        def _progress(done: int, total: int) -> None:
            _set_discovery_resolve_progress(done, total, own_phase=own_phase)

        summary = rau.resolve_discovery_apply_urls(
            since_iso=str(since) if since else None,
            write=True,
            concurrency=20,
            reliable_only=True,
            progress_cb=_progress,
            abort_cb=_discovery_abort_requested,
        )
        if summary:
            errors = summary.get("errors") or []
            _merge_discovery_progress(
                resolve_considered=int(summary.get("considered") or 0),
                resolve_upgraded=len(summary.get("upgraded") or []),
                resolve_failed=len(errors) if isinstance(errors, list) else 0,
                resolve_done=int(summary.get("considered") or 0),
                resolve_total=int(summary.get("considered") or 0),
            )
        print(
            f"discovery apply resolve: considered={summary.get('considered')} "
            f"linkedin={summary.get('linkedin')} other={summary.get('other')} "
            f"high={summary.get('high')} upgraded={len(summary.get('upgraded') or [])} "
            f"aborted={summary.get('aborted')}"
        )
        return summary
    except Exception as e:
        print(f"warn: discovery apply resolve failed: {e}")
        return None


def _format_resolve_links_summary(summary: dict | None) -> str:
    if not summary:
        return "Resolve finished"
    considered = int(summary.get("considered") or 0)
    upgraded = len(summary.get("upgraded") or [])
    if summary.get("aborted"):
        return f"Resolve aborted · {upgraded} upgraded / {considered} considered"
    errors = summary.get("errors") or []
    err_n = len(errors) if isinstance(errors, list) else 0
    if err_n:
        return f"{upgraded} upgraded / {considered} considered · {err_n} errors"
    if considered <= 0:
        return "No unresolved apply URLs"
    return f"{upgraded} upgraded / {considered} considered"


def _begin_resolve_links() -> bool:
    """Mark a standalone resolve-links pass running. Returns False if busy."""
    with _discovery_lock:
        if _discovery_state["running"]:
            return False
        last_finished = (
            _discovery_state.get("last_finished_at") or _discovery_state.get("finished_at")
        )
        _discovery_state.update({
            "running": True,
            "phase": "resolving",
            "phase_label": DISCOVERY_PHASE_LABELS["resolving"],
            "started_at": now_iso(),
            "finished_at": None,
            "last_finished_at": last_finished,
            "ok": None,
            "error": None,
            "sources": [],
            "enabled_sources": list(DISCOVERY_SOURCE_IDS),
            "can_abort": True,
            "abort_requested": False,
            "resumed": False,
            "resume_available": False,
            "run_id": now_iso(),
            "resolve_done": 0,
            "resolve_total": 0,
            "resolve_only": True,
            "progress": _discovery_progress_defaults(),
        })
        _reset_discovery_progress_unlocked()
    return True


def _finish_resolve_links(
    ok: bool,
    *,
    error: str | None = None,
    summary: dict | None = None,
) -> None:
    finished = now_iso()
    aborted = _discovery_abort_requested() or (
        isinstance(error, str) and "abort" in error.lower()
    )
    outcome = "success" if ok and not aborted else ("interrupted" if aborted else "failed")
    summary_text = _format_resolve_links_summary(summary)
    with _discovery_lock:
        _discovery_state.update({
            "running": False,
            "phase": None,
            "phase_label": None,
            "finished_at": finished,
            "last_finished_at": finished,
            "ok": ok and not aborted,
            "error": error,
            "last_outcome": outcome,
            "last_summary": summary_text,
            "can_abort": False,
            "abort_requested": False,
            "resolve_only": False,
        })
    print(f"resolve links: outcome={outcome} {summary_text}")


def _run_resolve_links_standalone(*, limit: int | None = None) -> None:
    """Background worker for POST /api/discover/resolve-links."""
    try:
        import resolve_apply_urls as rau
    except ImportError as e:
        _finish_resolve_links(False, error=f"resolve unavailable: {e}")
        return
    _set_discovery_resolve_progress(0, 0)
    try:
        summary = rau.resolve_discovery_apply_urls(
            since_iso=None,
            limit=limit,
            write=True,
            concurrency=20,
            reliable_only=True,
            progress_cb=_set_discovery_resolve_progress,
            abort_cb=_discovery_abort_requested,
        )
        aborted = bool((summary or {}).get("aborted"))
        errors = (summary or {}).get("errors") or []
        err_n = len(errors) if isinstance(errors, list) else 0
        ok = not aborted and err_n == 0
        if summary:
            _merge_discovery_progress(
                resolve_considered=int(summary.get("considered") or 0),
                resolve_upgraded=len(summary.get("upgraded") or []),
                resolve_failed=err_n,
                resolve_done=int(summary.get("considered") or 0),
                resolve_total=int(summary.get("considered") or 0),
            )
        _finish_resolve_links(ok, summary=summary, error="aborted" if aborted else None)
    except Exception as e:
        print(f"warn: resolve links failed: {e}")
        _finish_resolve_links(False, error=str(e))


_cleanup_pending = False


def _queue_cleanup_pending() -> None:
    """Remember a Cleanup click that arrived while resolve/discovery was busy."""
    global _cleanup_pending
    _cleanup_pending = True


def _drain_cleanup_pending() -> bool:
    """Start a queued cleanup pass if idle. Returns True when a start was attempted."""
    global _cleanup_pending
    if not _cleanup_pending:
        return False
    with _discovery_lock:
        if _discovery_state.get("running"):
            return False
    _cleanup_pending = False
    if not _begin_cleanup():
        # Lost the race — re-queue for the next finish drain.
        _cleanup_pending = True
        return True
    threading.Thread(
        target=_run_cleanup_manual,
        daemon=True,
        name="discovery-cleanup-queued",
    ).start()
    return True


def _preempt_cleanup_for_discovery() -> bool:
    """Abort an in-flight cleanup-only pass so Discover can start; re-queue cleanup."""
    global _cleanup_pending
    with _discovery_lock:
        if not _discovery_state.get("running"):
            return True
        if not _discovery_state.get("cleanup_only"):
            return False
        _discovery_state["abort_requested"] = True
    try:
        _kill_all_discovery_procs()
    except Exception as e:
        print(f"warn: preempt cleanup kill failed: {e}")
    # Wait briefly for cleanup worker to clear running (tests patch sleep/kill).
    for _ in range(50):
        with _discovery_lock:
            if not _discovery_state.get("running"):
                break
        time.sleep(0.05)
    with _discovery_lock:
        _discovery_state["running"] = False
        _discovery_state["cleanup_only"] = False
        _discovery_state["abort_requested"] = False
        _discovery_state["phase"] = None
        _discovery_state["phase_label"] = None
        _discovery_state["can_abort"] = False
    _cleanup_pending = True
    return True


def _begin_cleanup() -> bool:
    """Mark a manual cleanup pass running. Returns False if busy."""
    with _discovery_lock:
        if _discovery_state.get("running"):
            return False
        last_finished = (
            _discovery_state.get("last_finished_at") or _discovery_state.get("finished_at")
        )
        _discovery_state.update({
            "running": True,
            "phase": "completing",
            "phase_label": "Cleaning up…",
            "started_at": now_iso(),
            "finished_at": None,
            "last_finished_at": last_finished,
            "ok": None,
            "error": None,
            "sources": [],
            "enabled_sources": list(DISCOVERY_SOURCE_IDS),
            "can_abort": True,
            "abort_requested": False,
            "resumed": False,
            "resume_available": False,
            "run_id": now_iso(),
            "resolve_only": False,
            "cleanup_only": True,
            "progress": _discovery_progress_defaults(),
        })
        _reset_discovery_progress_unlocked()
    return True


def _finish_cleanup(
    ok: bool,
    *,
    already_clean: bool = False,
    error: str | None = None,
) -> None:
    """Clear discovery running state after manual cleanup."""
    if already_clean:
        finished = now_iso()
        with _discovery_lock:
            _discovery_state.update({
                "running": False,
                "phase": None,
                "phase_label": None,
                "finished_at": finished,
                "last_finished_at": finished,
                "ok": True,
                "error": None,
                "last_outcome": "success",
                "last_summary": "Already clean",
                "can_abort": False,
                "abort_requested": False,
                "cleanup_only": False,
                "resolve_only": False,
            })
        print("cleanup: already clean")
        try:
            _drain_cleanup_pending()
        except Exception as e:
            print(f"warn: drain cleanup after cleanup failed: {e}")
        return
    if error:
        with _discovery_lock:
            _discovery_state["error"] = error
    _finish_completion_recovery_run(ok=ok, trigger="cleanup")
    with _discovery_lock:
        _discovery_state["cleanup_only"] = False
        _discovery_state["resolve_only"] = False
        if ok and not _discovery_state.get("last_summary"):
            _discovery_state["last_summary"] = "Cleanup finished"
    try:
        _drain_cleanup_pending()
    except Exception as e:
        print(f"warn: drain cleanup after cleanup failed: {e}")


def _run_cleanup_manual() -> None:
    """Background worker for POST /api/discover/cleanup."""
    try:
        checkpoint = _load_discovery_checkpoint()
        today = _today_local_iso()
        if checkpoint and not _checkpoint_still_resumable(checkpoint):
            checkpoint = None
        enabled = _prepare_checkpoint_meta_from_disk(checkpoint, today=today)
        merged_paths = set(_discovery_checkpoint_meta.get("merged_paths") or ())
        ck_date = str(_discovery_checkpoint_meta.get("date") or today)
        jobs = read_jobs().get("jobs") or []
        if not cleanup_needs_work(
            checkpoint=checkpoint,
            listings_dir=LISTINGS_DIR,
            today=ck_date,
            merged_paths=merged_paths,
            enabled_ids=enabled,
            jobs=jobs,
        ):
            _finish_cleanup(True, already_clean=True)
            return
        comp = default_completion()
        orphans = scan_orphan_listings(
            LISTINGS_DIR,
            date=ck_date,
            merged_paths=merged_paths,
            enabled_ids=enabled,
        )
        if not orphans:
            comp = mark_phase_done(comp, "merge")
        merges_ok = max(1, int(_discovery_checkpoint_meta.get("merges_ok") or 0))
        _reset_checkpoint_meta(
            date=ck_date,
            merged_paths=merged_paths,
            merges_ok=merges_ok,
            completion=comp,
        )
        ok = _run_discovery_completion_pipeline(today=ck_date, merges_ok=merges_ok)
        _finish_cleanup(ok)
    except Exception as e:
        print(f"warn: cleanup failed: {e}")
        _finish_cleanup(False, error=str(e))


def _begin_completion_only(*, resumed: bool = True) -> bool:
    """Mark discovery running for post-scrape completion (no scrape)."""
    checkpoint = _load_discovery_checkpoint()
    today = _today_local_iso()
    enabled = set(DISCOVERY_SOURCE_IDS)
    if checkpoint:
        enabled_raw = checkpoint.get("enabled_sources")
        if isinstance(enabled_raw, list) and enabled_raw:
            enabled = {sid for sid in enabled_raw if sid in DISCOVERY_SOURCE_IDS}
        run_id = checkpoint.get("run_id") or now_iso()
        started_at = checkpoint.get("started_at") or run_id
        jobs_added = int(checkpoint.get("jobs_added") or 0)
        sources = _sources_from_checkpoint(
            checkpoint,
            enabled,
            scrape_done=True,
            date=checkpoint.get("date") or today,
            merged_paths=set(checkpoint.get("merged_paths") or []),
        )
        last_intr = checkpoint.get("last_interruption")
    else:
        run_id = now_iso()
        started_at = run_id
        jobs_added = int(_discovery_checkpoint_meta.get("jobs_added") or 0)
        sources = _empty_discovery_sources(enabled)
        last_intr = None
    with _discovery_lock:
        if _discovery_state.get("running"):
            return False
        last_finished = _discovery_state.get("last_finished_at") or _discovery_state.get("finished_at")
        _discovery_state.update({
            "running": True,
            "phase": "completing",
            "phase_label": DISCOVERY_PHASE_LABELS["completing"],
            "started_at": started_at,
            "finished_at": None,
            "last_finished_at": last_finished,
            "ok": None,
            "error": None,
            "can_abort": True,
            "abort_requested": False,
            "resumed": resumed,
            "resume_available": False,
            "run_id": run_id,
            "sources": sources,
            "enabled_sources": sorted(enabled, key=lambda s: DISCOVERY_SOURCE_IDS.index(s)),
            "completion_subphase": "completing",
            "last_interruption": last_intr if isinstance(last_intr, dict) else _discovery_state.get("last_interruption"),
            "progress": _discovery_progress_defaults(),
        })
        _reset_discovery_progress_unlocked(jobs_added=jobs_added)
    _flush_discovery_checkpoint("completing")
    return True


def _run_completion_backfill_jd(*, limit: int | None = None) -> bool:
    """Bounded missing-JD backfill batches. Returns True when budget finished.

    Soft-fail batches (script exit > 0 after a normal run, or filled=0) must
    not abort Discover — drip / later batches continue. Negative exit codes
    (timeout / SIGTERM) still fail the phase so shutdown can leave incomplete.
    """
    script = ROOT / "scripts" / "backfill_missing_jds.py"
    if not script.is_file():
        return True
    batch_limit = int(limit or COMPLETION_BACKFILL_JD_LIMIT)
    max_batches = COMPLETION_BACKFILL_JD_MAX_BATCHES
    for batch in range(max_batches):
        if _discovery_abort_requested():
            return False
        _set_discovery_phase("backfill_jd")
        exit_code, _log = _run_subprocess_step(
            [
                PYTHON_BIN, "-u", str(script),
                "--force", "--limit", str(batch_limit),
            ],
            f"backfill_missing_jds_completion_{batch}.log",
            60 * 10,
            allow_abort=True,
            protect_from_abort=True,
        )
        if exit_code < 0:
            # Killed / timed out — leave phase incomplete for resume.
            print(f"warn: completion backfill_jd batch {batch} exit={exit_code}")
            return False
        if exit_code != 0:
            # Soft batch outcome (legacy exit-1 when filled=0/failed>0).
            print(
                f"warn: completion backfill_jd batch {batch} exit={exit_code} "
                "(soft — continuing Discover completion)"
            )
            continue
    return True


def _run_completion_tag_sweep() -> None:
    """One pass: stamp yoe/wm/clearance/salary from on-disk JD for open jobs."""
    _set_discovery_phase("tag")
    try:
        _backfill_yoe_work_mode_once()
        _backfill_clearance_us_person_once()
        _backfill_salary_once()
    except Exception as e:
        print(f"warn: completion tag sweep failed: {e}")


def _backfill_yoe_work_mode_once() -> None:
    try:
        from discovery_filters import (
            detect_work_mode,
            detect_work_mode_fallback,
            extract_min_required_yoe,
            extract_min_required_yoe_fallback,
        )
    except Exception as e:
        print(f"warn: discovery_filters import failed: {e}")
        return
    changed = 0
    with _lock:
        with locked_jobs_for_write() as data:
            for job in data.get("jobs") or []:
                if job.get("status") != "discovered":
                    continue
                desc = _job_desc_for_backfill(job)
                if not desc:
                    continue
                title = job.get("title") or ""
                location = job.get("location") or ""
                touched = False
                if "work_mode" not in job or (
                    job.get("work_mode") == "unknown" and _has_jd_full_for_backfill(job)
                ):
                    mode = detect_work_mode(title=title, location=location, description=desc)
                    if mode != job.get("work_mode"):
                        job["work_mode"] = mode
                        touched = True
                if "min_yoe" not in job or (
                    job.get("min_yoe") is None and _has_jd_full_for_backfill(job)
                ):
                    yoe = extract_min_required_yoe(title=title, description=desc)
                    if yoe != job.get("min_yoe"):
                        job["min_yoe"] = yoe
                        touched = True
                if "min_yoe_fallback" not in job and job.get("min_yoe") is None:
                    yoe_fb = extract_min_required_yoe_fallback(title=title, description=desc)
                    if yoe_fb != job.get("min_yoe_fallback"):
                        job["min_yoe_fallback"] = yoe_fb
                        touched = True
                if "work_mode_fallback" not in job and job.get("work_mode") == "unknown":
                    mode_fb = detect_work_mode_fallback(
                        title=title, location=location, description=desc,
                    )
                    if mode_fb != job.get("work_mode_fallback"):
                        job["work_mode_fallback"] = mode_fb
                        touched = True
                if touched:
                    job["updated_at"] = now_iso()
                    changed += 1
    if changed:
        _invalidate_jobs_list_cache()
        print(f"completion tag sweep: yoe/wm changed={changed}")


def _backfill_clearance_us_person_once() -> None:
    try:
        from discovery_filters import stamp_clearance_us_person_tags
    except Exception as e:
        print(f"warn: stamp_clearance_us_person_tags import failed: {e}")
        return
    changed = 0
    with _lock:
        with locked_jobs_for_write() as data:
            for job in data.get("jobs") or []:
                if job.get("status") != "discovered":
                    continue
                desc = _job_desc_for_backfill(job)
                if not desc and not _has_jd_full_for_backfill(job):
                    continue
                tags = stamp_clearance_us_person_tags(
                    title=job.get("title"),
                    company=job.get("company"),
                    location=job.get("location"),
                    description=desc,
                    url=job.get("apply_url") or job.get("job_url"),
                    job_type=job.get("job_type"),
                )
                prev = (
                    job.get("clearance"),
                    job.get("us_person"),
                    job.get("staffing_agency"),
                    job.get("c2c"),
                )
                new = (
                    tags["clearance"],
                    tags["us_person"],
                    tags["staffing_agency"],
                    tags["c2c"],
                )
                if prev != new:
                    job["clearance"] = tags["clearance"]
                    job["us_person"] = tags["us_person"]
                    job["staffing_agency"] = tags["staffing_agency"]
                    job["c2c"] = tags["c2c"]
                    job["updated_at"] = now_iso()
                    changed += 1
    if changed:
        _invalidate_jobs_list_cache()
        print(f"completion tag sweep: clearance/us_person changed={changed}")


def _backfill_salary_once() -> None:
    try:
        from discovery_filters import extract_salary, extract_salary_fallback
    except Exception as e:
        print(f"warn: salary extract import failed: {e}")
        return
    changed = 0
    with _lock:
        with locked_jobs_for_write() as data:
            for job in data.get("jobs") or []:
                if job.get("status") != "discovered":
                    continue
                desc = _job_desc_for_backfill(job)
                if not desc:
                    continue
                touched = False
                if "salary" not in job:
                    sal = extract_salary(description=desc)
                    if sal:
                        job["salary"] = sal
                        touched = True
                if "salary_fallback" not in job and not job.get("salary"):
                    sal_fb = extract_salary_fallback(description=desc)
                    if sal_fb:
                        job["salary_fallback"] = sal_fb
                        touched = True
                if touched:
                    job["updated_at"] = now_iso()
                    changed += 1
    if changed:
        _invalidate_jobs_list_cache()
        print(f"completion tag sweep: salary changed={changed}")


def _run_completion_prune() -> bool:
    """Rule-based prune only — no HTTP closed-posting sweep on auto paths.

    Returns False when abort was requested (before or during the sweep) so the
    completion pipeline does not mark prune done.
    """
    if _discovery_abort_requested():
        return False
    _set_discovery_phase("prune")
    moved, by_reason = _auto_delete_sweep_once(set(AUTO_PRUNE_REASONS))
    if moved:
        print(f"completion prune: moved={moved} by_reason={by_reason or {}}")
    return not _discovery_abort_requested()


def _merge_orphan_listings(
    pairs: list[tuple[str, Path]],
    *,
    today: str,
    skip_file: Path,
) -> bool:
    """Merge orphan/unmerged listing files; update merged_paths on success."""
    if not pairs:
        _sync_completion_merge_phase(date=today)
        return True
    merged_listings = _batch_merge_listings(
        pairs, today, skip_file, phase_tag="orphan_recovery",
    )
    merged_paths = set(_discovery_checkpoint_meta.get("merged_paths") or ())
    merges_ok = int(_discovery_checkpoint_meta.get("merges_ok") or 0)
    for listing in merged_listings:
        key = str(listing)
        if key not in merged_paths:
            merged_paths.add(key)
            merges_ok += 1
    _discovery_checkpoint_meta["merged_paths"] = merged_paths
    _discovery_checkpoint_meta["merges_ok"] = merges_ok
    _flush_discovery_checkpoint("completing")
    _sync_completion_merge_phase(date=today)
    return bool(merged_listings) or not pairs


def _run_discovery_completion_pipeline(
    *,
    from_phase: str | None = None,
    skip_file: Path | None = None,
    today: str | None = None,
    merges_ok: int | None = None,
    abort_skips: frozenset[str] | None = None,
) -> bool:
    """Idempotent post-scrape pipeline: merge → dedup → backfill → [resolve?] → tag → prune.

    Apply-URL resolve runs only when ``JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1``;
    otherwise the resolve phase is marked done without work (manual Resolve).

    abort_skips: phases that stop the pipeline when abort_requested. Default is
    all phases (cooperative abort). Pass a smaller set (e.g. skip only tag/prune)
    when finishing ingest after a user abort so Abort cannot hang in prune.
    """
    day = today or _discovery_checkpoint_meta.get("date") or _today_local_iso()
    if merges_ok is None:
        merges_ok = int(_discovery_checkpoint_meta.get("merges_ok") or 0)
    completion = _checkpoint_completion()
    start_idx = 0
    if from_phase and from_phase in COMPLETION_PHASES:
        start_idx = COMPLETION_PHASES.index(from_phase)
    phases_abort_skips = (
        frozenset(COMPLETION_PHASES) if abort_skips is None else frozenset(abort_skips)
    )

    for phase in COMPLETION_PHASES[start_idx:]:
        if _discovery_abort_requested() and phase in phases_abort_skips:
            _flush_discovery_checkpoint("incomplete")
            return False
        if completion.get(phase):
            continue

        if phase == "merge":
            _set_discovery_phase("write")
            merged_paths = set(_discovery_checkpoint_meta.get("merged_paths") or ())
            orphans = scan_orphan_listings(
                LISTINGS_DIR,
                date=str(day),
                merged_paths=merged_paths,
                enabled_ids=_discovery_enabled_set(),
            )
            unmerged = _discovery_unmerged_nonempty_paths(
                date=str(day), merged_paths=merged_paths,
            )
            pending: list[tuple[str, Path]] = list(orphans)
            for path_str in unmerged:
                path = Path(path_str)
                sid = path.name.replace(f"{day}-", "").replace(".json", "")
                if path_str not in {str(p) for _, p in pending}:
                    pending.append((sid, path))
            if pending:
                if skip_file is None:
                    skip_file = ROOT / "logs" / "tracked-companies-skip.json"
                    if not skip_file.exists():
                        tracker_exit, _ = _run_subprocess_step(
                            [PYTHON_BIN, "-u", str(ROOT / "scripts" / "tracker.py"),
                             "list-companies", "--out", str(skip_file)],
                            "tracker_list_completion.log", 30,
                            allow_abort=True,
                        )
                        if tracker_exit != 0 or not skip_file.exists():
                            print("warn: completion merge skipped — tracker failed")
                            _flush_discovery_checkpoint("incomplete")
                            return False
                if not _merge_orphan_listings(pending, today=str(day), skip_file=skip_file):
                    _flush_discovery_checkpoint("incomplete")
                    return False
            else:
                _sync_completion_merge_phase(date=str(day))
            completion = _checkpoint_completion()

        elif phase == "dedup_jobs":
            if merges_ok <= 0:
                _mark_completion_phase_done("dedup_jobs")
                completion = _checkpoint_completion()
                continue
            _set_discovery_phase("dedup_jobs")
            exit_code, _ = _run_subprocess_step(
                [PYTHON_BIN, "-u", str(ROOT / "scripts" / "dedup_jobs.py")],
                "dedup_jobs.log",
                DEDUP_JOBS_TIMEOUT_S,
                allow_abort=True,
                protect_from_abort=True,
                log_parse_mode="dedup_jobs",
            )
            if exit_code < 0 or _discovery_abort_requested():
                _flush_discovery_checkpoint("incomplete")
                return False
            if exit_code != 0:
                print(
                    f"warn: completion dedup_jobs exit={exit_code} "
                    "(soft — continuing Discover completion)"
                )

        elif phase == "backfill_jd":
            if not _discovery_backfill_jd_enabled():
                _mark_completion_phase_done("backfill_jd")
                completion = _checkpoint_completion()
                continue
            # Overlap JD backfill with apply-URL resolve only when auto-resolve
            # is opted in. Default Discover skips resolve (manual Resolve ATS /
            # Discover → Resolve). Set JOBHUNTER_DISCOVERY_SERIAL_COMPLETION=1
            # to force serial order when both run.
            run_resolve_parallel = (
                _discovery_auto_resolve_enabled()
                and not _discovery_serial_completion_enabled()
                and not completion.get("resolve")
            )
            if run_resolve_parallel:
                print("completion: parallel backfill_jd + resolve")
                _set_discovery_phase(
                    "backfill_jd",
                    label="Backfilling JDs + resolving apply links…",
                )
                bf_ok = False
                resolve_result: dict | None = None
                resolve_err: Exception | None = None

                def _bf_worker() -> None:
                    nonlocal bf_ok
                    bf_ok = _run_completion_backfill_jd()

                def _resolve_worker() -> None:
                    nonlocal resolve_result, resolve_err
                    try:
                        resolve_result = _run_discovery_apply_resolve(own_phase=False)
                    except Exception as e:  # pragma: no cover - logged below
                        resolve_err = e

                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                    f_bf = pool.submit(_bf_worker)
                    f_res = pool.submit(_resolve_worker)
                    f_bf.result()
                    f_res.result()
                resolve_failed = resolve_err is not None or (
                    isinstance(resolve_result, dict) and resolve_result.get("error")
                )
                if resolve_failed:
                    if resolve_err is not None:
                        print(f"warn: parallel resolve failed: {resolve_err}")
                    else:
                        print("warn: parallel resolve returned error (soft — continuing)")
                _mark_completion_phase_done("resolve")
                completion = _checkpoint_completion()
                _flush_discovery_checkpoint("completing")
                if not bf_ok:
                    if _discovery_abort_requested():
                        _flush_discovery_checkpoint("incomplete")
                        return False
                    print("warn: completion backfill_jd incomplete (soft — continuing)")
            else:
                bf_ok = _run_completion_backfill_jd()
                if not bf_ok:
                    if _discovery_abort_requested():
                        _flush_discovery_checkpoint("incomplete")
                        return False
                    print("warn: completion backfill_jd incomplete (soft — continuing)")

        elif phase == "resolve":
            if not _discovery_auto_resolve_enabled():
                print(
                    "completion: skip resolve "
                    "(manual only; set JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1 to enable)"
                )
                _mark_completion_phase_done("resolve")
                completion = _checkpoint_completion()
                continue
            _set_discovery_phase("resolving")
            try:
                _run_discovery_apply_resolve()
            except Exception as e:
                print(f"warn: completion resolve failed: {e}")

        elif phase == "tag":
            _run_completion_tag_sweep()

        elif phase == "prune":
            if not _run_completion_prune():
                if _discovery_abort_requested():
                    _flush_discovery_checkpoint("incomplete")
                    return False
                print("warn: completion prune failed (soft — continuing)")

        _mark_completion_phase_done(phase)
        completion = _checkpoint_completion()
        _flush_discovery_checkpoint("completing")

    return completion_all_done(completion)


def _discovery_actively_running() -> bool:
    """True when Discover scrape or completion pipeline is in progress."""
    if is_session_running(DISCOVERY_SESSION_KEY):
        return True
    with _discovery_lock:
        if _discovery_state.get("running"):
            return True
    return len(_discovery_current_procs) > 0


def _prepare_checkpoint_meta_from_disk(checkpoint: dict | None, *, today: str) -> set[str]:
    """Hydrate in-memory checkpoint meta from disk; return enabled source ids."""
    enabled: set[str] = set(DISCOVERY_SOURCE_IDS)
    if checkpoint:
        enabled_raw = checkpoint.get("enabled_sources")
        if isinstance(enabled_raw, list) and enabled_raw:
            enabled = {sid for sid in enabled_raw if sid in DISCOVERY_SOURCE_IDS}
        _reset_checkpoint_meta(
            run_id=checkpoint.get("run_id"),
            date=checkpoint.get("date") or today,
            merged_paths=set(checkpoint.get("merged_paths") or []),
            merges_ok=int(checkpoint.get("merges_ok") or 0),
            jobs_added=int(checkpoint.get("jobs_added") or 0),
            completion=_load_checkpoint_completion(checkpoint),
        )
        if checkpoint.get("sources"):
            scrape_done = not scrape_work_remaining(checkpoint, enabled)
            rows = _sources_from_checkpoint(
                checkpoint,
                enabled,
                scrape_done=scrape_done,
                date=checkpoint.get("date") or today,
                merged_paths=set(checkpoint.get("merged_paths") or []),
            )
            with _discovery_lock:
                _discovery_state["sources"] = rows
                _discovery_state["enabled_sources"] = sorted(
                    enabled, key=lambda s: DISCOVERY_SOURCE_IDS.index(s),
                )
                if not _discovery_state.get("started_at"):
                    _discovery_state["started_at"] = (
                        checkpoint.get("started_at") or checkpoint.get("run_id")
                    )
                if not _discovery_state.get("run_id"):
                    _discovery_state["run_id"] = checkpoint.get("run_id")
                last_intr = checkpoint.get("last_interruption")
                if isinstance(last_intr, dict):
                    _discovery_state["last_interruption"] = last_intr
    else:
        _reset_checkpoint_meta(date=today, merged_paths=set(), merges_ok=0)
    return enabled


def _close_idle_completed_checkpoint(checkpoint: dict, *, trigger: str) -> None:
    """Clear a scrape+completion-done checkpoint left at status=incomplete.

    Soft-fail sources that already merged must not keep Discover incomplete.
    """
    jobs_added = int(checkpoint.get("jobs_added") or 0)
    finished = now_iso()
    summary = {
        "startup": "Completed on startup",
        "maintenance": "Completed (maintenance)",
        "hydrate": "Completed",
        "cli": "Completed (cli)",
        "cleanup": "Cleanup finished",
    }.get(trigger, f"Completed ({trigger})")
    with _discovery_lock:
        _discovery_state["running"] = False
        _discovery_state["phase"] = None
        _discovery_state["phase_label"] = None
        _discovery_state["finished_at"] = finished
        _discovery_state["last_finished_at"] = finished
        _discovery_state["resumed"] = False
        _discovery_state["ok"] = True
        _discovery_state["error"] = None
        _discovery_state["last_outcome"] = "success"
        _discovery_state["last_summary"] = summary
        _discovery_state["last_jobs_added"] = jobs_added
        _discovery_state["last_successful_jobs_added"] = jobs_added
        _discovery_state["resume_available"] = False
    _persist_discovery_last_run(
        finished, True, outcome="success", summary=summary, jobs_added=jobs_added,
    )
    _record_successful_discover(finished, jobs_added=jobs_added)
    _clear_discovery_checkpoint()
    _reset_checkpoint_meta()


def _finish_completion_recovery_run(*, ok: bool, trigger: str) -> None:
    """Clear discovery running state after a completion-only pipeline pass."""
    with _discovery_lock:
        _discovery_state["running"] = False
        _discovery_state["phase"] = None
        _discovery_state["phase_label"] = None
        _discovery_state["finished_at"] = now_iso()
        _discovery_state["last_finished_at"] = _discovery_state["finished_at"]
        _discovery_state["resumed"] = False
    if ok and _discovery_run_fully_complete():
        jobs_added = int(_discovery_checkpoint_meta.get("jobs_added") or 0)
        finished = _discovery_state.get("finished_at") or now_iso()
        summary = {
            "startup": "Completed on startup",
            "maintenance": "Completed (maintenance)",
            "cleanup": "Cleanup finished",
            "cli": "Completed (cli)",
            "hydrate": "Completed",
        }.get(trigger, f"Completed ({trigger})")
        _clear_discovery_checkpoint()
        _reset_checkpoint_meta()
        with _discovery_lock:
            _discovery_state["ok"] = True
            _discovery_state["error"] = None
            _discovery_state["last_outcome"] = "success"
            _discovery_state["last_summary"] = summary
            _discovery_state["last_jobs_added"] = jobs_added
            _discovery_state["last_successful_jobs_added"] = jobs_added
            _discovery_state["resume_available"] = False
        _persist_discovery_last_run(
            str(finished), True, outcome="success", summary=summary, jobs_added=jobs_added,
        )
        _record_successful_discover(str(finished), jobs_added=jobs_added)
    else:
        _flush_discovery_checkpoint("incomplete")
        with _discovery_lock:
            _discovery_state["ok"] = False
            _discovery_state["resume_available"] = True
            if not _discovery_state.get("error"):
                _discovery_state["error"] = (
                    "Incomplete — will auto-resume on reopen"
                    if _discovery_auto_resume_enabled()
                    else "Incomplete — click Discover to continue"
                )


def _run_completion_recovery(*, trigger: str = "startup") -> bool:
    """Run completion pipeline when orphans or incomplete phases remain."""
    checkpoint = _load_discovery_checkpoint()
    today = _today_local_iso()
    if checkpoint and not _checkpoint_still_resumable(checkpoint):
        checkpoint = None

    enabled = _prepare_checkpoint_meta_from_disk(checkpoint, today=today)
    merged_paths = set(_discovery_checkpoint_meta.get("merged_paths") or ())
    ck_date = str(_discovery_checkpoint_meta.get("date") or today)

    if not maintenance_needs_work(
        checkpoint=checkpoint,
        listings_dir=LISTINGS_DIR,
        today=ck_date,
        merged_paths=merged_paths,
        enabled_ids=enabled,
    ):
        if (
            checkpoint
            and not scrape_work_remaining(checkpoint, enabled)
            and not needs_completion(checkpoint)
            and not _discovery_actively_running()
        ):
            print(f"{trigger}: closing completed checkpoint (was incomplete)")
            _close_idle_completed_checkpoint(checkpoint, trigger=trigger)
            return True
        return False

    print(f"{trigger}: running completion pipeline…")
    with _discovery_lock:
        _discovery_state["error"] = "Completing previous run…"
    if not _begin_completion_only(resumed=True):
        return False
    ok = _run_discovery_completion_pipeline()
    _finish_completion_recovery_run(ok=ok, trigger=trigger)
    return True


def _run_discovery_maintenance_once() -> bool:
    """One periodic maintenance pass. Returns True when pipeline ran."""
    global _discovery_maintenance_last_run
    _discovery_maintenance_last_run = now_iso()
    if _discovery_actively_running():
        print("discovery maintenance: skipped — discovery active")
        return False
    with _discovery_maintenance_lock:
        if _discovery_actively_running():
            return False
        healed = False
        try:
            # Always attempt stranded-listing / pause / incomplete self-heal
            # even when the full completion pipeline has nothing to resume.
            heal = _run_coverage_self_heal_once(reason="maintenance")
            healed = bool((heal.get("merge") or {}).get("merged"))
        except Exception as e:
            print(f"warn: coverage self-heal during maintenance failed: {e}")
        try:
            ran = _run_completion_recovery(trigger="maintenance")
            if ran:
                print("discovery maintenance: completion pipeline finished")
            return bool(ran or healed)
        except Exception as e:
            print(f"warn: discovery maintenance failed: {e}")
            return healed


def _discovery_maintenance_loop() -> None:
    """While dashboard is up: periodically finish missed completion phases."""
    _wait_jobs_list_boot()
    interval_s = _discovery_maintenance_interval_s()
    if interval_s <= 0:
        print("discovery maintenance: disabled (interval <= 0)")
        return
    print(f"discovery maintenance: every {interval_s}s while dashboard is up")
    while True:
        time.sleep(interval_s)
        _run_discovery_maintenance_once()


def _startup_discovery_recovery() -> None:
    """On dashboard startup: auto-resume scrape or run completion pipeline."""
    try:
        # Merge stranded listings before any checkpoint clear/heal.
        _ingest_stranded_listings(reason="startup")
    except Exception as e:
        print(f"warn: startup stranded listing merge failed: {e}")
    if not _discovery_auto_resume_enabled():
        try:
            _run_coverage_self_heal_once(reason="startup_no_autoresume")
        except Exception as e:
            print(f"warn: continuous poll pause reconcile failed: {e}")
        return
    global _discovery_recovery_started
    time.sleep(0.75)  # let HTTP bind; do not block listen()
    with _discovery_recovery_lock:
        if _discovery_recovery_started:
            return
        _discovery_recovery_started = True
    try:
        checkpoint = _load_discovery_checkpoint()
        today = _today_local_iso()
        if checkpoint and not _checkpoint_still_resumable(checkpoint):
            checkpoint = None

        enabled = _prepare_checkpoint_meta_from_disk(checkpoint, today=today)

        if checkpoint and _checkpoint_has_leftover(checkpoint, enabled):
            print("startup recovery: auto-resuming discovery scrape…")
            with _discovery_lock:
                _discovery_state["error"] = "Auto-resuming previous run…"
            if _begin_discovery(enabled):
                threading.Thread(
                    target=run_scout_scrape_then_dedup,
                    daemon=True,
                    name="discovery-auto-resume",
                ).start()
        else:
            _run_completion_recovery(trigger="startup")
    except Exception as e:
        print(f"warn: startup discovery recovery failed: {e}")
        _flush_discovery_checkpoint("incomplete")
    # After resume/completion attempt: timeout heal + pause reconcile so lean
    # poll is never left blocked by a dead catch-up / orphaned pause.
    try:
        _heal_stale_catchup_if_needed(force=True)
    except Exception as e:
        print(f"warn: startup stale catch-up heal failed: {e}")
    try:
        _reconcile_continuous_poll_discovery_pause()
    except Exception as e:
        print(f"warn: continuous poll pause reconcile failed: {e}")


def _persist_discovery_interrupted_on_exit(reason: str = "shutdown") -> None:
    """Ensure checkpoint is never left forever-``running`` after process exit."""
    try:
        with _discovery_lock:
            running = bool(_discovery_state.get("running"))
        ck = _load_discovery_checkpoint()
        ck_status = (ck or {}).get("status") if ck else None
        if not running and ck_status not in ("running", "completing"):
            return
        _mark_incomplete_sources_stopped()
        scrape_left = bool(
            ck and scrape_work_remaining(
                ck,
                set((ck or {}).get("enabled_sources") or DISCOVERY_SOURCE_IDS),
                enabled_regions=enabled_discovery_regions(),
                logs_dir=_discovery_logs_dir(),
            )
        )
        status = "incomplete"
        if ck and not scrape_left and needs_completion(ck):
            status = "completing"
        _record_last_interruption(
            kind="shutdown",
            detail=f"Discovery interrupted ({reason})",
            phase=status,
        )
        _flush_discovery_checkpoint(status if status == "completing" else "incomplete")
        print(f"discovery: checkpoint marked {status} on exit ({reason})")
    except Exception as e:
        print(f"warn: discovery exit checkpoint flush failed: {e}")


def _run_discovery_scrape_phases(
    pre_ats_jobs: list,
    ats_jobs: list,
    *,
    run_source_batch,
    rebuild_skip_urls,
    today: str,
    skip_urls_file: Path | None,
) -> list[Path]:
    """Run PRE_ATS and ATS together (default), or serial when opted out.

    Default (``JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE`` on) starts both
    batches immediately: ATS uses the current registry (known slugs only);
    after PRE finishes and the ATS batch settles, ``_ats_seed_catchup_from_pre``
    fetches only newly surfaced board slugs. Opt out with ``=0`` for classic
    PRE_ATS-then-ATS order. Returns listing paths updated by catch-up (may be
    empty) so the caller can rematch ingest.
    """
    parallel_ats = _discovery_parallel_ats_with_pre_enabled()
    if parallel_ats and pre_ats_jobs and ats_jobs and not _discovery_abort_requested():
        all_ids = tuple(
            sid for sid, *_ in list(pre_ats_jobs) + list(ats_jobs)
        )
        _update_discovery_sources(
            all_ids,
            status="collecting",
            detail="Starting…",
            only_if_status=("pending", "stopped"),
        )
        _set_discovery_phase("scraping")
        print(
            "discovery: PARALLEL_ATS_WITH_PRE — ATS overlapping PRE_ATS "
            f"({len(pre_ats_jobs)} pre + {len(ats_jobs)} ats); "
            "ATS on known slugs now; catch-up for new slugs after PRE+ATS settle"
        )
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_pre = pool.submit(run_source_batch, pre_ats_jobs)
            f_ats = pool.submit(
                run_source_batch, ats_jobs, phase_label="ats",
            )
            # Wait for PRE first so catch-up can read creatives; ATS may still
            # be running on known slugs. Catch-up writes the same listing files
            # as ATS, so wait for ATS too before fetching new boards.
            f_pre.result()
            rebuild_skip_urls()
            f_ats.result()
        catchup_paths: list[Path] = []
        if not _discovery_abort_requested():
            _queued, catchup_paths = _ats_seed_catchup_from_pre(
                today,
                ats_source_ids=[sid for sid, *_ in ats_jobs],
                skip_urls_file=skip_urls_file,
            )
        return list(catchup_paths)

    if parallel_ats and (pre_ats_jobs or ats_jobs):
        print(
            "discovery: PARALLEL_ATS_WITH_PRE ignored "
            "(need both PRE_ATS and ATS batches); using default order"
        )
    if pre_ats_jobs:
        run_source_batch(pre_ats_jobs)
        # After pre-ATS merge, refresh skip-urls so ATS scrapers see
        # newly ingested apply URLs from scout/feeds.
        rebuild_skip_urls()
    if ats_jobs and not _discovery_abort_requested():
        run_source_batch(ats_jobs, phase_label="ats")
    return []



def run_scout_scrape_then_dedup() -> None:
    """Scraping, dedup/qualify filtering, the already-tracked-company check,
    and the jobs.json write are all pure mechanical work with no judgment
    calls in them - run them as plain subprocesses, not inside an LLM turn.
    Babysitting a 5-15min scrape token-by-token wastes agent turn time/
    budget and can blow past the gateway's hard per-turn timeout, silently
    killing the whole run mid-work (observed: a combined scrape+dedup turn
    aborted with 'request timed out' after exactly the --timeout value,
    having already scraped successfully but never reaching the jobs.json
    write). Re-deriving dedup/filter logic from scratch every run is also
    unreliable - a plain script keeps the matching consistent.

    The already-tracked-company check used to need an agent turn to query
    Notion. Now that the tracker is a local Excel file (application_tracker
    .xlsx, via scripts/tracker.py), that check is just as mechanical as
    everything else - so a normal discovery run needs zero agent/LLM
    involvement end to end. The agent only gets pulled in if one of these
    steps actually fails and needs a human-judgment fix.

    Each enabled catalog source runs as its own subprocess. Scrapes run in two
    phases (PRE_ATS then ATS by default — ATS waits so ``scrape_ats`` can seed
    board slugs from today's aggregator listing URLs). Within each phase every
    enabled source runs in a ThreadPool sized to the batch (fully parallel).
    Default ``JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE`` overlaps PRE_ATS+ATS
    so every enabled source scrapes together; ``=0`` restores serial phases.
    Post-batch slug seed catch-up still runs in parallel mode. After each phase, listings are
    deduped in parallel and merged with **one** ``write_discovered_jobs`` call
    (phase-batch; default). Mid-scrape per-source merge is opt-in via
    ``JOBHUNTER_DISCOVERY_INCREMENTAL_MERGE=1`` (jobs appear sooner; more lock
    contention). Completion runs ``backfill_jd`` then tag → prune by default
    (resolve is manual). ``JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1`` restores
    ``backfill_jd`` ‖ ``resolve``; ``JOBHUNTER_DISCOVERY_SERIAL_COMPLETION=1``
    forces serial backfill→resolve when both run.
    Global abort still flushes completed/partial listing files before finish.

    Resume: if ``logs/discovery_checkpoint.json`` has leftover work for
    today, completed sources are skipped; incomplete ones continue after
    merging any partial listing file already on disk. Scrapers receive a
    shared skip-urls file (jobs.json + blocked + prior listings) so known
    JDs are not re-fetched."""
    streaming = False
    try:
        today = _discovery_run_date()
        _apply_dashboard_env_defaults()
        _ensure_hot_allowlist_snapshot()
        enabled = _discovery_enabled_set()
        checkpoint = _load_discovery_checkpoint()
        if (
            checkpoint
            and _checkpoint_still_resumable(checkpoint)
            and not _checkpoint_has_leftover(checkpoint, enabled)
            and _checkpoint_needs_completion(checkpoint)
        ):
            print("discovery: scrape complete — running completion pipeline only")
            ok = _run_discovery_completion_pipeline()
            _finish_discovery(ok)
            return
        # Propagate enabled regions (US default, India opt-in) to every
        # discovery child (scout / scrape_ats / scrape_builtin / dedup /
        # write) via env — they inherit os.environ (no env= on Popen).
        regions = enabled_discovery_regions()
        os.environ["JOBHUNTER_DISCOVERY_REGIONS"] = ",".join(regions)
        print(f"discovery regions: {', '.join(regions)}")
        incremental_merge = _discovery_incremental_merge_enabled()
        streaming = _discovery_streaming_enabled()
        print(
            "discovery merge mode: "
            + (
                "streaming (per-source flush + completion workers)"
                if streaming
                else "incremental (per-source)" if incremental_merge else "phase-batch (default)"
            )
        )
        if streaming:
            _start_discovery_streaming_pool()
        LISTINGS_DIR.mkdir(parents=True, exist_ok=True)
        with _discovery_lock:
            resumed = bool(_discovery_state.get("resumed"))
            sources_snap = [dict(s) for s in (_discovery_state.get("sources") or [])]
        skip_ids = {
            s["id"] for s in sources_snap
            if s.get("enabled") and (
                s.get("status") in _DISCOVERY_SOURCE_DONE
                # Soft-fail but already ingested — do not re-scrape on resume.
                or (s.get("status") == "failed" and s.get("merged"))
            )
        }
        merged_paths: set[str] = set(_discovery_checkpoint_meta.get("merged_paths") or ())
        merges_ok = int(_discovery_checkpoint_meta.get("merges_ok") or 0)

        # Known URLs — scrapers skip detail fetches / duplicate rows.
        skip_urls_file = ROOT / "logs" / "discovery_skip_urls.json"
        listing_paths_for_skip: list[Path] = []
        for sid in enabled:
            try:
                listing_paths_for_skip.append(_source_listing_path(today, sid))
            except ValueError:
                pass
        try:
            _write_discovery_skip_urls(
                skip_urls_file, listing_paths_for_skip, force=True,
            )
        except Exception as e:
            print(f"warn: building discovery skip-urls failed: {e}")
            skip_urls_file = None

        recency = resolve_discovery_recency()
        print(
            f"discovery recency: adaptive={recency['days']}d "
            f"(builtin={recency['source_days']['builtin']}, "
            f"indeed={recency['source_days']['indeed']}, "
            f"linkedin={recency['source_days']['linkedin']}, "
            f"adzuna_us={recency['source_days']['adzuna_us']}, "
            f"expresskaam={recency['source_days']['expresskaam']}, "
            f"adzuna={recency['source_days']['adzuna']}, "
            f"last_success={recency['last_successful_discover_at'] or 'never'}, "
            f"jobs_gap={recency['jobs_gap_days']})"
        )

        # Build scrape jobs in two phases: scout / builtin / feed sources first so
        # scrape_ats slug extraction sees today's listing URLs before ATS boards
        # fetch (same-run slug discovery, not next-run).
        pre_ats_jobs: list[tuple[str, Path, list[str], int, str, str]] = []
        ats_jobs: list[tuple[str, Path, list[str], int, str, str]] = []
        region_gaps = _checkpoint_scout_region_gaps(checkpoint, enabled, regions=regions) if checkpoint else {}
        for sid in SCOUT_SOURCE_IDS:
            if sid not in enabled or sid in skip_ids:
                continue
            listing = _source_listing_path(today, sid)
            scout_regions = region_gaps.get(sid) or regions
            cmd = _scout_scrape_cmd(
                listing, sid, hours_old=recency["source_hours"][sid],
                skip_urls_file=skip_urls_file,
                regions=scout_regions,
            )
            pre_ats_jobs.append(
                (sid, listing, cmd, SCOUT_TIMEOUT_S, f"scout_{sid}.log", "scout"))
        if "builtin" in enabled and "builtin" not in skip_ids:
            listing = _source_listing_path(today, "builtin")
            cmd = _builtin_scrape_cmd(
                listing,
                skip_urls_file=skip_urls_file,
                days_since_updated=recency["source_days"]["builtin"],
            )
            pre_ats_jobs.append(
                ("builtin", listing, cmd, 5400, "scrape_builtin.log", "builtin"))
        if "expresskaam" in enabled and "expresskaam" not in skip_ids:
            listing = _source_listing_path(today, "expresskaam")
            cmd = _expresskaam_scrape_cmd(
                listing,
                skip_urls_file=skip_urls_file,
                days=recency["source_days"]["expresskaam"],
            )
            pre_ats_jobs.append(
                ("expresskaam", listing, cmd, EXPRESSKAAM_SOURCE_TIMEOUT_S,
                 "scrape_expresskaam.log", "expresskaam"))
        for sid in US_FEED_SOURCE_IDS:
            if sid not in enabled or sid in skip_ids:
                continue
            listing = _source_listing_path(today, sid)
            if sid == "adzuna_us":
                cmd = _adzuna_scrape_cmd(
                    listing, country="us",
                    max_days=recency["source_days"]["adzuna_us"],
                    skip_urls_file=skip_urls_file,
                )
            else:
                cmd = _feed_scrape_cmd(
                    listing, US_FEED_SOURCE_SCRIPTS[sid],
                    skip_urls_file=skip_urls_file,
                )
            pre_ats_jobs.append(
                (sid, listing, cmd, US_FEED_SOURCE_TIMEOUT_S,
                 f"scrape_{sid}.log", "us_feed"))
        # India-only sources: only meaningful when the India region is on.
        if "india" in regions:
            for sid in INDIA_ONLY_SOURCE_IDS:
                if sid not in enabled or sid in skip_ids:
                    continue
                if sid in BROKEN_SOURCE_IDS:
                    detail = BROKEN_SOURCE_DETAIL.get(sid) or "Broken source"
                    _set_source_fields(
                        sid, status="failed", count=0, detail=detail,
                    )
                    print(f"disabled/skipped ({sid}): {detail}")
                    continue
                listing = _source_listing_path(today, sid)
                if sid == "adzuna":
                    cmd = _adzuna_scrape_cmd(
                        listing, country="in",
                        max_days=recency["source_days"]["adzuna"],
                        skip_urls_file=skip_urls_file,
                    )
                else:
                    cmd = _feed_scrape_cmd(
                        listing, INDIA_SOURCE_SCRIPTS[sid],
                        skip_urls_file=skip_urls_file,
                    )
                pre_ats_jobs.append(
                    (sid, listing, cmd, INDIA_SOURCE_TIMEOUT_S,
                     f"scrape_{sid}.log", "india"))
        for sid in ATS_SOURCE_IDS:
            if sid not in enabled or sid in skip_ids:
                continue
            listing = _source_listing_path(today, sid)
            cmd = _ats_scrape_cmd(
                listing, sid, skip_urls_file=skip_urls_file,
            )
            ats_jobs.append(
                (sid, listing, cmd, ATS_SOURCE_TIMEOUT_S,
                 f"scrape_ats_{sid}.log", "ats"))
        source_jobs = pre_ats_jobs + ats_jobs

        if skip_ids:
            # Keep completed rows visible; clarify they were resumed/skipped.
            for sid in skip_ids:
                with _discovery_lock:
                    for src in _discovery_state.get("sources") or []:
                        if src.get("id") == sid and src.get("status") in ("completed", "merged"):
                            detail = src.get("detail") or ""
                            if "already done" not in detail.lower():
                                n = int(src.get("count") or 0)
                                src["detail"] = (
                                    f"{n} listings (skipped — already done)"
                                    if n else "Skipped — already done"
                                )
                            break

        _set_discovery_phase("resuming" if resumed else "scraping")
        # Parallel default: mark every scrape job collecting before tracker so
        # ATS/feeds aren't stuck pending while PRE_ATS already look active.
        # Serial opt-out (PARALLEL_ATS_WITH_PRE=0): only the first batch.
        start_detail = "Continuing…" if resumed else "Starting…"
        parallel_ats = _discovery_parallel_ats_with_pre_enabled()
        if parallel_ats and source_jobs:
            _update_discovery_sources(
                tuple(sid for sid, *_ in source_jobs),
                status="collecting",
                detail=start_detail,
                only_if_status=("pending", "stopped", "collecting"),
            )
            _set_discovery_phase("scraping")
        elif pre_ats_jobs:
            _update_discovery_sources(
                tuple(sid for sid, *_ in pre_ats_jobs),
                status="collecting",
                detail=start_detail)
        elif ats_jobs:
            _update_discovery_sources(
                tuple(sid for sid, *_ in ats_jobs),
                status="collecting",
                detail=start_detail)
        _flush_discovery_checkpoint("running")

        # Tracker once before first merge (skip-companies for write_discovered_jobs).
        # Deliberately NOT under listings/ — scrape_ats --seed-from globs *.json there.
        # Parallel: keep phase=scraping (sources already collecting) so the UI does
        # not drop ATS/feeds to idle while tracker runs. Serial still shows tracker.
        skip_file = ROOT / "logs" / "tracked-companies-skip.json"
        if not parallel_ats:
            _set_discovery_phase("tracker")
        else:
            _set_discovery_phase(
                "scraping",
                label="Checking tracked companies…",
            )
        tracker_exit, tracker_log = _run_subprocess_step(
            [PYTHON_BIN, "-u", str(ROOT / "scripts" / "tracker.py"),
             "list-companies", "--out", str(skip_file)],
            "tracker_list.log", 30,
            allow_abort=True,
        )
        if tracker_exit == DISCOVERY_ABORT_EXIT or _discovery_abort_requested():
            _mark_incomplete_sources_stopped()
            _flush_discovery_checkpoint("incomplete")
            _finish_discovery(False, "Aborted by user")
            return
        if tracker_exit != 0 or not skip_file.exists():
            err = (
                f"scripts/tracker.py list-companies exited with code {tracker_exit} "
                f"(see {tracker_log})."
            )
            _set_discovery_phase("agent_recovery", error=err)
            run_agent_message(
                DISCOVERY_SESSION_KEY,
                f"{err} Check for a bug in tracker.py and fix it.",
                timeout_s=600,
            )
            _mark_incomplete_sources_stopped()
            _flush_discovery_checkpoint("incomplete")
            _finish_discovery(False, err)
            return

        _set_discovery_phase("scraping")
        scrape_results: dict[str, tuple[int, Path, Path]] = {}

        def _rebuild_skip_urls() -> None:
            """Refresh known-URL skip set after a phase merge (incremental)."""
            nonlocal skip_urls_file
            if skip_urls_file is None:
                return
            try:
                listing_paths = []
                for sid in enabled:
                    try:
                        listing_paths.append(_source_listing_path(today, sid))
                    except ValueError:
                        pass
                _write_discovery_skip_urls(skip_urls_file, listing_paths)
            except Exception as e:
                print(f"warn: rebuilding discovery skip-urls failed: {e}")

        def _note_merge(listing: Path) -> None:
            nonlocal merges_ok
            key = str(listing)
            if key in merged_paths:
                return
            merged_paths.add(key)
            merges_ok += 1
            _discovery_checkpoint_meta["merged_paths"] = set(merged_paths)
            _discovery_checkpoint_meta["merges_ok"] = merges_ok

        def _try_merge(sid: str, listing: Path) -> bool:
            """Single-source merge (incremental mode)."""
            key = str(listing)
            if key in merged_paths:
                return False
            if not _listing_file_nonempty(listing):
                return False
            tag = _source_qualified_tag(sid)
            if _incremental_merge_listing(listing, today, skip_file, tag):
                _note_merge(listing)
                _flush_discovery_checkpoint("running")
                return True
            return False

        def _merge_pending(
            pairs: list[tuple[str, Path]], *, phase_tag: str,
        ) -> list[Path]:
            """Phase-batch: parallel dedup + one write; mark merged_paths.

            Returns listing paths newly marked merged this call.
            """
            pending: list[tuple[str, Path]] = []
            for sid, listing in pairs:
                key = str(listing)
                if key in merged_paths:
                    continue
                if not _listing_file_nonempty(listing):
                    continue
                pending.append((sid, listing))
            if not pending:
                return []
            if incremental_merge and len(pending) == 1:
                ok = _try_merge(pending[0][0], pending[0][1])
                return [pending[0][1]] if ok else []
            merged = _batch_merge_listings(
                pending, today, skip_file, phase_tag=phase_tag,
            )
            for listing in merged:
                _note_merge(listing)
            if merged:
                _flush_discovery_checkpoint("running")
            return list(merged)

        # Completed-but-unmerged leftovers (crash between finalize and merge).
        resume_completed: list[tuple[str, Path]] = []
        for sid in skip_ids:
            try:
                resume_completed.append((sid, _source_listing_path(today, sid)))
            except ValueError:
                pass
        _merge_pending(resume_completed, phase_tag="resume_completed")

        # Before re-scraping incomplete sources: merge leftover partials, then
        # drop those paths from merged_paths so the post-scrape listing merges.
        resume_partials = [(sid, listing) for sid, listing, *_ in source_jobs]
        _merge_pending(resume_partials, phase_tag="resume_partials")
        for sid, listing in resume_partials:
            merged_paths.discard(str(listing))
        _discovery_checkpoint_meta["merged_paths"] = set(merged_paths)
        _discovery_checkpoint_meta["merges_ok"] = merges_ok

        def _run_one_source(
            sid: str, listing: Path, cmd: list[str], timeout_s: int,
            log_name: str, mode: str,
        ) -> tuple[str, int, Path, Path]:
            if _source_abort_requested(sid) or _discovery_abort_requested():
                return sid, DISCOVERY_ABORT_EXIT, Path(""), listing
            code, log = _run_subprocess_step(
                cmd, log_name, timeout_s,
                track_key=_discovery_source_track_key(sid),
                allow_abort=True, log_parse_mode=mode)
            return sid, code, log, listing

        def _run_source_batch(
            batch: list[tuple[str, Path, list[str], int, str, str]],
            *,
            phase_label: str | None = None,
        ) -> None:
            if not batch:
                return
            phase_tag = phase_label or "pre_ats"
            if phase_label:
                # Parallel overlap: keep broad "scraping" so UI lights Scout∥Feeds∥ATS.
                # Serial opt-out may narrow to "ats" when only the ATS batch runs.
                if (
                    phase_label == "ats"
                    and not _discovery_parallel_ats_with_pre_enabled()
                ):
                    _set_discovery_phase("ats")
                else:
                    _set_discovery_phase("scraping")
            # Ensure this batch is collecting (serial path starts batches late;
            # parallel path already marked everyone at begin / phase entry).
            _update_discovery_sources(
                tuple(sid for sid, *_ in batch),
                status="collecting",
                detail="Continuing…" if resumed else "Starting…",
                only_if_status=("pending", "stopped"),
            )
            workers = max(1, len(batch))
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [
                    pool.submit(
                        _run_one_source, sid, listing, cmd, timeout_s, log_name, mode,
                    )
                    for sid, listing, cmd, timeout_s, log_name, mode in batch
                ]
                for fut in concurrent.futures.as_completed(futures):
                    sid, code, log, listing = fut.result()
                    scrape_results[sid] = (code, log, listing)
                    aborted = (
                        _discovery_abort_requested()
                        or _source_abort_requested(sid)
                        or code == DISCOVERY_ABORT_EXIT
                    )
                    _finalize_discovery_source(
                        sid, code, listing, aborted=aborted, log_path=log or None,
                    )
                    if streaming and not aborted:
                        if _flush_source_streaming(
                            sid, listing,
                            today=today,
                            skip_file=skip_file,
                            merged_paths=merged_paths,
                        ):
                            _note_merge(listing)
                            _discovery_checkpoint_meta["merged_paths"] = set(merged_paths)
                            _discovery_checkpoint_meta["merges_ok"] = merges_ok
                            _flush_discovery_checkpoint("running")
                    elif incremental_merge:
                        _try_merge(sid, listing)
                    _flush_discovery_checkpoint("running")
            # Phase-end batch merge (default). Skip when streaming already flushed per source.
            if not streaming:
                _merge_pending(
                    [(sid, listing) for sid, listing, *_ in batch],
                    phase_tag=phase_tag,
                )

        catchup_listings = _run_discovery_scrape_phases(
            pre_ats_jobs,
            ats_jobs,
            run_source_batch=_run_source_batch,
            rebuild_skip_urls=_rebuild_skip_urls,
            today=today,
            skip_urls_file=skip_urls_file,
        )
        # Catch-up may append rows after the ATS phase-batch merge — drop those
        # paths from merged_paths so the final rematch ingests the new boards.
        for listing in catchup_listings or []:
            merged_paths.discard(str(listing))
        _discovery_checkpoint_meta["merged_paths"] = set(merged_paths)
        _discovery_checkpoint_meta["merges_ok"] = merges_ok

        # After all sources settle: still merge any leftover partial files
        # (global abort must not skip flushing completed/partial listings).
        final_pairs: list[tuple[str, Path]] = []
        for sid, listing, *_ in source_jobs:
            if sid not in scrape_results:
                _finalize_discovery_source(
                    sid, DISCOVERY_ABORT_EXIT, listing,
                    aborted=True)
            final_pairs.append((sid, listing))
        _merge_pending(final_pairs, phase_tag="final")

        _mark_incomplete_sources_stopped()
        aborted = _discovery_abort_requested()
        unmerged = _discovery_unmerged_nonempty_paths(
            date=today,
            merged_paths=merged_paths,
            enabled_ids=enabled,
        )
        _flush_discovery_checkpoint(
            "incomplete" if (aborted or unmerged) else "running"
        )

        if unmerged and not aborted:
            # P0: do not strand listings after a single fat write failure —
            # completion merge uses the same chunked path and can recover.
            print(
                f"warn: Merge incomplete after scrape "
                f"({len(unmerged)} listing(s)) — retrying via completion merge"
            )
            _run_discovery_completion_pipeline(
                from_phase="merge",
                skip_file=skip_file,
                today=today,
                merges_ok=merges_ok,
            )
            merged_paths = set(_discovery_checkpoint_meta.get("merged_paths") or ())
            unmerged = _discovery_unmerged_nonempty_paths(
                date=today,
                merged_paths=merged_paths,
                enabled_ids=enabled,
            )
            if unmerged:
                _finish_discovery(
                    False,
                    f"Merge incomplete: {len(unmerged)} listing(s) not ingested",
                )
                return
            _finish_discovery(True)
            return

        if aborted:
            if merges_ok > 0:
                _sync_completion_merge_phase(date=today)
                # Finish ingest after abort; skip long tag/prune so Abort cannot
                # hang forever in auto-delete (known stuck-abort failure mode).
                _run_discovery_completion_pipeline(
                    skip_file=skip_file,
                    today=today,
                    merges_ok=merges_ok,
                    abort_skips=frozenset({
                        "backfill_jd", "resolve", "tag", "prune",
                    }),
                )
            _finish_discovery(merges_ok > 0, "Aborted by user" if merges_ok <= 0 else None)
            return

        _sync_completion_merge_phase(date=today)
        if not unmerged:
            stream_pending = 0
            if streaming:
                pool = _discovery_streaming.get_active_pool()
                if pool is not None:
                    snap = pool.snapshot()
                    stream_pending = int(snap.get("completion_pending") or 0) + int(
                        snap.get("completion_inflight") or 0
                    )
                _stop_discovery_streaming_pool()
                if stream_pending <= 0:
                    for phase in ("backfill_jd", "resolve", "tag", "prune"):
                        _mark_completion_phase_done(phase)
            _run_discovery_completion_pipeline(
                skip_file=skip_file, today=today, merges_ok=merges_ok,
            )
        _finish_discovery(True)
    except Exception as e:
        if streaming:
            _stop_discovery_streaming_pool()
        if _discovery_abort_requested():
            _mark_incomplete_sources_stopped()
            _flush_discovery_checkpoint("incomplete")
            _finish_discovery(False, "Aborted by user")
            return
        _flush_discovery_checkpoint("incomplete")
        _finish_discovery(False, str(e))
        raise


def _metrics_timeline_payload() -> dict:
    """Ops fill-quality trend + ratchet floors (counts only; no PII).

    Reads ``scripts/fastfill/learning_store/metrics_timeline.jsonl``. Missing
    file → empty rows with ratchet ok. Import failures never break the dashboard.
    """
    try:
        sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))
        from metrics_timeline import load_timeline, ratchet_check  # type: ignore

        rows = load_timeline()
        latest = rows[-1] if rows else None
        ok, violations = (True, [])
        if latest is not None:
            ok, violations = ratchet_check(latest, rows[:-1])
        # Slim rows for the chart (last 30).
        slim = [
            {
                "iso": r.get("iso"),
                "label": r.get("label"),
                "pass_rate": r.get("pass_rate"),
                "n": r.get("n"),
                "passed": r.get("passed"),
                "safety_fail_n": r.get("safety_fail_n"),
                "never_submit_all": r.get("never_submit_all", True),
                "by_platform": r.get("by_platform") or {},
            }
            for r in rows[-30:]
        ]
        return {
            "ok": True,
            "n": len(rows),
            "latest": slim[-1] if slim else None,
            "ratchet_ok": ok,
            "ratchet_violations": violations,
            "rows": slim,
        }
    except Exception as e:  # noqa: BLE001
        return {
            "ok": False,
            "error": f"{type(e).__name__}: {e}",
            "n": 0,
            "latest": None,
            "ratchet_ok": True,
            "ratchet_violations": [],
            "rows": [],
        }


def runtime_status() -> dict:
    """Dashboard status bar payload: discovery phase + what's actively
    running. Deliberately excludes profile/PII — ids, company, title,
    status only."""
    local_keys: set[str] = set()
    with _running_procs_lock:
        for k, p in _running_procs.items():
            if p.poll() is None:
                local_keys.add(k)
    try:
        turn_keys = agent_runner.active_turn_keys()
    except Exception as e:
        print(f"warn: active_turn_keys failed: {e}")
        turn_keys = set()
    running_keys = local_keys | turn_keys
    running_jobs = []
    job_prefix = "agent:job-hunter:job-"
    for session_key in sorted(running_keys):
        if session_key == DISCOVERY_SESSION_KEY or not session_key.startswith(job_prefix):
            continue
        snap = _runtime_job_snapshots.get(session_key)
        if snap is None:
            snap = {
                "id": session_key[len(job_prefix):],
                "company": "",
                "title": "",
                "status": "running",
            }
        running_jobs.append(dict(snap))
        if snap.get("id"):
            events = get_fill_activity(str(snap["id"]), tail=8)
            if events:
                last = events[-1]
                detail = (last.get("detail") or last.get("event") or "").strip()
                if detail:
                    running_jobs[-1]["activity_detail"] = detail[:120]
    disc = _discovery_status_in_memory()
    discovery_running = bool(disc.get("running"))
    aj = None
    if running_jobs:
        aj = running_jobs[0]
    elif discovery_running:
        aj = {"id": None, "company": "(discovery run)", "title": "", "status": "discovery"}
    return {
        "discovery": disc,
        "discovery_running": discovery_running,
        "active_job": aj,
        "running_jobs": running_jobs,
        "running_job_ids": [j["id"] for j in running_jobs],
        "ui_lifecycle": ui_lifecycle_status(),
    }


def _parse_jobs_payload(raw: str) -> dict:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise json.JSONDecodeError("jobs root must be object", raw, 0)
    if not isinstance(data.get("jobs"), list):
        data["jobs"] = []
    return data


def _recover_jobs_json_from_backup() -> dict | None:
    """Best-effort restore from jobs.json.bak* when the live file is corrupt."""
    backups = sorted(
        JOBS_FILE.parent.glob("jobs.json.bak*"),
        key=lambda p: p.stat().st_mtime if p.is_file() else 0,
        reverse=True,
    )
    for bak in backups:
        try:
            data = _parse_jobs_payload(bak.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError):
            continue
        try:
            ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            corrupt_path = JOBS_FILE.with_name(f"jobs.json.corrupt-{ts}")
            if JOBS_FILE.exists():
                JOBS_FILE.rename(corrupt_path)
            JOBS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
            print(f"warn: restored jobs.json from {bak.name} (corrupt copy → {corrupt_path.name})")
            return data
        except OSError as e:
            print(f"warn: could not restore jobs.json from {bak.name}: {e}")
    return None


def read_jobs() -> dict:
    # Prefer SQLite when enabled/populated (JOBS_STORE=auto|sqlite).
    if _jl_use_jobs_db():
        data = _jobs_db_mod.load_all_as_dict()
        _remember_read_jobs_snapshot(data)
        return data
    if not JOBS_FILE.exists():
        return {"jobs": []}
    JOBS_LOCK_FILE.touch(exist_ok=True)
    with open(JOBS_LOCK_FILE, "r+") as lockfile:
        flock(lockfile, LOCK_SH)
        try:
            try:
                data = _parse_jobs_payload(JOBS_FILE.read_text(encoding="utf-8"))
                _remember_read_jobs_snapshot(data)
                return data
            except json.JSONDecodeError as e:
                print(f"warn: jobs.json corrupt ({e})")
        finally:
            flock(lockfile, LOCK_UN)
    recovered = _recover_jobs_json_from_backup()
    if recovered is not None:
        return recovered
    try:
        if JOBS_FILE.exists():
            ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            JOBS_FILE.rename(JOBS_FILE.with_name(f"jobs.json.corrupt-{ts}"))
    except OSError as e:
        print(f"warn: could not quarantine corrupt jobs.json: {e}")
    print("warn: jobs.json unreadable — using empty job list")
    return {"jobs": []}


# mtime-gated snapshot of the last parsed jobs store, for hot read-only pollers
# (fill supervisor loop, hard-abort checks). The dedicated lock only protects
# the (mtime, data) pair — never held across file I/O.
_jobs_snapshot_lock = threading.Lock()
_jobs_snapshot: dict = {"mtime_ns": None, "revision": None, "data": None}


def _remember_read_jobs_snapshot(data: dict) -> None:
    try:
        mtime_ns = jobs_cache_stamp_path().stat().st_mtime_ns
    except OSError:
        mtime_ns = None
    with _jobs_snapshot_lock:
        _jobs_snapshot["mtime_ns"] = mtime_ns
        _jobs_snapshot["revision"] = int(data.get("revision") or 0)
        _jobs_snapshot["data"] = data


def read_jobs_cached() -> dict:
    """Return the last parsed jobs store without re-reading when unchanged.

    Falls back to a plain ``read_jobs()`` when the stamp mtime changed (or the
    stat fails / nothing is cached yet), so abort/hold decisions still see
    fresh status within one loop tick. Writers bump SQLite/JSON mtime, so no
    explicit invalidation hook is needed.
    """
    try:
        mtime_ns = jobs_cache_stamp_path().stat().st_mtime_ns
    except OSError:
        mtime_ns = None
    if _jl_use_jobs_db():
        try:
            rev = int(_jobs_db_mod.get_revision() or 0)
        except (TypeError, ValueError):
            rev = None
        if rev is not None:
            with _jobs_snapshot_lock:
                cached_data = _jobs_snapshot["data"]
                if (
                    cached_data is not None
                    and _jobs_snapshot.get("revision") == rev
                ):
                    return cached_data
            data = read_jobs()
            _remember_read_jobs_snapshot(data)
            return data
    if mtime_ns is not None:
        with _jobs_snapshot_lock:
            cached_data = _jobs_snapshot["data"]
            if (
                cached_data is not None
                and _jobs_snapshot["mtime_ns"] == mtime_ns
            ):
                return cached_data
    data = read_jobs()
    # read_jobs already recorded the snapshot on success; record here too so
    # callers that patch JOBS_FILE mid-test still converge on one cache.
    _remember_read_jobs_snapshot(data)
    return data


# Truncation note written by write_discovered_jobs.trim_description / manual add.
_JD_PREVIEW_SUFFIX_RE = re.compile(
    r"\s*(?:…|\.\.\.)\s*\[full text in resumes/[^\]]+\]\s*$",
    re.IGNORECASE,
)
# Common markdown/CommonMark backslash-escapes that look like junk in plain text.
_JD_MD_ESCAPE_RE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|&<>])")
_JD_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class _StripHtmlTags(HTMLParser):
    """Stdlib-only tag stripper (dashboard has no BeautifulSoup dep)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self._parts.append(data)

    def handle_entityref(self, name: str) -> None:
        self._parts.append(html.unescape(f"&{name};"))

    def handle_charref(self, name: str) -> None:
        self._parts.append(html.unescape(f"&#{name};"))

    def get_text(self) -> str:
        return "".join(self._parts)


def _maybe_fix_mojibake(text: str) -> str:
    """If UTF-8 was decoded as Latin-1/cp1252, recover the original UTF-8."""
    if not any(marker in text for marker in ("Ã", "Â", "â", "ð")):
        return text
    bad = lambda s: s.count("Ã") + s.count("Â") + s.count("â") + s.count("\ufffd")
    for enc in ("cp1252", "latin-1"):
        try:
            fixed = text.encode(enc).decode("utf-8")
        except UnicodeError:
            continue
        if bad(fixed) < bad(text):
            return fixed
    return text


def sanitize_job_description_for_display(text: str) -> str:
    """Clean JD text for safe dashboard display (never execute HTML/JS).

    Handles double-encoded entities (&lt;p&gt;…), leftover HTML tags,
    markdown backslash escapes (\\-, \\&), control/NUL bytes, classic
    mojibake, and the jobs.json preview suffix that points at jd_full.txt.
    """
    if not text:
        return ""
    if text.lstrip().startswith("%PDF") or "/Type /Page" in text[:4000]:
        return "[Job description looks like binary/PDF data and cannot be shown as text.]"

    text = _maybe_fix_mojibake(text)
    # Unescape repeatedly for double-encoded Greenhouse-style markup.
    for _ in range(3):
        nxt = html.unescape(text)
        if nxt == text:
            break
        text = nxt

    if "<" in text and ">" in text:
        parser = _StripHtmlTags()
        try:
            parser.feed(text)
            parser.close()
            stripped = parser.get_text()
            if stripped.strip():
                text = stripped
        except Exception:
            text = re.sub(r"<[^>]+>", "", text)

    text = _JD_CONTROL_RE.sub("", text)
    text = _JD_PREVIEW_SUFFIX_RE.sub("", text)
    text = _JD_MD_ESCAPE_RE.sub(r"\1", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def load_raw_job_description(job: dict) -> tuple[str, str]:
    """Prefer resumes/<id>/jd_full.txt; fall back to jobs.json preview field.

    Returns (raw_text, source) where source is jd_full.txt | jobs.json | none.
    """
    job_id = job.get("id") or ""
    full_path = RESUMES_DIR / job_id / "jd_full.txt"
    if job_id and full_path.is_file():
        try:
            return full_path.read_text(encoding="utf-8", errors="replace"), "jd_full.txt"
        except OSError:
            pass
    preview = job.get("job_description") or ""
    if isinstance(preview, str) and preview.strip():
        return preview, "jobs.json"
    return "", "none"


def fetch_job_description_for_api(job_id: str) -> tuple[str | None, str]:
    """Cheap JD payload for GET /api/jobs/<id>/description.

    Prefer ``resumes/<id>/jd_full.txt`` with no jobs.json parse and no ``_lock``.
    Only fall back to reading jobs.json (under ``_lock``) when the file is
    missing — that path is rare and was previously paid on every click
    (~45ms JSON parse of a multi-MB jobs.json).

    Returns ``(text, source)``. ``text is None`` means unknown job id (404).
    Empty string means the job exists but has no JD body.
    """
    if not job_id:
        return None, "none"
    full_path = RESUMES_DIR / job_id / "jd_full.txt"
    if full_path.is_file():
        try:
            return (
                full_path.read_text(encoding="utf-8", errors="replace"),
                "jd_full.txt",
            )
        except OSError:
            pass
    with _lock:
        data = read_jobs()
    job = next((j for j in data.get("jobs", []) if j.get("id") == job_id), None)
    if not job:
        return None, "none"
    preview = job.get("job_description") or ""
    if isinstance(preview, str) and preview.strip():
        return preview, "jobs.json"
    return "", "none"


_JD_PREVIEW_CHARS = 500
_JD_MAX_CHARS = 200_000


def search_jobs_jd_tokens(
    tokens: list[str],
    *,
    jobs: list[dict] | None = None,
    timeout_s: float = 2.5,
    limit: int = 8000,
) -> dict[str, list[str]]:
    """Grep jd_full (preview fallback) for tokens — one pass, timed.

    Returns ``{token: [job_id, ...]}``. Used by GET /api/jobs/search only —
    never called from the slim /api/jobs list path.
    """
    return _search_jobs_jd_tokens_impl(
        tokens,
        jobs=jobs,
        load_jobs=read_jobs,
        load_raw_description=load_raw_job_description,
        timeout_s=timeout_s,
        limit=limit,
    )


def _trim_job_description_preview(full_text: str) -> str:
    """Short jobs.json preview; full text lives in resumes/<id>/jd_full.txt."""
    if len(full_text) <= _JD_PREVIEW_CHARS:
        return full_text
    cut = full_text.rfind(" ", 0, _JD_PREVIEW_CHARS)
    if cut == -1:
        cut = _JD_PREVIEW_CHARS
    return full_text[:cut] + " … [full text in resumes/<id>/jd_full.txt]"


def _validated_job_description(payload: dict) -> str:
    """Accept job_description (preferred) or description from a JD save payload."""
    if not isinstance(payload, dict):
        raise ValueError("job_description is required")
    if "job_description" in payload:
        text = payload.get("job_description")
    elif "description" in payload:
        text = payload.get("description")
    else:
        raise ValueError("job_description is required")
    if not isinstance(text, str):
        raise ValueError("job_description must be a string")
    if len(text) > _JD_MAX_CHARS:
        raise ValueError("job_description is too long")
    return text


def _resolve_work_mode_for_list(
    *,
    title: str,
    location: str,
    description: str,
    fallback: bool = False,
) -> str:
    """Pick remote|hybrid|onsite|unknown for list chips.

    Combined title+location+JD first. If unknown, prefer JD body over a
    conflicting aggregator location (location \"Remote\" vs onsite JD, or
    city location vs ``Location: Remote`` in the body).
    """
    try:
        from discovery_filters import detect_work_mode, detect_work_mode_fallback
    except Exception:
        return "unknown"
    detect = detect_work_mode_fallback if fallback else detect_work_mode
    ok = ("remote", "hybrid", "onsite")
    combined = detect(title=title, location=location, description=description)
    if combined in ok:
        return combined
    if (description or "").strip():
        body = detect(title=title, location="", description=description)
        if body in ok:
            return body
    if (location or "").strip():
        loc_only = detect(title=title, location=location, description="")
        if loc_only in ok:
            return loc_only
    return "unknown"


def apply_list_tag_stamps_from_jd(out: dict, description: str) -> None:
    """Fill missing list-chip stamps from canonical JD (jd_full preferred).

    Mutates the slim payload only — never the jobs.json record. Display
    chips otherwise come from truncated preview stamps or stay empty until
    the client caches jd_full.txt.
    """
    if not (description or "").strip():
        return
    # jd_full often contains markdown escapes (e.g., "5\\+ years"). Reuse the
    # same cleanup as dossier view so list extraction sees canonical text.
    normalized_description = sanitize_job_description_for_display(description)
    if not normalized_description:
        return
    try:
        from discovery_filters import (
            extract_min_required_yoe,
            extract_min_required_yoe_fallback,
            extract_salary,
            extract_salary_fallback,
            stamp_clearance_us_person_tags,
        )
    except Exception:
        return
    title = out.get("title") or ""
    location = out.get("location") or ""
    company = out.get("company") or ""
    url = out.get("apply_url") or out.get("job_url") or ""
    if out.get("salary_min") is None:
        sal = extract_salary(title=title, description=normalized_description)
        if sal:
            out["salary_min"] = sal.get("min")
            if out.get("salary_max") is None:
                out["salary_max"] = sal.get("max")
        elif out.get("salary_min_fallback") is None:
            sal_fb = extract_salary_fallback(
                title=title, description=normalized_description
            )
            if sal_fb:
                out["salary_min_fallback"] = sal_fb.get("min")
                if out.get("salary_max_fallback") is None:
                    out["salary_max_fallback"] = sal_fb.get("max")
    if out.get("min_yoe") is None:
        yoe = extract_min_required_yoe(title=title, description=normalized_description)
        if yoe is not None:
            out["min_yoe"] = yoe
        elif out.get("min_yoe_fallback") is None:
            yoe_fb = extract_min_required_yoe_fallback(
                title=title, description=normalized_description
            )
            if yoe_fb is not None:
                out["min_yoe_fallback"] = yoe_fb
    mode = out.get("work_mode")
    if mode not in ("remote", "hybrid", "onsite"):
        wm = _resolve_work_mode_for_list(
            title=title, location=location, description=normalized_description
        )
        if wm in ("remote", "hybrid", "onsite"):
            out["work_mode"] = wm
        elif out.get("work_mode_fallback") not in ("remote", "hybrid", "onsite"):
            wm_fb = _resolve_work_mode_for_list(
                title=title,
                location=location,
                description=normalized_description,
                fallback=True,
            )
            if wm_fb in ("remote", "hybrid", "onsite"):
                out["work_mode_fallback"] = wm_fb
    tags = stamp_clearance_us_person_tags(
        title=title,
        company=company,
        location=location,
        description=normalized_description,
        url=url,
        job_type=out.get("job_type"),
    )
    # Full JD is chip source of truth (preview often drops ITAR / TS).
    out["clearance"] = bool(tags["clearance"])
    out["us_person"] = bool(tags["us_person"])
    out["staffing_agency"] = bool(tags["staffing_agency"])
    out["c2c"] = bool(tags["c2c"])


def persist_job_description(job: dict, description: str) -> Path:
    """Write jd_full.txt and a jobs.json preview. Local files only — never submits."""
    job_id = str(job.get("id") or "").strip()
    if not job_id or job_id in (".", "..") or "/" in job_id or "\\" in job_id:
        raise ValueError("invalid job id")
    job_dir = RESUMES_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    full_path = job_dir / "jd_full.txt"
    full_path.write_text(description, encoding="utf-8")
    job["job_description"] = _trim_job_description_preview(description)
    # Stamp list chips + incompleteness onto the jobs.json record so
    # /api/jobs never has to re-parse jd_full.txt for every row.
    job["jd_incomplete"] = looks_truncated_jd(description)
    apply_list_tag_stamps_from_jd(job, description)
    # Slim list stamps read jd_full; drop cached /api/jobs body so chips
    # refresh without requiring a jobs.json mtime bump.
    _invalidate_jobs_list_cache()
    return full_path


def _list_tags_need_jd_parse(job: dict) -> bool:
    """Always False on the list hot path (stamp-only contract).

    Legacy rows missing stamp keys are enriched by background backfill /
    persist_job_description — never by GET /api/jobs.
    """
    return False


def slim_job_for_list(job: dict) -> dict:
    """List payloads omit JD bodies — stamp-only, no jd_full I/O.

    Contract: GET /api/jobs never opens resumes/<id>/jd_full.txt and never
    re-parses salary/YOE/work_mode/clearance from JD text. Background
    backfill + persist_job_description stamp jobs.json; detail/search
    paths may still read jd_full.
    """
    return _slim_job_for_list_impl(
        job,
        resolve_resume_file=resolve_job_resume_file,
        conventional_resume_filename=conventional_resume_filename,
        root=ROOT,
    )


def sync_job_resume_on_disk(job: dict) -> bool:
    """Set resume_on_disk True only when resolve_job_resume_file succeeds."""
    disk = resolve_job_resume_file(job)
    if disk is None:
        job["resume_on_disk"] = False
        return False
    job["resume_on_disk"] = True
    try:
        job["resume_path"] = str(disk.relative_to(ROOT))
    except ValueError:
        job["resume_path"] = str(disk)
    return True


_RUNTIME_JOB_SNAPSHOT_MAX = 32


def _remember_runtime_job(job: dict) -> None:
    session_key = job.get("session_key")
    if not session_key:
        job_id = job.get("id")
        if not job_id:
            return
        session_key = f"agent:job-hunter:job-{job_id}"
    if len(_runtime_job_snapshots) >= _RUNTIME_JOB_SNAPSHOT_MAX:
        try:
            _runtime_job_snapshots.pop(next(iter(_runtime_job_snapshots)))
        except StopIteration:
            pass
    _runtime_job_snapshots[session_key] = {
        "id": job.get("id") or session_key.rsplit("job-", 1)[-1],
        "company": job.get("company") or "",
        "title": job.get("title") or "",
        "status": job.get("status") or "",
    }


def jobs_list_response(
    data: dict,
    *,
    fill_hold: bool | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> dict:
    # UI-008: multi-job busy gate needs hold signal without gateway round-trip.
    hold = _fill_hold_browser_active() if fill_hold is None else bool(fill_hold)
    return _jobs_list_response_impl(
        data,
        fill_hold=hold,
        remember_runtime=_remember_runtime_job,
        slim=slim_job_for_list,
        limit=limit,
        offset=offset,
    )


def _invalidate_jobs_list_cache() -> None:
    _invalidate_jobs_list_cache_impl(cache=_jobs_list_cache, lock=_jobs_list_cache_lock)
    with _jobs_snapshot_lock:
        _jobs_snapshot["mtime_ns"] = None
        _jobs_snapshot["data"] = None
        _jobs_snapshot["revision"] = None


def _cached_jobs_list_response(
    *,
    limit: int | None = None,
    offset: int = 0,
    since_rev: int | None = None,
) -> tuple[bytes, str]:
    """Build or reuse the slim /api/jobs body. Never takes ``_lock``.

    Delegates to ``jobs_list`` helpers; holds only ``_jobs_list_cache_lock``
    around cache get/set so JD backfill threads that hold ``_lock`` cannot
    block first paint. Paged callers pass ``limit``/``offset``; unpaged
    full dumps are not retained when they exceed the in-memory cap.
    """
    get_revision = None
    if _jl_use_jobs_db():
        get_revision = lambda: int(_jobs_db_mod.get_revision() or 0)
    return _cached_jobs_list_response_impl(
        jobs_file=jobs_cache_stamp_path(),
        read_jobs=read_jobs,
        fill_hold_active=_fill_hold_browser_active,
        build_response=lambda data, hold: jobs_list_response(
            data, fill_hold=hold, limit=limit, offset=offset
        ),
        cache=_jobs_list_cache,
        lock=_jobs_list_cache_lock,
        get_revision=get_revision,
        limit=limit,
        offset=offset,
        since_rev=since_rev,
    )


def write_jobs(data: dict, *, allow_purge: bool = False) -> None:
    """Write jobs store under exclusive lock with collapse protection.

    Prefer ``locked_jobs_for_write()`` for read-modify-write so discovery
    adds cannot be wiped by a stale snapshot. This helper remains for
    callers that already hold a fresh locked dict; it still refuses empty
    or dramatic collapses unless ``allow_purge=True`` (empty-deleted).
    """
    if _jl_use_jobs_db():
        new_jobs = data.get("jobs") if isinstance(data.get("jobs"), list) else []
        with locked_jobs_for_write(allow_purge=allow_purge) as locked:
            locked["jobs"][:] = new_jobs
        return
    JOBS_LOCK_FILE.touch(exist_ok=True)
    with open(JOBS_LOCK_FILE, "r+") as lockfile:
        flock(lockfile, LOCK_EX)
        try:
            on_disk_n = 0
            if JOBS_FILE.exists():
                try:
                    on_disk_n = jobs_list_count(
                        _parse_jobs_payload(JOBS_FILE.read_text(encoding="utf-8"))
                    )
                except json.JSONDecodeError as e:
                    raise JobsWriteRefused(
                        f"refusing to write over unreadable jobs.json ({e})"
                    ) from e
            refuse_jobs_collapse(
                on_disk_n, jobs_list_count(data), allow_purge=allow_purge
            )
            backup_jobs_file()
            data["revision"] = int(data.get("revision") or 0) + 1
            JOBS_FILE.write_text(
                json.dumps(data, separators=(",", ":")), encoding="utf-8"
            )
            _invalidate_jobs_list_cache()
        finally:
            flock(lockfile, LOCK_UN)


@contextmanager
def locked_jobs_for_write(*, allow_purge: bool = False):
    """Hold EX flock for an entire read-mutate-write (scripts/jobs_lock).

    Mutate the yielded dict in place; it is written on clean exit. Always
    prefer this over ``read_jobs()`` → mutate → ``write_jobs(snapshot)``.
    """
    # Keep jobs_lock paths synced when tests patch dashboard JOBS_FILE.
    _jobs_lock_mod.JOBS_FILE = JOBS_FILE
    _jobs_lock_mod.LOCK_FILE = JOBS_LOCK_FILE
    with _jl_locked_jobs_for_write(allow_purge=allow_purge) as data:
        yield data
    _invalidate_jobs_list_cache()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# Load persisted last-run + incomplete checkpoint once at import
# (after now_iso — hydrate may rewrite checkpoint timestamps).
_load_discovery_last_run()
_hydrate_discovery_resume_banner()


_ORPHAN_STUCK_DETAIL_MARKER = (
    "No running fill/tailor process — in-progress status was orphaned"
)


def _is_orphan_stuck_job(job: dict) -> bool:
    """True when reconcile marked a local pipeline orphan (not agent-blocked)."""
    if (job.get("status") or "") != "stuck":
        return False
    return _ORPHAN_STUCK_DETAIL_MARKER in str(job.get("status_detail") or "")


def submit_job_answer(job_id: str, answer: str) -> bool:
    """Shared by the dashboard's own Send-answer button and the desktop
    answer dialog (see _send_answer_dialog).

    Normal stuck jobs resume the agent turn with the answer. Orphan stuck
    jobs (no live fill/tailor proc after restart/crash) Retry → re-queue
    ``run_tailor_then_fill`` from ``last_start_options``; Skip → Open.

    Returns False if the job doesn't exist."""
    answer_l = (answer or "").strip().lower()
    retry_kwargs: dict | None = None
    session_key: str | None = None
    orphan_skip = False

    with _lock:
        with locked_jobs_for_write() as data:
            job = next((j for j in data["jobs"] if j["id"] == job_id), None)
            if job is None:
                return False
            job.setdefault("qa_log", []).append(
                {"question": job.get("question"), "answer": answer, "ts": now_iso()}
            )
            job["question"] = None
            job["updated_at"] = now_iso()

            if _is_orphan_stuck_job(job):
                if answer_l in ("skip", "cancel"):
                    job["status"] = "discovered"
                    job["status_detail"] = "Open"
                    orphan_skip = True
                elif answer_l == "retry":
                    opts = dict(job.get("last_start_options") or {})
                    test_mode = bool(opts.get("test_mode", True))
                    resume_only = bool(opts.get("resume_only", False))
                    force_partyrock = bool(opts.get("force_partyrock", False))
                    skip_partyrock = bool(opts.get("skip_partyrock", False))
                    fill_options = dict(opts)

                    job_dir = RESUMES_DIR / job_id
                    tex_path = job_dir / "resume.tex"
                    pdf_path = job_dir / "resume.pdf"
                    if tex_path.is_file() and not pdf_path.is_file():
                        force_partyrock = False
                        skip_partyrock = False
                        fill_options["compile_only"] = True

                    prior_restore = _dummy_restore_status("discovered")
                    fill_run_gen = _bump_job_fill_gen_locked(job)

                    if fill_options.get("compile_only"):
                        job["status"] = "tailoring"
                        job["status_detail"] = (
                            f"{_fill_mode_prefix(test_mode)} Orphan retry — "
                            "compiling resume.tex (PartyRock skipped)."
                        )
                    elif skip_partyrock:
                        job["status"] = "navigating"
                        job["status_detail"] = (
                            f"{_fill_mode_prefix(test_mode)} Orphan retry — "
                            "PartyRock skipped; resuming pipeline."
                        )
                    else:
                        job["status"] = "tailoring"
                        job["status_detail"] = (
                            "Orphan retry — generate resume only (no fill)."
                            if resume_only
                            else "Orphan retry — resuming tailor/fill pipeline."
                        )

                    retry_kwargs = {
                        "test_mode": test_mode,
                        "skip_partyrock": skip_partyrock,
                        "force_partyrock": force_partyrock,
                        "restore_status": prior_restore,
                        "fill_options": fill_options,
                        "fill_run_gen": fill_run_gen,
                        "resume_only": resume_only,
                    }
                else:
                    job["status"] = "resuming"
                    session_key = job.get("session_key")
            else:
                job["status"] = "resuming"
                session_key = job.get("session_key")

    if orphan_skip:
        return True
    if retry_kwargs is not None:
        clear_fill_activity(job_id)
        append_fill_activity(
            job_id,
            event="start",
            detail="Orphan retry — re-queued tailor/fill pipeline.",
            persist=True,
        )
        threading.Thread(
            target=run_tailor_then_fill,
            args=(job_id,),
            kwargs=retry_kwargs,
            daemon=True,
        ).start()
        return True
    if session_key:
        threading.Thread(
            target=run_agent_message,
            args=(session_key, answer),
            daemon=True,
        ).start()
    return True


def _ensure_job_hunter_ask_off() -> None:
    """Keep job-hunter on ask=off so its exec flow never hangs on an
    unattended approval prompt. Backed by the local approvals store
    (``approvals_store``) — no ``openclaw approvals`` involvement."""
    try:
        approvals_store.ensure_ask_off("job-hunter", path=EXEC_APPROVALS_FILE)
    except Exception as e:
        print(f"warn: could not repair exec-approvals ask field: {e}")


TIMING_LOG = ROOT / "logs" / "timing.log"


def _log_timing(step: str, duration_s: float, detail: str = "") -> None:
    """One line per pipeline step in a single shared file - the point isn't
    any one step's number, it's being able to scan a whole run's timeline
    at a glance and see which step actually ate the time, instead of
    reconstructing it after the fact from scattered per-step logs."""
    ROOT.joinpath("logs").mkdir(exist_ok=True)
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] {step}: {duration_s:.1f}s"
    if detail:
        line += f" ({detail})"
    with open(TIMING_LOG, "a") as f:
        f.write(line + "\n")


def _cleanup_old_inbound_resumes() -> None:
    """~/.openclaw/media/inbound only exists so the browser tool's
    file-upload has a path it's allowed to read from - once a resume's
    been uploaded during its fill turn, that copy has no further purpose
    (the permanent, user-facing copy lives in resumes/by_company/, linked
    from the Excel tracker, and is never touched here). Left alone these
    would just accumulate forever, so sweep anything past a week old
    whenever a new one is about to be added."""
    if not INBOUND_MEDIA_DIR.exists():
        return
    cutoff = time.time() - INBOUND_RESUME_MAX_AGE_S
    for f in INBOUND_MEDIA_DIR.glob("*.pdf"):
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
        except OSError:
            pass


def _try_extract_manual_job_details(job_id: str, url: str) -> None:
    """Best-effort: try to scrape company/title/location/description
    programmatically right away (see scripts/extract_job_posting.py),
    instead of leaving a manually-added job blank until the agent's own
    turn eventually visits the page at Start time. Runs in its own thread
    so a slow or hanging fetch never blocks the dashboard's response to
    the Add click. If nothing usable comes back (an unreachable platform
    like Workday/iCIMS/LinkedIn, a JS-heavy page, a network hiccup), the
    job is left exactly as _handle_add_job created it - the agent's own
    Start-time fallback (run_tailor_then_fill's manually-added-job
    branch) still applies unchanged."""
    try:
        proc = subprocess.run(
            [PYTHON_BIN, "-u", str(ROOT / "scripts" / "extract_job_posting.py"), url],
            capture_output=True, text=True, timeout=30,
        )
    except subprocess.TimeoutExpired:
        return
    if proc.returncode != 0:
        return
    try:
        result = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return

    description = (result.get("description") or "").strip()
    if not description:
        return  # nothing worth saving - leave the job for the agent to fetch at Start time

    job_dir = RESUMES_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "jd_full.txt").write_text(description)
    # Matches write_discovered_jobs.py's own trim_description reasoning -
    # jobs.json only ever needs a short preview; the full text lives in
    # jd_full.txt, which run_tailor_then_fill already prefers when present.
    preview = description if len(description) <= 500 else (
        description[:description.rfind(" ", 0, 500)] + " … [full text in resumes/<id>/jd_full.txt]")

    with _lock:
        with locked_jobs_for_write() as data:
            job = next((j for j in data["jobs"] if j["id"] == job_id), None)
            if job is None:
                return
            if result.get("company"):
                job["company"] = result["company"].strip()
                stamp_company_key(job)
            if result.get("title"):
                job["title"] = result["title"].strip()
            if result.get("location"):
                job["location"] = result["location"].strip()
            job["job_description"] = preview
            title = job.get("title") or ""
            location = job.get("location") or ""
            try:
                from discovery_filters import (
                    detect_work_mode,
                    detect_work_mode_fallback,
                    extract_salary,
                    extract_salary_fallback,
                    region_for_job,
                )

                work_mode = detect_work_mode(
                    title=title, location=location, description=description
                )
                wm_fb = detect_work_mode_fallback(
                    title=title, location=location, description=description
                )
                sal = extract_salary(title=title, description=description)
                sal_fb = extract_salary_fallback(title=title, description=description)
                job["region"] = region_for_job(
                    title=title, location=location, description=description
                )
                job["work_mode"] = work_mode
                job["work_mode_fallback"] = (
                    wm_fb if work_mode == "unknown" and wm_fb != "unknown" else None
                )
                job["salary_min"] = (sal or {}).get("min")
                job["salary_max"] = (sal or {}).get("max")
                job["salary_min_fallback"] = (sal_fb or {}).get("min")
                job["salary_max_fallback"] = (sal_fb or {}).get("max")
            except Exception as e:
                print(f"warn: tag stamp failed for manual job {job_id}: {e}")
            try:
                from multi_opening import detect_multi_opening

                job["multi_opening"] = detect_multi_opening(
                    title=job.get("title") or "",
                    description=description,
                )
            except Exception as e:
                print(f"warn: multi_opening detect failed for manual job {job_id}: {e}")
            # Prefer company/ATS apply_url from extract; keep pasted aggregator as
            # job_url / source_url. On failure to resolve, leave aggregator apply.
            try:
                from apply_urls import enrich_listing_urls, is_aggregator_url, prefer_apply_url

                enriched = enrich_listing_urls({
                    "job_url": url,
                    "apply_url": result.get("apply_url") or url,
                    "description": description,
                    "alternate_urls": job.get("alternate_urls") or [],
                })
                best = prefer_apply_url(job.get("apply_url"), enriched.get("apply_url"), result.get("apply_url"))
                if best:
                    if is_aggregator_url(url) and not is_aggregator_url(best):
                        job["source_url"] = job.get("source_url") or url
                        job["job_url"] = url
                    job["apply_url"] = best
                if enriched.get("alternate_urls"):
                    job["alternate_urls"] = enriched["alternate_urls"]
            except Exception as e:
                print(f"warn: apply_url enrich failed for manual job {job_id}: {e}")
            job["status_detail"] = "Added manually via dashboard - details fetched automatically."
            job["updated_at"] = now_iso()


_TIMELINE_MAX = 200


def _activity_clock() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _timeline_clock_from_iso(iso_s: str | None) -> str:
    """HH:MM:SS for dossier rail; empty if unparseable (never invent a clock)."""
    if not iso_s:
        return ""
    try:
        dt = datetime.fromisoformat(str(iso_s).replace("Z", "+00:00"))
        return dt.astimezone().strftime("%H:%M:%S")
    except Exception:
        s = str(iso_s)
        return s[11:19] if len(s) >= 19 and s[10:11] == "T" else ""


def _timeline_entry(
    *,
    event: str,
    detail: str = "",
    at: str | None = None,
    time_s: str | None = None,
    reconstructed: bool = False,
) -> dict:
    at_iso = at or now_iso()
    entry = {
        "at": at_iso,
        "time": time_s or _timeline_clock_from_iso(at_iso) or _activity_clock(),
        "event": (event or "event")[:48],
        "detail": (detail or "")[:500],
    }
    if reconstructed:
        entry["reconstructed"] = True
    return entry


def _append_timeline_locked(job: dict, entry: dict) -> None:
    """Append a durable timeline event. Caller must hold _lock."""
    tl = job.setdefault("timeline", [])
    if not isinstance(tl, list):
        tl = []
        job["timeline"] = tl
    # Skip exact consecutive duplicates (status+milestone double-fire).
    if tl:
        prev = tl[-1]
        if (
            prev.get("event") == entry.get("event")
            and (prev.get("detail") or "") == (entry.get("detail") or "")
        ):
            return
    tl.append(entry)
    if len(tl) > _TIMELINE_MAX:
        del tl[: len(tl) - _TIMELINE_MAX]


def append_job_timeline(
    job_id: str,
    *,
    event: str,
    detail: str = "",
    at: str | None = None,
    time_s: str | None = None,
) -> None:
    """Persist one lifecycle event onto jobs.json timeline."""
    entry = _timeline_entry(
        event=event, detail=detail, at=at, time_s=time_s
    )
    with _lock:
        with locked_jobs_for_write() as data:
            job = next((j for j in data["jobs"] if j["id"] == job_id), None)
            if job is None:
                return
            _append_timeline_locked(job, entry)


def synthesize_job_timeline(job: dict) -> list[dict]:
    """Honest lifecycle reconstruction when no persisted timeline exists.

    Uses real timestamps from the job record only. Intermediate steps without
    stored times are labeled reconstructed and do not invent clocks.
    """
    events: list[dict] = []
    created = job.get("created_at") or ""
    updated = job.get("updated_at") or ""
    status = (job.get("status") or "").strip()
    detail = (job.get("status_detail") or "").strip()
    source = (job.get("source") or "").strip()
    resume = (job.get("resume_path") or "").strip()

    def add(at: str, event: str, det: str) -> None:
        if not event:
            return
        events.append(
            _timeline_entry(
                event=event,
                detail=det,
                at=at or None,
                time_s=_timeline_clock_from_iso(at) or "—",
                reconstructed=True,
            )
        )

    if created:
        if source == "manual":
            add(created, "added", "Added manually via dashboard.")
        else:
            src_bit = f" via {source}" if source else ""
            add(created, "discovered", f"Discovered{src_bit}.")

    # Resume on file without a dedicated timestamp — do not fake a clock.
    if resume and status in (
        "ready_for_review",
        "applied",
        "filling",
        "navigating",
        "tailoring",
        "stuck",
        "blocked_captcha",
    ):
        events.append(
            {
                "at": "",
                "time": "—",
                "event": "resume",
                "detail": (
                    "Resume on file (reconstructed — exact ready/fill "
                    "start time was not stored)."
                ),
                "reconstructed": True,
            }
        )

    # Terminal / current status at updated_at when it differs from discovered.
    if status and status not in ("discovered",) and updated:
        label = status
        det = detail
        if status == "ready_for_review":
            label = "ready_for_review"
            det = detail or "Ready for review (never submitted)."
        elif status == "applied":
            label = "applied"
            det = detail or "Marked as applied."
        elif not det:
            det = f"Status → {status}"
        if not (
            len(events) == 1
            and events[0].get("event") == status
            and (events[0].get("detail") or "") == det
        ):
            add(updated, label, det)
    elif detail and updated and status == "discovered":
        if events:
            events[0]["detail"] = detail
        else:
            add(updated, "discovered", detail)

    return events


def _job_is_holding_for_review(job: dict | None, *, job_id: str | None = None) -> bool:
    """True when headed hold is active (Ready or hold detail/activity).

    Hold stdout updates status_detail / activity event=hold while status often
    stays ``filling`` until an honest Ready report — the fill deadline must
    suspend in that window too (DASH-001).
    """
    if not isinstance(job, dict):
        return False
    if job.get("status") in FILL_ABORT_STATUSES:
        return False
    if job.get("status") == "ready_for_review":
        return True
    detail = (job.get("status_detail") or "").lower()
    if (
        "browser held open" in detail
        or "held open for review" in detail
        or "hold_review" in detail
        or detail.startswith("keeping browser open")
    ):
        return True
    jid = job_id or job.get("id")
    if jid:
        for ev in reversed(get_fill_activity(str(jid), tail=40) or []):
            if not isinstance(ev, dict):
                continue
            if (ev.get("event") or "") in ("hold", "hold_review"):
                return True
    return False


def _job_is_fill_paused(job: dict | None, *, job_id: str | None = None) -> bool:
    """True when in-page Pause is engaged — must NOT kill the fill CfT.

    Dashboard fill deadline previously only suspended on hold/Ready, so a long
    Pause + manual edit could hit DUMMY_FILL_PLAYWRIGHT_TIMEOUT_S and kill
    Chrome behind the human.
    """
    if not isinstance(job, dict):
        job = {}
    if job.get("status") in FILL_ABORT_STATUSES:
        return False
    detail = (job.get("status_detail") or "").lower()
    if (
        "fill paused" in detail
        or "paused between actions" in detail
        or "fill_pause" in detail
    ):
        return True
    jid = job_id or job.get("id")
    if not jid:
        return False
    for ev in reversed(get_fill_activity(str(jid), tail=40) or []):
        if not isinstance(ev, dict):
            continue
        event = (ev.get("event") or "").lower()
        det = (ev.get("detail") or "").lower()
        if event in ("fill_pause", "pause"):
            # Continue / resume lines clear pause suspension
            if "continu" in det or "resum" in det:
                return False
            return True
        if event == "notice" and "fill paused" in det:
            return True
        if event in ("hold", "hold_review", "run_end", "error"):
            break
    return False


def _job_fill_browser_must_stay_open(
    job: dict | None, *, job_id: str | None = None
) -> bool:
    """Hold/Ready OR Pause — suspend fill kill deadline; never auto-close CfT."""
    return _job_is_holding_for_review(job, job_id=job_id) or _job_is_fill_paused(
        job, job_id=job_id
    )


def _job_fill_hard_aborted(job_id: str) -> bool:
    """True on terminal abort statuses (cancel/delete/applied). Ignores stale fill_gen.

    Subprocess cooperative-abort uses this so a stale-gen race cannot kill
    PartyRock mid-gather after LaTeX is visible but before resume.tex is
    written. Cancel/Delete/Mark-applied still kill via explicit proc teardown
    and/or terminal status; handoff checkpoints use full ``_job_fill_aborted``.
    """
    with _lock:
        data = read_jobs_cached()
        job = next((j for j in data.get("jobs") or [] if j.get("id") == job_id), None)
        if job is None:
            return True
        return job.get("status") in FILL_ABORT_STATUSES


def _job_fill_aborted(job_id: str) -> bool:
    """True if the job was cancelled/skipped/deleted/applied (or missing)."""
    if _fill_run_stale(job_id):
        return True
    return _job_fill_hard_aborted(job_id)


def _fill_abort_reason(job_id: str) -> str | None:
    """Human-readable abort cause for Live Activity / logs (None if still active)."""
    if _fill_run_stale(job_id):
        ctx = _fill_run_ctx.get()
        run_gen = ctx[1] if ctx and ctx[0] == job_id else "?"
        live_gen = _job_fill_gen(job_id)
        return f"fill_gen stale (run={run_gen}, live={live_gen})"
    with _lock:
        data = read_jobs()
        job = next((j for j in data.get("jobs") or [] if j.get("id") == job_id), None)
        if job is None:
            return "job missing from jobs.json"
        st = job.get("status")
        if st in FILL_ABORT_STATUSES:
            return f"status={st}"
    return None


def _pipeline_stop_if_aborted(job_id: str, stage: str) -> bool:
    """Log and return True when the pipeline must stop before the next handoff."""
    reason = _fill_abort_reason(job_id)
    if not reason:
        return False
    detail = (
        f"Pipeline stopped after {stage}: {reason}. "
        "Cancel and Retry if this was unexpected."
    )
    append_fill_activity(job_id, event="abort", detail=detail, persist=True)
    print(f"[fill] {job_id} handoff abort at {stage}: {reason}")
    # Stale gen: a newer Start owns the job. Exit silently — never demote the
    # newer run's in-progress status to stuck.
    return True


def _patch_job(job_id: str, **fields) -> None:
    """Update selected fields on a job and bump updated_at.

    Refuses to overwrite FILL_ABORT_STATUSES via status=… so Cancel / Delete /
    Mark-as-applied / Skip win over a still-running Start/fill daemon.
    Holds EX flock for the full read-mutate-write.
    """
    if _fill_run_stale(job_id):
        return
    close_pr = False
    with _lock:
        with locked_jobs_for_write() as data:
            job = next((j for j in data["jobs"] if j["id"] == job_id), None)
            if job is None:
                return
            old_status = job.get("status")
            if old_status in FILL_ABORT_STATUSES:
                if "status" in fields and fields.get("status") != old_status:
                    # Pipeline / fill-end must never undelete or un-cancel.
                    return
                if "status" not in fields and fields:
                    # Hold/pause stdout must not clobber applied/cancelled detail.
                    return
            job.update(fields)
            if "resume_path" in fields:
                if fields.get("resume_path"):
                    sync_job_resume_on_disk(job)
                else:
                    job["resume_on_disk"] = False
            _remember_runtime_job(job)
            job["updated_at"] = now_iso()
            new_status = job.get("status")
            # Leaving Ready re-arms the spoken announcement, so a genuinely new
            # ready_for_review event announces again (once) on the next run.
            if (
                "status" in fields
                and new_status != "ready_for_review"
                and job.get("ready_announced")
            ):
                job.pop("ready_announced", None)
            if (
                "status" in fields
                and new_status
                and new_status != old_status
            ):
                det = (
                    fields.get("status_detail")
                    if fields.get("status_detail") is not None
                    else job.get("status_detail")
                ) or f"Status → {new_status}"
                _append_timeline_locked(
                    job,
                    _timeline_entry(
                        event=str(new_status),
                        detail=str(det)[:500],
                        at=job["updated_at"],
                    ),
                )
            close_pr = new_status == "stuck"
    if close_pr:
        try:
            close_job_partyrock_tab(job_id, RESUMES_DIR / job_id)
        except Exception as e:
            print(f"warn: PartyRock tab close on stuck for {job_id}: {e}")


def clear_fill_activity(job_id: str) -> None:
    with _fill_activity_lock:
        _fill_activity[job_id] = []


def append_fill_activity(
    job_id: str,
    *,
    event: str,
    detail: str = "",
    time_s: str | None = None,
    persist: bool = False,
) -> None:
    """Append one human-readable fill event for the dashboard Live activity feed.

    When persist=True, also write to jobs.json ``timeline`` so Ready/Applied
    dossiers survive server restarts. Noisy fill-step lines stay memory-only.
    """
    entry = {
        "time": time_s or _activity_clock(),
        "event": (event or "fill")[:48],
        "detail": (detail or "")[:500],
        "at": now_iso(),
    }
    with _fill_activity_lock:
        buf = _fill_activity.setdefault(job_id, [])
        buf.append({k: entry[k] for k in ("time", "event", "detail")})
        if len(buf) > _FILL_ACTIVITY_MAX:
            del buf[: len(buf) - _FILL_ACTIVITY_MAX]
    if persist:
        append_job_timeline(
            job_id,
            event=entry["event"],
            detail=entry["detail"],
            at=entry["at"],
            time_s=entry["time"],
        )


def get_fill_activity(job_id: str, tail: int = 200) -> list[dict]:
    with _fill_activity_lock:
        buf = list(_fill_activity.get(job_id) or [])
    if tail > 0:
        return buf[-tail:]
    return buf


_FILL_STEP_LINE_RE = re.compile(
    r"^\[fill-step\s+(?P<n>\d+)\]\s*(?P<body>.*)$", re.IGNORECASE
)
_FILL_TAG_LINE_RE = re.compile(
    r"^\[(?P<tag>[a-zA-Z][a-zA-Z0-9_-]{0,31})\]\s*(?P<body>.*)$"
)
# Keep readable; skip pure JSON dumps that blow up the feed.
_SKIP_FILL_LINE_PREFIXES = (
    "{",
    "║",
    "╔",
    "╚",
)


def _classify_fill_stdout_line(line: str) -> tuple[str, str] | None:
    """Map a child stdout line → (event, detail) for the activity feed.

    Returns None to skip the line (noise / raw JSON).
    """
    raw = (line or "").rstrip("\n\r")
    s = raw.strip()
    if not s:
        return None
    # Banner / separator / huge JSON noise
    if s.startswith("--- prompt"):
        return None
    if s.startswith(_SKIP_FILL_LINE_PREFIXES) and not s.startswith("[fill-step"):
        return None
    if s.startswith("[") and not s.startswith("[fill-step") and not _FILL_TAG_LINE_RE.match(s):
        # JSON array dump, not a [tag] line
        if len(s) > 120:
            return None
    if len(s) > 400 and (s.startswith("{") or (s.startswith("[") and s[1:2] in '"{[')):
        return None

    m = _FILL_STEP_LINE_RE.match(s)
    if m:
        body = (m.group("body") or "").strip()
        # Prefer action token as event when present: "HH:MM:SS action | …"
        action = "step"
        detail = body
        parts = body.split(None, 2)
        if len(parts) >= 2 and re.match(r"^\d{2}:\d{2}:\d{2}$", parts[0]):
            # drop embedded clock; keep action + rest
            rest = body[len(parts[0]) :].strip()
            ap = rest.split(None, 1)
            if ap:
                action = ap[0][:40]
                detail = rest
        elif parts:
            action = parts[0][:40]
        return action or "fill-step", detail[:500] or f"step {m.group('n')}"

    if s.startswith("***"):
        body = s.strip("* ").strip()
        if "CAPTCHA" in body.upper() or "captcha" in body.lower():
            return "captcha", body[:500]
        if "FILL PAUSED" in body.upper() or "fill paused" in body.lower():
            return "fill_pause", body[:500]
        return "notice", body[:500]

    m2 = _FILL_TAG_LINE_RE.match(s)
    if m2:
        tag = (m2.group("tag") or "fill").lower()
        body = (m2.group("body") or "").strip()
        # Normalize common tags to short event keys the UI already styles
        alias = {
            "chromium": "browser",
            "browser": "browser",
            "captcha": "captcha",
            "hold": "hold",
            "flash": "flash",
            "identity": "identity",
            "cookie": "cookie",
            "entry": "entry",
            "wait": "wait",
            "fill-pause": "fill_pause",
            "fill_pause": "fill_pause",
        }.get(tag, tag)
        return alias, (body or s)[:500]

    # Untagged but useful progress lines
    low = s.lower()
    if "fill paused" in low or low.startswith("[fill-pause]"):
        return "fill_pause", s[:500]
    if "captcha" in low:
        return "captcha", s[:500]
    if "never submit" in low or "never_submit" in low:
        return "safety", s[:500]
    if s.startswith("LIVE FILL") or "fill-step" in low:
        return "fill", s[:500]
    # Skip very long untagged noise (stack traces mid-line etc. still pass if short)
    if len(s) > 280:
        return "log", s[:280] + "…"
    return "log", s[:500]


def _report_allows_ready(rep: dict) -> bool:
    """True only when report claims Ready and honesty preconditions pass.

    Hold alone must never promote — auth_wall / FAIL / incomplete block Ready.
    """
    if not isinstance(rep, dict):
        return False
    if not rep.get("ready_for_review"):
        return False
    try:
        from page_progress import can_claim_ready

        return bool(can_claim_ready(rep))
    except Exception:
        # Fail closed for clear blockers when page_progress import fails.
        if rep.get("verdict") == "FAIL":
            return False
        blocker = str(rep.get("blocker") or "").strip()
        if blocker in (
            "auth_wall",
            "page_incomplete",
            "validation_errors",
            "captcha",
            "akamai",
            "cloudflare",
            "email_verify",
            "self_id_incomplete",
            "multipage_incomplete",
            "ashby_spam_flagged",
        ):
            return False
        return bool(rep.get("ready_for_review"))


def ingest_fill_stdout_line(job_id: str, line: str) -> None:
    classified = _classify_fill_stdout_line(line)
    if not classified:
        return
    event, detail = classified
    append_fill_activity(job_id, event=event, detail=detail)
    # Hold-for-review: note browser held, but do NOT promote to Ready solely
    # because hold started — Ready requires an honest fill report.
    low = (detail or "").lower()
    if event in ("hold", "hold_review") or "hold_review" in low or (
        event == "hold" or low.startswith("keeping browser open")
    ):
        with _lock:
            with locked_jobs_for_write() as data:
                job = next((j for j in data.get("jobs") or [] if j.get("id") == job_id), None)
                if job is None:
                    return
                # UI-027 / DASH2-014: honor full FILL_ABORT_STATUSES (not a subset).
                if job.get("status") in FILL_ABORT_STATUSES:
                    return
                # Already Ready (from honest report) — keep; else only update detail.
                if job.get("status") == "ready_for_review":
                    job["status_detail"] = (
                        "Ready for review — browser held open (never submitted). "
                        "Mark as applied after you submit on the employer site, "
                        "or close the browser when done reviewing."
                    )
                    job["updated_at"] = now_iso()
                    return
                job["status_detail"] = (
                    "Browser held open for review (never submitted) — "
                    "waiting for honest Ready signal from fill report."
                )
                job["updated_at"] = now_iso()
        return
    # Pause engaged: surface in status_detail so kill-deadline suspends.
    if event == "fill_pause" and (
        "fill paused" in low or "paused between" in low or "paus" in low
    ):
        if "continu" in low or "resum" in low:
            return
        with _lock:
            with locked_jobs_for_write() as data:
                job = next((j for j in data.get("jobs") or [] if j.get("id") == job_id), None)
                if job is None or job.get("status") in FILL_ABORT_STATUSES:
                    return
                if job.get("status") == "ready_for_review":
                    return
                job["status_detail"] = (
                    "Fill paused — browser stays open until you Continue fill "
                    "or close the window (never auto-closes while paused)."
                )
                job["updated_at"] = now_iso()


def _classify_pipeline_stdout_line(line: str) -> tuple[str, str] | None:
    """Map tailor/compile/fit stdout → human milestones for Live activity."""
    raw = (line or "").rstrip("\n\r")
    s = raw.strip()
    if not s:
        return None
    # Drop leading [HH:MM:SS] from tailor_resume.py log()
    s_body = re.sub(r"^\[\d{2}:\d{2}:\d{2}\]\s*", "", s).strip()
    low = s_body.lower()
    if "partyrock mode=" in low or (low.startswith("opening") and "partyrock" in low):
        return "partyrock", s_body[:500]
    if "submitted jd" in low:
        return "partyrock", "Pasted job description into PartyRock"
    if "waiting for partyrock" in low:
        return "wait", "Waiting on resume from PartyRock…"
    if "wrote tailored resume" in low:
        return "partyrock", "Collected resume from PartyRock"
    # Poll spam — milestones already cover waiting; skip unless final write
    if low.startswith("poll "):
        return None
    if "note:" in low and "page" in low:
        return "pdf", s_body[:500]
    # Fall through to generic fill classifier for [fill-step] / tags
    return _classify_fill_stdout_line(s)


def ingest_pipeline_stdout_line(job_id: str, line: str) -> None:
    classified = _classify_pipeline_stdout_line(line)
    if not classified:
        return
    event, detail = classified
    append_fill_activity(job_id, event=event, detail=detail)


def pipeline_milestone(
    job_id: str,
    *,
    event: str,
    detail: str,
    status: str | None = None,
    status_detail: str | None = None,
) -> None:
    """Emit a human milestone into Live activity (+ durable timeline + optional patch).

    No-ops all job patches when cancelled/skipped/deleted/applied (DASH2-018)
    so a Cancel mid-PartyRock cannot be overwritten by compile/fit milestones
    (status_detail-only patches used to clobber aborted jobs).
    """
    if _job_fill_aborted(job_id):
        append_fill_activity(
            job_id,
            event="abort",
            detail=f"Skipped milestone ({event}): run already aborted.",
            persist=False,
        )
        return
    append_fill_activity(job_id, event=event, detail=detail, persist=True)
    patch: dict = {}
    if status is not None:
        patch["status"] = status
    if status_detail is not None:
        patch["status_detail"] = status_detail
    elif detail:
        patch["status_detail"] = detail
    if patch:
        _patch_job(job_id, **patch)


def get_job_activity(job: dict, tail: int = 200) -> list[dict]:
    """Dossier timeline: live fill while running, else persisted/synthesized lifecycle.

    Does **not** fall back to OpenClaw ``sessions tail`` — that mixed agent
    session.trace events into the job timeline and flickered with the empty
    status_detail synthesis on Applied jobs whenever the CLI returned
    intermittently empty results.
    """
    job_id = job.get("id") or ""
    status = (job.get("status") or "").strip()
    live = get_fill_activity(job_id, tail=tail) if job_id else []
    persisted = list(job.get("timeline") or []) if isinstance(job.get("timeline"), list) else []

    # Live stream while a run is in progress (or browser held at Ready).
    if live and status in IN_PROGRESS_STATUSES | {"ready_for_review"}:
        return live[-tail:] if tail > 0 else live

    if persisted:
        return persisted[-tail:] if tail > 0 else persisted

    synth = synthesize_job_timeline(job)
    if synth:
        return synth[-tail:] if tail > 0 else synth

    # Last resort: in-memory buffer (e.g. mid-run race before status flips).
    if live:
        return live[-tail:] if tail > 0 else live
    return []


def _run_fill_subprocess_streaming(
    cmd: list[str],
    *,
    job_id: str,
    session_key: str,
    log_path: Path,
    env: dict,
    timeout_s: int,
    preserve_activity: bool = False,
) -> tuple[int, bool]:
    """Run fast fill with line-buffered stdout teed to log + live activity.

    Returns (exit_code, timed_out).

    preserve_activity=True keeps prior Start/tailor milestones in the feed
    (default False clears so a standalone Fast fill starts clean).

    Once hold_review / ready_for_review / fill Pause begins, the fill deadline
    is suspended so an indefinite browser hold or human Pause is not killed.
    """
    if not preserve_activity:
        clear_fill_activity(job_id)
    # Short launch blurb — avoid dumping full -c scripts into the feed
    launch_bits = []
    for c in cmd:
        if c in ("-u", "-c") or (len(c) > 80 and "\n" in c):
            continue
        launch_bits.append(Path(c).name if "/" in c else c)
        if len(launch_bits) >= 4:
            break
    append_fill_activity(
        job_id,
        event="fill",
        detail=f"Launching {' '.join(launch_bits) or 'fast_fill'}…",
    )
    timed_out = False
    exit_code = -1
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "w", encoding="utf-8") as log_file:
        proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
            text=True,
            bufsize=1,
            start_new_session=True,  # own pgid → shutdown can kill Chrome-for-Testing tree
        )
        with _running_procs_lock:
            _running_procs[session_key] = proc

        def _reader() -> None:
            assert proc.stdout is not None
            try:
                for line in proc.stdout:
                    try:
                        log_file.write(line)
                        log_file.flush()
                    except Exception:
                        pass
                    try:
                        ingest_fill_stdout_line(job_id, line)
                    except Exception:
                        pass
            except Exception as e:
                append_fill_activity(
                    job_id, event="error", detail=f"stdout reader: {e}"[:200]
                )

        reader = threading.Thread(target=_reader, daemon=True, name=f"fill-log-{job_id}")
        reader.start()
        deadline = time.monotonic() + max(1, int(timeout_s))
        try:
            while True:
                if _job_fill_hard_aborted(job_id):
                    append_fill_activity(
                        job_id,
                        event="abort",
                        detail="Fill subprocess stopped (job cancelled/applied/deleted).",
                    )
                    try:
                        proc.kill()
                    except Exception:
                        pass
                    try:
                        exit_code = proc.wait(timeout=10)
                    except Exception:
                        exit_code = FILL_ABORT_EXIT
                    break
                remaining = deadline - time.monotonic()
                # Suspend kill-deadline once hold, Ready, OR Pause (indefinite review).
                with _lock:
                    data = read_jobs_cached()
                    job = next(
                        (j for j in data.get("jobs") or [] if j.get("id") == job_id),
                        None,
                    )
                staying_open = _job_fill_browser_must_stay_open(job, job_id=job_id)
                if staying_open:
                    remaining = max(remaining, float(DUMMY_FILL_HOLD_GRACE_S))
                    deadline = time.monotonic() + remaining
                try:
                    exit_code = proc.wait(timeout=min(1.0, max(0.1, remaining)))
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() >= deadline and not staying_open:
                        timed_out = True
                        append_fill_activity(
                            job_id,
                            event="error",
                            detail=f"Timed out after {timeout_s}s — killing (never submitted).",
                        )
                        proc.kill()
                        try:
                            exit_code = proc.wait(timeout=10)
                        except Exception:
                            exit_code = -1
                        break
        finally:
            with _running_procs_lock:
                _running_procs.pop(session_key, None)
            reader.join(timeout=5)
            # Drain any last bytes if reader exited early
            if proc.stdout and not proc.stdout.closed:
                try:
                    proc.stdout.close()
                except Exception:
                    pass

    append_fill_activity(
        job_id,
        event="run_end",
        detail=(
            f"Process exited {exit_code}"
            + (" (timed out)" if timed_out else "")
            + ". Never submitted."
        ),
    )
    return exit_code, timed_out


def _dummy_fill_flash_requested(payload: dict | None = None, query: dict | None = None) -> bool:
    """Flash leftovers for dashboard fills (dummy AND real).

    Default ON for both Test Mode and real-profile Start/Fast fill — leftovers
    (salary/clearance/essays) are what made dummy quality feel complete.
    Disable via JSON ``{"flash_leftovers": false}``, query ``?flash=0``, or env
    ``FASTFILL_FLASH_LEFTOVERS=0``. Never-submit still applies either way.
    """
    payload = payload or {}
    query = query or {}
    if "flash_leftovers" in payload:
        raw = payload.get("flash_leftovers")
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() not in ("0", "false", "no", "off")
    for key in ("flash", "flash_leftovers"):
        vals = query.get(key) or []
        if not vals:
            continue
        raw = str(vals[0]).strip().lower()
        if raw in ("0", "false", "no", "off"):
            return False
        if raw in ("1", "true", "yes", "on"):
            return True
    env = (os.environ.get("FASTFILL_FLASH_LEFTOVERS") or "").strip().lower()
    if env in ("0", "false", "no", "off"):
        return False
    if env in ("1", "true", "yes", "on"):
        return True
    return True  # dashboard default ON (dummy + real)


def _dummy_fill_headed_requested(payload: dict | None = None, query: dict | None = None) -> bool:
    """Headed Chromium is optional — default headless for dashboard background runs.

    Enable via JSON body ``{"headed": true}``, query ``?headed=1``, or env
    ``FASTFILL_HEADED=1``.
    """
    payload = payload or {}
    query = query or {}
    if payload.get("headed") in (True, 1, "1", "true", "yes"):
        return True
    for key in ("headed", "headless"):
        vals = query.get(key) or []
        if not vals:
            continue
        raw = str(vals[0]).strip().lower()
        if key == "headed" and raw in ("1", "true", "yes", "on"):
            return True
        if key == "headless" and raw in ("0", "false", "no", "off"):
            return True
    env = (os.environ.get("FASTFILL_HEADED") or "").strip().lower()
    return env in ("1", "true", "yes", "on")


def _dummy_restore_status(status: str | None) -> str:
    """Status to restore after a dummy fill finishes (never leave stuck on filling)."""
    if status in (
        "discovered",
        "stuck",
        "blocked_captcha",
        "cancelled",
        "ready_for_review",
        "resume_ready",
    ):
        return status
    return "discovered"


def resolve_job_resume_file(job: dict | None) -> Path | None:
    """Return an on-disk resume PDF for this job, or None.

    Prefers ``job.resume_path`` only when the file exists, then
    ``resumes/<id>/resume.pdf``, then ``uploaded_resume.pdf``.
    Stale ``resume_path`` strings that point at missing files are ignored.
    """
    if not isinstance(job, dict):
        return None
    candidates: list[Path] = []
    rp = (job.get("resume_path") or "").strip()
    if rp:
        p = Path(rp)
        candidates.append(p if p.is_absolute() else ROOT / p)
    jid = (job.get("id") or "").strip()
    if jid:
        candidates.append(RESUMES_DIR / jid / "resume.pdf")
        candidates.append(RESUMES_DIR / jid / "uploaded_resume.pdf")
    seen: set[str] = set()
    for cand in candidates:
        key = str(cand)
        if key in seen:
            continue
        seen.add(key)
        try:
            if cand.is_file() and cand.suffix.lower() in (".pdf", ".doc", ".docx"):
                return cand
        except OSError:
            continue
    return None


def resolve_job_resume_upload_file(job: dict | None) -> Path | None:
    """Prefer the conventionally named published PDF when filling an ATS."""
    if isinstance(job, dict):
        published = str(job.get("resume_by_company_path") or "").strip()
        if published:
            candidate = Path(published)
            if not candidate.is_absolute():
                candidate = ROOT / candidate
            try:
                if candidate.is_file() and candidate.suffix.lower() == ".pdf":
                    return candidate
            except OSError:
                pass
    return resolve_job_resume_file(job)


def _find_in_progress_job(
    data: dict, *, exclude_id: str | None = None
) -> dict | None:
    """First job in IN_PROGRESS_STATUSES, optionally excluding one id."""
    for job in data.get("jobs") or []:
        if not isinstance(job, dict):
            continue
        jid = job.get("id")
        if exclude_id and jid == exclude_id:
            continue
        if job.get("status") in IN_PROGRESS_STATUSES:
            return job
    return None


# Statuses that block Start/Fast-fill when a headed fill hold is still live.
_HOLD_BLOCK_STATUSES = frozenset({"ready_for_review", "blocked_captcha"})


def _find_blocking_start_job(
    data: dict, *, exclude_id: str | None = None
) -> dict | None:
    """Return a job that must finish before *exclude_id* may Start.

    Concurrent dashboard fills are allowed — each job tracks its own
    session/process. Resource limits (headed Chrome cap) are enforced inside
    fast_fill / tailor, not here. Per-job guards in ``_handle_start`` still
    block double-Start on the same id.
    """
    _ = (data, exclude_id)  # kept for API stability + tests
    return None


def _mark_fill_thread_stuck(job_id: str, exc: BaseException, *, where: str) -> None:
    detail = (
        f"Fill thread crashed ({where}): {type(exc).__name__}: {exc}. "
        "Never submitted."
    )[:500]
    try:
        append_fill_activity(job_id, event="error", detail=detail, persist=True)
    except Exception:
        pass
    # Cancel / Delete / Applied / Skip must win over crash→stuck (DASH-005).
    if _job_fill_aborted(job_id):
        return
    try:
        _patch_job(job_id, status="stuck", status_detail=detail)
    except Exception as e:
        print(f"warn: could not mark stuck after {where} crash: {e}")


def _publish_resume_by_company(
    job: dict,
    pdf_path: Path | str,
    data: dict | None = None,
) -> Path | None:
    """Copy resume into resumes/by_company/ (Command Center Documents/Resumes).

    Best-effort: never fail the pipeline if publish fails. Mutates ``job``
    (file_id, resume_by_company_path). Pass ``data`` when holding a jobs
    lock so file_id allocation sees all existing ids.
    """
    src = Path(pdf_path)
    if not src.is_file() or src.suffix.lower() != ".pdf":
        return None
    try:
        existing = None
        if isinstance(data, dict) and isinstance(data.get("jobs"), list):
            existing = {j["file_id"] for j in data["jobs"] if j.get("file_id")}
        dest = publish_resume_to_by_company(
            job,
            src,
            existing_file_ids=existing,
            root=ROOT,
        )
        tex_src = src.with_suffix(".tex")
        if not tex_src.is_file():
            jid = str(job.get("id") or "").strip()
            if jid:
                alt = RESUMES_DIR / jid / "resume.tex"
                if alt.is_file():
                    tex_src = alt
        _copy_tex_beside_pdf(dest, tex_path=tex_src)
        return dest
    except Exception as e:
        jid = (job.get("id") or "?")[:80]
        print(f"warn: by_company publish failed for job={jid}: {e}")
        return None


def _ensure_conventional_resume_pdf(job_id: str) -> Path | None:
    """Publish and return the job's actual conventionally named resume PDF."""
    with _lock:
        with locked_jobs_for_write() as data:
            job = next((j for j in data["jobs"] if j.get("id") == job_id), None)
            if job is None:
                return None
            source = resolve_job_resume_file(job)
            if source is None or source.suffix.lower() != ".pdf":
                return None
            published = _publish_resume_by_company(job, source, data)
            if published is None:
                return None
            job["updated_at"] = now_iso()
            return published


def _parse_multipart_file(body: bytes, content_type: str) -> tuple[str, bytes]:
    """Extract the first file part from a multipart/form-data body."""
    m = re.search(r"boundary=([^;\s]+)", content_type or "", re.I)
    if not m:
        raise ValueError("missing multipart boundary")
    boundary = m.group(1).strip().strip('"').encode("ascii", "ignore")
    if not boundary:
        raise ValueError("empty multipart boundary")
    for part in body.split(b"--" + boundary):
        if b"Content-Disposition" not in part:
            continue
        header_blob, sep, data = part.partition(b"\r\n\r\n")
        if not sep:
            header_blob, sep, data = part.partition(b"\n\n")
        if not sep or b"filename=" not in header_blob.lower():
            continue
        hm = re.search(br'filename="([^"]*)"', header_blob, re.I)
        if not hm:
            hm = re.search(br"filename=([^\r\n;]+)", header_blob, re.I)
        name = (hm.group(1).decode("utf-8", "replace").strip() if hm else "resume.pdf")
        name = Path(name).name or "resume.pdf"
        # Trim trailing boundary markers / CRLF
        if data.endswith(b"--\r\n"):
            data = data[:-4]
        elif data.endswith(b"--\n"):
            data = data[:-3]
        elif data.endswith(b"--"):
            data = data[:-2]
        data = data.rstrip(b"\r\n")
        return name, data
    raise ValueError("no file part in multipart body")


def _resume_latex_source(job_dir: Path) -> tuple[str, bool]:
    """Return a job's editable LaTeX or a clearly synthetic starter sample."""
    tex_path = job_dir / "resume.tex"
    if tex_path.is_file():
        try:
            source = tex_path.read_text(encoding="utf-8")
            if source.strip():
                return source, False
        except (OSError, UnicodeError):
            pass
    return RESUME_LATEX_SAMPLE, True


def _read_resume_tex_file(path: Path) -> str | None:
    """Return non-empty LaTeX from ``path``, or None."""
    try:
        if not path.is_file():
            return None
        if path.name.startswith(".resume-edit-"):
            return None
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None
    return source if source.strip() else None


def _rel_resume_label(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT.resolve()))
    except ValueError:
        return path.name


def _copy_tex_beside_pdf(pdf_path: Path, *, tex_path: Path | None = None) -> Path | None:
    """Keep a matching .tex next to a saved resume PDF (job dir or by_company)."""
    pdf_path = Path(pdf_path)
    if not pdf_path.is_file() or pdf_path.suffix.lower() != ".pdf":
        return None
    src = Path(tex_path) if tex_path is not None else pdf_path.with_suffix(".tex")
    if not src.is_file():
        return None
    dest = pdf_path.with_suffix(".tex")
    try:
        if dest.resolve() != src.resolve():
            shutil.copyfile(src, dest)
        return dest
    except OSError as e:
        print(f"warn: could not copy resume tex beside {pdf_path.name}: {e}")
        return None


def _job_resume_tex_candidates(job: dict, pdf: Path | None) -> list[Path]:
    """Job-specific compile inputs, never the dummy sample or scratch files."""
    out: list[Path] = []
    job_id = str(job.get("id") or "").strip()
    job_dir = RESUMES_DIR / job_id if job_id else None
    if job_dir is not None:
        out.append(job_dir / "resume.tex")
        out.append(job_dir / "tailored.tex")
    if pdf is not None:
        out.append(pdf.with_suffix(".tex"))
        out.append(pdf.parent / "resume.tex")
    if job_dir is not None:
        try:
            if job_dir.is_dir():
                extras = sorted(
                    p
                    for p in job_dir.glob("*.tex")
                    if not p.name.startswith(".resume-edit-")
                )
                out.extend(extras)
        except OSError:
            pass
    seen: set[str] = set()
    unique: list[Path] = []
    for path in out:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        unique.append(path)
    return unique


def _resume_latex_for_job(job: dict) -> dict:
    """LaTeX that produced this job's saved PDF — never an empty success.

    Prefers ``resumes/<id>/resume.tex`` and other job-folder / PDF-sibling
    ``.tex`` files. Workspace ``resume.tex`` is a labeled last resort when a
    PDF exists. A PDF with no source is an explicit error, not the dummy
    sample.
    """
    pdf = resolve_job_resume_file(job)
    has_pdf = pdf is not None
    for path in _job_resume_tex_candidates(job, pdf):
        source = _read_resume_tex_file(path)
        if source is None:
            continue
        label = _rel_resume_label(path)
        return {
            "ok": True,
            "latex": source,
            "is_sample": False,
            "is_workspace_master": False,
            "missing_tex": False,
            "has_pdf": has_pdf,
            "path": label,
            "source_label": label,
        }
    master = ROOT / "resume.tex"
    if has_pdf:
        master_src = _read_resume_tex_file(master)
        if master_src is not None:
            label = _rel_resume_label(master)
            return {
                "ok": True,
                "latex": master_src,
                "is_sample": False,
                "is_workspace_master": True,
                "missing_tex": False,
                "has_pdf": True,
                "path": label,
                "source_label": label,
            }
        pdf_label = _rel_resume_label(pdf) if pdf is not None else "resume.pdf"
        return {
            "ok": False,
            "latex": "",
            "is_sample": False,
            "is_workspace_master": False,
            "missing_tex": True,
            "has_pdf": True,
            "path": None,
            "source_label": None,
            "error": (
                f"No LaTeX source found for the saved resume PDF ({pdf_label}). "
                "Expected resume.tex in the job folder, or a matching .tex next "
                "to the PDF."
            ),
        }
    job_id = str(job.get("id") or "").strip()
    source, is_sample = _resume_latex_source(RESUMES_DIR / job_id)
    return {
        "ok": True,
        "latex": source,
        "is_sample": is_sample,
        "is_workspace_master": False,
        "missing_tex": False,
        "has_pdf": False,
        "path": None if is_sample else _rel_resume_label(RESUMES_DIR / job_id / "resume.tex"),
        "source_label": None if is_sample else f"resumes/{job_id}/resume.tex",
    }


def _copy_kit_for_job(job: dict, *, test_mode: bool) -> dict:
    """Build Fast-copy kit. File I/O happens here — callers must not hold ``_lock``."""
    job_id = str(job.get("id") or "")
    tex = None
    if job_id:
        pdf = resolve_job_resume_file(job)
        for tex_path in _job_resume_tex_candidates(job, pdf):
            tex = _read_resume_tex_file(tex_path)
            if tex:
                break
    snap = {
        "id": job.get("id"),
        "company": job.get("company"),
        "title": job.get("title"),
        "file_id": job.get("file_id"),
        "applied_address": job.get("applied_address"),
        "location": job.get("location"),
        "resume_by_company_path": job.get("resume_by_company_path"),
    }
    if not str(snap.get("applied_address") or "").strip():
        snap["applied_address"] = resolve_applied_address_for_job(job) or ""
    profile_loader = None
    if not test_mode:
        def profile_loader():
            if PROFILE_FILE.is_file():
                return json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
            return {}
    return build_copy_kit(
        snap,
        test_mode=bool(test_mode),
        tex=tex,
        profile_loader=profile_loader,
    )


def _resume_compile_error(label: str, output: str) -> dict:
    lines = (output or "").strip().splitlines()
    snippet = "\n".join(lines[-40:])[-6000:]
    detail = f"{label} failed."
    if snippet:
        detail += f"\n\n{snippet}"
    return {"ok": False, "error": detail}


def _compile_resume_latex(job_dir: Path, latex_source: str) -> dict:
    """Compile + two-page-fit in scratch files, then atomically publish.

    The current resume remains untouched unless both tectonic and the existing
    fit_resume_pages.py pass. No jobs lock is acquired here; callers update the
    job record separately after this potentially slow subprocess work.
    """
    job_dir.mkdir(parents=True, exist_ok=True)
    token = f".resume-edit-{uuid.uuid4().hex}"
    temp_tex = job_dir / f"{token}.tex"
    temp_pdf = temp_tex.with_suffix(".pdf")
    temp_tex.write_text(latex_source, encoding="utf-8")
    try:
        try:
            compile_proc = subprocess.run(
                [TECTONIC_BIN, temp_tex.name],
                capture_output=True,
                text=True,
                timeout=90,
                cwd=str(job_dir),
            )
        except subprocess.TimeoutExpired as exc:
            return _resume_compile_error("Tectonic compile timed out", str(exc))
        except OSError as exc:
            return _resume_compile_error("Tectonic could not start", str(exc))
        compile_output = (compile_proc.stdout or "") + (compile_proc.stderr or "")
        if compile_proc.returncode != 0 or not temp_pdf.is_file():
            return _resume_compile_error("Tectonic compile", compile_output)

        fit_env = os.environ.copy()
        fit_env["JOBHUNTER_TECTONIC_BIN"] = TECTONIC_BIN
        try:
            fit_proc = subprocess.run(
                [
                    PYTHON_BIN,
                    "-u",
                    str(ROOT / "scripts" / "fit_resume_pages.py"),
                    str(temp_tex),
                ],
                capture_output=True,
                text=True,
                timeout=120,
                cwd=str(job_dir),
                env=fit_env,
            )
        except subprocess.TimeoutExpired as exc:
            return _resume_compile_error("Two-page fit timed out", str(exc))
        except OSError as exc:
            return _resume_compile_error("Two-page fit could not start", str(exc))
        fit_output = (fit_proc.stdout or "") + (fit_proc.stderr or "")
        # Match the Start/tailor pipeline: fit is best-effort. A nonzero exit
        # usually means "still >2 pages at the tightest layout" after the
        # script already left its best attempt on disk — still publish that.
        if not temp_pdf.is_file():
            return _resume_compile_error("Two-page fit", fit_output)
        warning = None
        if fit_proc.returncode != 0:
            lines = fit_output.strip().splitlines()
            warning = (
                "Compiled and saved, but the two-page fit did not fully succeed. "
                "Best-effort layout was kept."
            )
            if lines:
                warning += "\n\n" + "\n".join(lines[-20:])[-3000:]

        os.replace(temp_tex, job_dir / "resume.tex")
        os.replace(temp_pdf, job_dir / "resume.pdf")
        _copy_tex_beside_pdf(job_dir / "resume.pdf", tex_path=job_dir / "resume.tex")
        out = {
            "ok": True,
            "compile_log": compile_output[-2000:],
            "fit_log": fit_output[-2000:],
        }
        if warning:
            out["warning"] = warning
        return out
    finally:
        for artifact in job_dir.glob(f"{token}*"):
            try:
                artifact.unlink()
            except OSError:
                pass


def _parse_test_mode(payload: dict | None) -> bool:
    """Require explicit ``test_mode`` (UI-019 / DASH2-011 fail-closed).

    Dashboard always sends the flag. Raw API callers without it get
    ValueError → HTTP 400 instead of silently defaulting to dummy.
    """
    payload = payload or {}
    if "test_mode" not in payload:
        raise ValueError(
            "test_mode required (true = dummy identity, false = real profile)"
        )
    raw = payload.get("test_mode")
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return bool(raw)
    return str(raw).strip().lower() not in ("0", "false", "no", "off")


def _parse_skip_partyrock(payload: dict | None) -> bool:
    """True when Start should bypass PartyRock / tailor_resume.

    Accepts ``skip_partyrock: true`` or ``partyrock: false``. Default False
    (PartyRock on). Only meaningful with Test Mode — real Start still needs
    a tailored resume.
    """
    payload = payload or {}
    if "skip_partyrock" in payload:
        raw = payload.get("skip_partyrock")
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, (int, float)):
            return bool(raw)
        return str(raw).strip().lower() not in ("0", "false", "no", "off", "")
    if "partyrock" in payload:
        raw = payload.get("partyrock")
        if isinstance(raw, bool):
            return not raw
        if isinstance(raw, (int, float)):
            return not bool(raw)
        return str(raw).strip().lower() in ("0", "false", "no", "off")
    return False


def _parse_resume_only(payload: dict | None) -> bool:
    """True when Start should tailor/compile then stop (no form fill).

    Accepts ``resume_only: true`` or ``skip_fill: true``. Default False.
    ``resume_only`` takes precedence when both keys are present.
    """
    payload = payload or {}
    key = "resume_only" if "resume_only" in payload else (
        "skip_fill" if "skip_fill" in payload else None
    )
    if key is None:
        return False
    raw = payload.get(key)
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return bool(raw)
    return str(raw).strip().lower() not in ("0", "false", "no", "off", "")


def _fill_mode_prefix(test_mode: bool) -> str:
    return "[DUMMY/TEST]" if test_mode else "[REAL]"


def _format_address_pick(pick: dict) -> str | None:
    """Format a complete address chosen for a fill; never synthesize gaps."""
    line1 = (pick.get("line1") or "").strip()
    city = (pick.get("city") or "").strip()
    state = (pick.get("state") or "").strip()
    zip_code = (pick.get("zip") or "").strip()
    if not all((line1, city, state, zip_code)):
        return None
    return f"{line1}, {city}, {state} {zip_code}"


def _find_resume_for_address(job: dict) -> Path | None:
    """Locate resume.tex or resume.pdf for address resolution (prefer .tex)."""
    dirs: list[Path] = []
    resume_path = job.get("resume_path")
    if resume_path:
        rp = Path(str(resume_path))
        dirs.append(ROOT / rp.parent if not rp.is_absolute() else rp.parent)
    job_id = job.get("id")
    if job_id:
        dirs.append(RESUMES_DIR / str(job_id))
    seen: set[Path] = set()
    for directory in dirs:
        if directory in seen:
            continue
        seen.add(directory)
        tex = directory / "resume.tex"
        pdf = directory / "resume.pdf"
        if tex.is_file():
            return tex
        if pdf.is_file():
            return pdf
    return None


def resolve_applied_address_for_job(job: dict) -> str | None:
    """Resolve synthetic mailing address from resume city → fixture bank.

    Same path as scripts/backfill_applied_addresses.py / pick_address.py.
    Never reads profile.json. Returns a formatted line or None.
    Deterministic apartment pick seeded by job id (or sorted-first).
    """
    existing = str(job.get("applied_address") or "").strip()
    if existing:
        return existing
    loc = str(job.get("location") or "").strip()
    if loc:
        try:
            from discovery_filters import is_clearly_non_us_location
        except Exception:
            is_clearly_non_us_location = None
        if is_clearly_non_us_location and is_clearly_non_us_location(loc):
            return None
    resume = _find_resume_for_address(job)
    if not resume:
        return None
    try:
        from address_resolver import resolve_address_for_resume
        from field_map import format_address_line
        from pick_address import address_rng_for_job

        pick = resolve_address_for_resume(
            resume,
            fallback_location=str(job.get("location") or ""),
            rng=address_rng_for_job(str(job.get("id") or "") or None),
        )
        return format_address_line(pick) or None
    except Exception as e:
        print(f"warn: applied_address resolve failed for {job.get('id')}: {e}")
        return None


_APPLIED_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _email_from_resume_path(path: Path) -> str | None:
    """Extract the single contact email from a tailored resume PDF or .tex."""
    if not path.is_file():
        return None
    try:
        if path.suffix.lower() == ".pdf":
            from resume_parser import parse_resume

            email = (parse_resume(path).get("email") or "").strip()
            return email or None
        text = path.read_text(encoding="utf-8", errors="ignore")
        m = _APPLIED_EMAIL_RE.search(text)
        if m:
            return m.group(0).rstrip(".")
    except Exception as e:
        print(f"warn: resume email extract failed for {path}: {e}")
    return None


def resolve_applied_email_for_job(job: dict) -> str | None:
    """Email used on the application — parsed from that job's resume artifact.

    Prefers the uploaded/compiled PDF (same source of truth as fastfill
    ``resume_parser``), then falls back to ``resume.tex``. Never reads
    credentials.json or profile.json. Returns existing ``applied_email`` if set.
    """
    existing = str(job.get("applied_email") or "").strip()
    if existing:
        return existing
    pdf = resolve_job_resume_file(job)
    if pdf is not None:
        email = _email_from_resume_path(pdf)
        if email:
            return email
    resume = _find_resume_for_address(job)
    if resume is not None and (pdf is None or resume.resolve() != pdf.resolve()):
        return _email_from_resume_path(resume)
    return None


def stamp_applied_email_if_missing(job: dict) -> str | None:
    """Persist ``applied_email`` on ``job`` when missing and resume parses one."""
    existing = str(job.get("applied_email") or "").strip()
    if existing:
        return existing
    resolved = resolve_applied_email_for_job(job)
    if resolved:
        job["applied_email"] = resolved
    return resolved


def _ensure_fill_address(job_id: str, *, job_location: str = "") -> str | None:
    """Resolve once, persist applied_address, return formatted line for fill."""
    with _lock:
        data = read_jobs()
        job = next((j for j in data.get("jobs") or [] if j.get("id") == job_id), None)
        if job is None:
            return None
        existing = str(job.get("applied_address") or "").strip()
        if existing:
            return existing
        if job_location and not (job.get("location") or "").strip():
            job = dict(job)
            job["location"] = job_location
    resolved = resolve_applied_address_for_job(job)
    if resolved:
        _patch_job(job_id, applied_address=resolved)
        append_fill_activity(
            job_id,
            event="address",
            detail=f"Mailing address for fill: {resolved}",
        )
    return resolved


def _validated_apply_url(value: str) -> str:
    """Normalize and validate a user-edited apply URL."""
    url = str(value or "").strip()
    if not url:
        raise ValueError("apply_url is required")
    if len(url) > 4000:
        raise ValueError("apply_url is too long")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("apply_url must be an http(s) URL")
    return url


def _apply_manual_apply_url(job: dict, apply_url: str) -> None:
    """Persist user-edited apply_url; protect from automatic enrichment."""
    job["apply_url"] = apply_url
    job["apply_url_manual"] = True
    if apply_url and not is_aggregator_url(apply_url):
        job["job_url_direct"] = apply_url


def _validated_applied_edit(payload: dict) -> dict:
    """Return only user-editable Applied fields, normalized for jobs.json."""
    limits = {
        "title": 500,
        "company": 500,
        "location": 500,
        "applied_address": 1000,
        "applied_notes": 8000,
        "status_detail": 2000,
        "apply_url": 4000,
        "source": 200,
    }
    fields = {}
    for key, limit in limits.items():
        if key not in payload:
            continue
        value = str(payload.get(key) or "").strip()
        if len(value) > limit:
            raise ValueError(f"{key} is too long")
        if key == "apply_url" and value:
            parsed = urlparse(value)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise ValueError("apply_url must be an http(s) URL")
        fields[key] = value
    if "applied_date" in payload:
        applied_date = str(payload.get("applied_date") or "").strip()
        if applied_date:
            try:
                datetime.strptime(applied_date, "%Y-%m-%d")
            except ValueError as e:
                raise ValueError("applied_date must be a valid YYYY-MM-DD date") from e
        fields["applied_at"] = applied_date
    return fields


def _configure_fastfill_child_env(
    env: dict,
    *,
    test_mode: bool,
    address_text: str | None = None,
) -> None:
    """Set child env for dashboard fast fill. test_mode=True → dummy-only.

    Real Start may pass ``address_text`` from the PartyRock pick_address step so
    prepare_real_run uses the same mailing address (no second random pick).
    """
    env.pop("FASTFILL_ALLOW_REAL", None)
    env.pop("FASTFILL_REAL_PROFILE", None)
    env.pop("FASTFILL_ADDRESS_TEXT", None)
    if test_mode:
        env["FASTFILL_REAL_PROFILE"] = "0"
        env["TEST_MODE"] = "1"
        if env.get("FASTFILL_REAL_PROFILE") != "0":
            raise RuntimeError("fast fill refuse: FASTFILL_REAL_PROFILE must be 0 in test mode")
        if env.get("TEST_MODE") != "1":
            raise RuntimeError("fast fill refuse: TEST_MODE must be 1 in test mode")
    else:
        env["FASTFILL_ALLOW_REAL"] = "1"
        env["FASTFILL_REAL_PROFILE"] = "1"
        env["TEST_MODE"] = "0"
        if not (
            env.get("FASTFILL_ALLOW_REAL") == "1"
            and env.get("FASTFILL_REAL_PROFILE") == "1"
            and env.get("TEST_MODE") == "0"
        ):
            raise RuntimeError("fast fill refuse: real-profile env incomplete")
        addr = (address_text or "").strip()
        if addr:
            env["FASTFILL_ADDRESS_TEXT"] = addr
    env.setdefault("FASTFILL_ACTION_SUPERVISOR", "1")
    env.setdefault("FASTFILL_STRICT_COMPLETION", "1")
    # Parallel headed fills: default cap 3 (one job on hold + others filling).
    env.setdefault("FASTFILL_MAX_HEADED_CHROME_MAINS", "3")
    if sys.platform == "darwin":
        env.setdefault("FASTFILL_NATIVE_HUD", "1")
        env.pop("FASTFILL_DOM_OVERLAY", None)


def _playwright_fastfill_argv(
    *,
    py: str,
    script: Path | str,
    apply_url: str,
    out_path: Path | str,
    test_mode: bool,
    job_id: str,
    headed: bool,
    flash_leftovers: bool,
    resume_path: str | Path | None = None,
) -> list[str]:
    """Build Playwright fast_fill argv for dashboard Start / Fast fill.

    Dummy vs real differ only on identity flags (``--test-mode`` vs
    ``--real-profile --job-id``). Engine flags (headed/captcha/hold, flash,
    refill) must stay identical so leftover quality does not regress in real.
    When ``resume_path`` is set, attach that PDF (job upload / tailored).

    FILL3-004 honesty matrix (dashboard headed + flash):
      --flash-leftovers + --hold-open + --refill-passes (Ashby 1, Workday 2)
      → inpage leftovers + same-session refill; Skyvern is deferred
        (``flash.skyvern_deferred``). ``flash.invoked`` means LLM ran, not
        that Skyvern ran. Do not treat invoked=false as Flash failure
        (FILL3-001). CLI raw default is Flash OFF / refill 0 (Skyvern
        eligible only when Flash ON without hold/refill).
    """
    cmd = [py, "-u", str(script), apply_url, "--out", str(out_path)]
    if test_mode:
        cmd.append("--test-mode")
    else:
        cmd.extend(["--real-profile", "--job-id", job_id])
    if resume_path:
        cmd.extend(["--resume-path", str(resume_path)])
    elif not test_mode:
        # Real mode without explicit path still uses --job-id resolution.
        pass
    if headed:
        # Visible browser + captcha pause + indefinite hold for review.
        # FILL3-004: pairing hold+refill with Flash is intentional → inpage-only.
        cmd.extend(["--headed", "--captcha-wait", "--hold-open"])
    else:
        cmd.append("--headless")
    if flash_leftovers:
        cmd.append("--flash-leftovers")
        try:
            sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))
            from stealth import default_refill_passes_for_url

            refill_n = default_refill_passes_for_url(apply_url)
        except Exception:
            refill_n = 2
        cmd.extend(["--refill-passes", str(refill_n)])
    return cmd


def run_hybrid_fill_dummy(
    job_id: str,
    *,
    test_mode: bool = True,
    headed: bool = False,
    flash_leftovers: bool | None = None,
    restore_status: str | None = None,
    preserve_activity: bool = False,
    address_text: str | None = None,
    fill_run_gen: int | None = None,
) -> None:
    """Dashboard fast fill — dummy (default) or real profile when test_mode=False.

    Prefers scripts/fastfill/fast_fill.py (Playwright) when present;
    falls back to skyvern_runtime/scripts/hybrid_fill.py only if the Playwright
    script is missing. Never submits.
    Does not touch the real Start / run_tailor_then_fill agent path.

    ``flash_leftovers``: default True for both dummy and real (DeepSeek leftovers
    for salary/clearance/essays — same quality path as Test Mode). Pass False
    or FASTFILL_FLASH_LEFTOVERS=0 to disable.

    ``restore_status`` must be captured by the API handler *before* it claims
    status=filling — otherwise the thread would only see filling and wrongly
    fall back to discovered (dropping stuck / blocked_captcha / cancelled).
    """
    run_gen = fill_run_gen if fill_run_gen is not None else _job_fill_gen(job_id)
    ctx_token = _fill_run_ctx.set((job_id, run_gen))
    try:
        _run_hybrid_fill_dummy_body(
            job_id,
            test_mode=test_mode,
            headed=headed,
            flash_leftovers=flash_leftovers,
            restore_status=restore_status,
            preserve_activity=preserve_activity,
            address_text=address_text,
            fill_run_gen=run_gen,
        )
    except Exception as e:
        _mark_fill_thread_stuck(job_id, e, where="run_hybrid_fill_dummy")
    finally:
        _fill_run_ctx.reset(ctx_token)


def _run_hybrid_fill_dummy_body(
    job_id: str,
    *,
    test_mode: bool = True,
    headed: bool = False,
    flash_leftovers: bool | None = None,
    restore_status: str | None = None,
    preserve_activity: bool = False,
    address_text: str | None = None,
    fill_run_gen: int | None = None,
) -> None:
    if flash_leftovers is None:
        flash_leftovers = True
    conventional_resume = (
        None if test_mode else _ensure_conventional_resume_pdf(job_id)
    )
    with _lock:
        data = read_jobs()
        job = next((j for j in data["jobs"] if j["id"] == job_id), None)
        if job is None:
            return
        session_key = job["session_key"]
        apply_url = (job.get("apply_url") or job.get("job_url") or "").strip()
        fill_job_location = (job.get("location") or "").strip()
        fill_job_title = (job.get("title") or "").strip()
        prev_status = job.get("status") or "discovered"
        resume_file = (
            resolve_job_resume_upload_file(job) if test_mode else conventional_resume
        )

    if restore_status is None:
        restore_status = _dummy_restore_status(prev_status)
    else:
        restore_status = _dummy_restore_status(restore_status)

    prefix = _fill_mode_prefix(test_mode)

    if _job_fill_aborted(job_id):
        return

    if not apply_url:
        _patch_job(
            job_id,
            status=restore_status,
            status_detail=f"{prefix} Fast fill aborted: no apply_url on this job.",
        )
        return

    if not test_mode:
        if resume_file is None or not Path(resume_file).is_file():
            _patch_job(
                job_id,
                status=restore_status,
                status_detail=(
                    f"{prefix} Fast fill aborted: no conventionally named resume "
                    "PDF could be published. Upload or tailor a PDF first."
                ),
            )
            return

    use_playwright = FASTFILL_SCRIPT.is_file()
    if use_playwright:
        mode = "headed" if headed else "headless"
        engine = f"Playwright fast_fill ({mode})"
        timeout_s = DUMMY_FILL_PLAYWRIGHT_TIMEOUT_S
    elif HYBRID_FILL_SCRIPT.is_file() and SKYVERN_PYTHON.is_file():
        engine = "hybrid_fill (Skyvern + DUMMY_PROFILE cheat sheet)"
        timeout_s = DUMMY_FILL_HYBRID_TIMEOUT_S
    else:
        _patch_job(
            job_id,
            status=restore_status,
            status_detail=(
                f"{prefix} Fast fill aborted: neither Playwright fast_fill.py "
                "nor hybrid_fill.py is available."
            ),
        )
        return

    py = str(SKYVERN_PYTHON if SKYVERN_PYTHON.is_file() else PYTHON_BIN)
    results_dir = ROOT / "skyvern_runtime" / "real_job_results"
    results_dir.mkdir(parents=True, exist_ok=True)
    out_path = results_dir / f"{'dummy' if test_mode else 'real'}-fill-{job_id}.json"
    ROOT.joinpath("logs").mkdir(exist_ok=True)
    log_path = ROOT / "logs" / f"{'dummy' if test_mode else 'real'}_fill_{job_id}.log"

    if use_playwright:
        # Flash leftovers ON by default for dummy AND real (salary/clearance/
        # essays). Never-submit still applies. Disable via flash_leftovers=False.
        # Test Mode: never attach job-scoped/tailored PDF (dummy fixture only).
        resume_arg = (
            None
            if test_mode
            else (str(resume_file) if resume_file is not None else None)
        )
        cmd = _playwright_fastfill_argv(
            py=py,
            script=FASTFILL_SCRIPT,
            apply_url=apply_url,
            out_path=out_path,
            test_mode=test_mode,
            job_id=job_id,
            headed=headed,
            flash_leftovers=flash_leftovers,
            resume_path=resume_arg,
        )
    else:
        cmd = [py, "-u", str(HYBRID_FILL_SCRIPT), apply_url, job_id if not test_mode else f"dummy-{job_id}"]
    flash_note = " Flash leftovers ON." if (use_playwright and flash_leftovers) else ""
    mode_label = "dummy resume + DUMMY_PROFILE" if test_mode else "real profile.json + resume PDF"
    if (not test_mode) and resume_file is not None:
        mode_label += f" (attach {resume_file.name})"
    _patch_job(
        job_id,
        status="filling",
        status_detail=(
            f"{prefix} Fast fill starting via {engine}. "
            f"Uses {mode_label}.{flash_note} NEVER submits."
        ),
    )

    env = os.environ.copy()
    _configure_fastfill_child_env(
        env, test_mode=test_mode, address_text=None if test_mode else address_text
    )
    env.pop("FASTFILL_JOB_LOCATION", None)
    env.pop("FASTFILL_JOB_TITLE", None)
    if fill_job_location:
        env["FASTFILL_JOB_LOCATION"] = fill_job_location
    if fill_job_title:
        env["FASTFILL_JOB_TITLE"] = fill_job_title

    cmd_joined = " ".join(cmd)
    if test_mode and ("credentials.json" in cmd_joined or "profile.json" in cmd_joined):
        raise RuntimeError("fast fill refuse: test-mode cmd must not reference profile/credentials")
    if "tailor_resume" in cmd_joined:
        raise RuntimeError("fast fill refuse: must not invoke tailor_resume")
    if _job_fill_aborted(job_id):
        return
    if _fill_worker_configured() and use_playwright:
        exit_code, timed_out = _run_fill_via_remote_worker(
            job_id=job_id,
            apply_url=apply_url,
            test_mode=test_mode,
            headed=headed,
            timeout_s=timeout_s,
            preserve_activity=preserve_activity,
            log_path=log_path,
        )
    else:
        exit_code, timed_out = _run_fill_subprocess_streaming(
            cmd,
            job_id=job_id,
            session_key=session_key,
            log_path=log_path,
            env=env,
            timeout_s=timeout_s,
            preserve_activity=preserve_activity,
        )

    # Don't clobber Cancel / Skip / Delete / Applied issued while we were running.
    with _lock:
        data = read_jobs()
        job = next((j for j in data["jobs"] if j["id"] == job_id), None)
        if job is None:
            return
        if job.get("status") in FILL_ABORT_STATUSES:
            return

    if timed_out:
        detail = (
            f"{prefix} Fast fill timed out after {timeout_s}s "
            f"via {engine}. Never submitted. Log: {log_path.name}"
        )
        append_fill_activity(job_id, event="error", detail=detail, persist=True)
        _patch_job(job_id, status=restore_status, status_detail=detail)
        return

    detail = _dummy_fill_result_detail(
        engine=engine,
        exit_code=exit_code,
        out_path=out_path,
        use_playwright=use_playwright,
        job_id=job_id,
        log_path=log_path,
        test_mode=test_mode,
    )
    # Safety contract failures must surface as stuck — never silently restore
    # to discovered as if the fill completed cleanly.
    headed_cap_blocked = False
    report_ready = False
    if use_playwright and out_path.is_file():
        try:
            rep = json.loads(out_path.read_text())
            headed_cap_blocked = str((rep or {}).get("blocker") or "") == "headed_cap"
            report_ready = _report_allows_ready(rep)
        except Exception:
            rep = None
    else:
        rep = None
    if detail.startswith(f"{prefix} SAFETY:") or headed_cap_blocked:
        final_status = "stuck"
        if headed_cap_blocked:
            cap_msg = ""
            try:
                cap_msg = str(
                    ((rep or {}).get("headed_cap") or {}).get("message") or ""
                )[:300]
            except Exception:
                cap_msg = ""
            detail = (
                f"{prefix} Headed fill refused (Chrome cap — another fill/hold "
                f"window is using the slot). {cap_msg} Wait for the other job, "
                f"or set FASTFILL_FORCE_HEADED=1. Never submitted."
            )[:500]
    else:
        # Prefer Ready only when report honestly allows it (not hold alone).
        if not report_ready and use_playwright and out_path.is_file() and rep is None:
            try:
                rep = json.loads(out_path.read_text())
                report_ready = _report_allows_ready(rep)
            except Exception:
                pass
        with _lock:
            data = read_jobs()
            cur = next((j for j in data["jobs"] if j["id"] == job_id), None)
            cur_status = (cur or {}).get("status")
        if cur_status == "ready_for_review" or report_ready:
            final_status = "ready_for_review"
        else:
            final_status = restore_status
    append_fill_activity(
        job_id,
        event="done" if exit_code == 0 and final_status != "stuck" else "error",
        detail=detail,
        persist=True,
    )
    _patch_job(job_id, status=final_status, status_detail=detail)


def _dummy_fill_result_detail(
    *,
    engine: str,
    exit_code: int,
    out_path: Path,
    use_playwright: bool,
    job_id: str,
    log_path: Path,
    test_mode: bool = True,
) -> str:
    """Build a status_detail line from Playwright/hybrid artifacts."""
    prefix = _fill_mode_prefix(test_mode)
    report = None
    if use_playwright and out_path.is_file():
        try:
            report = json.loads(out_path.read_text())
        except Exception:
            report = None
    elif not use_playwright:
        hybrid_candidates = [
            ROOT / "skyvern_runtime" / "real_job_results" / f"hybrid-{job_id}.json",
            ROOT / "skyvern_runtime" / "real_job_results" / f"hybrid-dummy-{job_id}.json",
        ]
        for hybrid_out in hybrid_candidates:
            if hybrid_out.is_file():
                try:
                    report = json.loads(hybrid_out.read_text())
                    break
                except Exception:
                    report = None

    # Both engines must declare never_submit; hybrid fallback is the same
    # dummy contract as Playwright (prepare_dummy_run + never FINAL).
    if report is not None and report.get("never_submit") is not True:
        return (
            f"{prefix} SAFETY: Fast fill report via {engine} missing "
            f"never_submit=True (got {report.get('never_submit')!r}). "
            f"Treat as failed. Log: {log_path.name}"
        )

    if use_playwright and report:
        unresolved = report.get("leftover_count", report.get("unresolved_count", "?"))
        mode_note = "Dummy" if report.get("dummy") else "Real"
        spam_note = ""
        if str(report.get("blocker") or "") == "ashby_spam_flagged" or report.get(
            "ashby_spam_flagged"
        ):
            spam_note = (
                " Ashby spam flag: close fill browser → Start again (fresh session), "
                "or submit from Chrome incognito with the apply URL."
            )
        elif report.get("ashby_spam_guidance"):
            spam_note = f" {report.get('ashby_spam_guidance')}"
        return (
            f"{prefix} Fast fill done via {engine}: "
            f"{report.get('filled_count', '?')} fields filled, "
            f"{unresolved} leftovers, "
            f"{report.get('elapsed_seconds', '?')}s, "
            f"coverage={report.get('coverage', '?')}. "
            f"Never submitted. {mode_note} email={report.get('identity_email', '?')} "
            f"(test_mode={report.get('test_mode', test_mode)}).{spam_note}"
        )
    if report and not use_playwright:
        status = report.get("status") or ("ok" if exit_code == 0 else "error")
        elapsed = report.get("elapsed_seconds")
        elapsed_s = f"{elapsed:.1f}s" if isinstance(elapsed, (int, float)) else "?"
        extra = ""
        if report.get("captcha_blocked"):
            extra = " CAPTCHA blocked."
        if report.get("submit_alarm"):
            extra += " SUBMIT_ALARM (run cancelled; never_submit held)."
        if report.get("error"):
            extra += f" error={report.get('error')!s}"[:120]
        email = report.get("identity_email") or report.get("email") or "?"
        return (
            f"{prefix} Fast fill finished via {engine}: status={status}, "
            f"elapsed={elapsed_s}.{extra} Never submitted. "
            f"email={email} (test_mode={report.get('test_mode', test_mode)})."
        )
    if exit_code == 0:
        return (
            f"{prefix} Fast fill exited 0 via {engine} (no JSON report). "
            f"Never submitted. Log: {log_path.name}"
        )
    return (
        f"{prefix} Fast fill failed via {engine} (exit={exit_code}). "
        f"Never submitted. See logs/{log_path.name}."
    )


def run_tailor_then_fill(
    job_id: str,
    test_mode: bool = True,
    skip_partyrock: bool = False,
    force_partyrock: bool = False,
    restore_status: str | None = None,
    fill_options: dict | None = None,
    fill_run_gen: int | None = None,
    resume_only: bool = False,
) -> None:
    """Resume tailoring is "paste text, wait for a web app, copy the
    result" - no judgment calls, so it runs as a plain script
    (scripts/tailor_resume.py, driving PartyRock directly over the
    browser's own CDP port - verified to share the same authenticated
    session, no separate login needed) instead of the agent
    snapshot-polling its way through a multi-minute wait. This also means
    the fill turn starts fresh with a small context instead of inheriting
    a giant pile of tailoring snapshots, mirroring the discovery split.

    Falls back to having the agent tailor manually via its own browser
    tool if the script fails for any reason (PartyRock UI change, a
    transient hiccup) - a single automation hiccup shouldn't strand the
    job, and the agent still knows the manual steps (see PLAYBOOK.md).

    test_mode=True (dashboard Test Mode ON) → PartyRock Testing app URL,
    then Playwright fast_fill with dummy (same as Fast fill button) —
    never the agent fill path (avoids openclaw/node PATH failures after
    PartyRock and keeps Test Mode never-submit + dummy-only).
    test_mode=True + skip_partyrock=True → no PartyRock / tailor_resume;
    go straight to headed fast_fill with dummy resume + DUMMY_PROFILE.
    test_mode=False → PartyRock Real app URL, then Playwright fast_fill
    with real profile + tailored resume (prepare_real_run). Never agent
    browser fill — that path hung on Ashby/Bumble analyzing the form and
    left status=navigating after SIGTERM. Subprocess timeout fails honestly.
    See partyrock.json.

    ``restore_status`` must be captured by the Start handler *before* it
    claims navigating/tailoring — otherwise Test Mode fill would always
    restore to discovered and drop stuck / blocked_captcha.
    """
    run_gen = fill_run_gen if fill_run_gen is not None else _job_fill_gen(job_id)
    # Bind fill_gen before claim-failure checks so stale runs never demote a
    # newer Start (``_job_fill_aborted`` / ``_patch_job`` need the ctx).
    claimed = False
    ctx_token = _bind_fill_run_ctx(job_id, run_gen)
    try:
        if not _claim_fill_job_for_run(job_id, run_gen):
            if _job_fill_aborted(job_id):
                print(
                    f"warn: tailor/fill claim skipped for {job_id} — "
                    "stale gen or terminal abort (not demoting)"
                )
                return
            detail = (
                "Fill pipeline could not start: another tailor/fill thread is already "
                "registered for this job. Cancel and Retry if nothing is running."
            )
            print(
                f"warn: tailor/fill already active for {job_id} — "
                "skipping duplicate thread"
            )
            append_fill_activity(job_id, event="error", detail=detail, persist=True)
            _patch_job(
                job_id,
                status="stuck",
                status_detail=detail,
                question=detail,
            )
            return
        claimed = True
        try:
            _run_tailor_then_fill_body(
                job_id,
                test_mode=test_mode,
                skip_partyrock=skip_partyrock,
                force_partyrock=force_partyrock,
                restore_status=restore_status,
                fill_options=fill_options,
                fill_run_gen=run_gen,
                resume_only=resume_only,
            )
        except Exception as e:
            _mark_fill_thread_stuck(job_id, e, where="run_tailor_then_fill")
    finally:
        _fill_run_ctx.reset(ctx_token)
        # Only the thread that owns the claim may release it — a losing Start
        # must not clear the active pipeline's slot.
        if claimed:
            _release_fill_job(job_id)


def _complete_resume_only(
    job_id: str,
    *,
    test_mode: bool,
    resume_label: str | None = None,
) -> None:
    """Park generate-only in IN PROGRESS after compile/publish. Never starts fill."""
    prefix = _fill_mode_prefix(test_mode)
    name_bit = f" ({resume_label})" if resume_label else ""
    pipeline_milestone(
        job_id,
        event="resume",
        detail=f"Resume generated{name_bit} — fill skipped.",
        status="resume_ready",
        status_detail=(
            f"{prefix} Resume ready{name_bit}. Fill when you want."
        ),
    )


def _fill_skipping_partyrock(
    job_id: str,
    *,
    test_mode: bool,
    existing_resume: Path | None,
    apply_url0: str,
    fill_restore: str,
    fill_options: dict | None = None,
    fill_run_gen: int | None = None,
    resume_only: bool = False,
) -> None:
    """PartyRock-bypass fast path shared by "resume already on disk" and the
    Test-Mode "skip PartyRock" toggle: publish any on-disk resume, then hand
    straight to ``run_hybrid_fill_dummy``.

    Extracted verbatim from ``_run_tailor_then_fill_body``; every path here
    used to ``return`` from that function, so the caller simply ``return``s
    after invoking this. Behavior is characterized in test_server_refactor.py.
    """
    clear_fill_activity(job_id)
    display_resume_name = None
    if existing_resume is not None:
        display_resume_name = existing_resume.name
        try:
            rel = str(existing_resume.relative_to(ROOT))
        except ValueError:
            rel = str(existing_resume)
        with _lock:
            with locked_jobs_for_write() as data:
                job = next((j for j in data["jobs"] if j["id"] == job_id), None)
                if job is not None:
                    job["resume_path"] = rel
                    sync_job_resume_on_disk(job)
                    stamp_applied_email_if_missing(job)
                    job["updated_at"] = now_iso()
                    published = _publish_resume_by_company(job, existing_resume, data)
                    if published is not None:
                        display_resume_name = published.name
    if resume_only:
        _complete_resume_only(
            job_id, test_mode=test_mode, resume_label=display_resume_name
        )
        return
    if not apply_url0:
        pipeline_milestone(
            job_id,
            event="error",
            detail="Start aborted: no apply_url — cannot start fill.",
            status="stuck",
            status_detail=(
                f"{_fill_mode_prefix(test_mode)} No apply_url/job_url; fill skipped."
            ),
        )
        return
    if existing_resume is not None:
        if test_mode:
            detail = (
                f"Test Mode: using dummy fixture resume ({display_resume_name}) — "
                "PartyRock skipped."
            )
        else:
            detail = (
                f"Using on-disk resume ({display_resume_name}) — "
                "PartyRock / tailor skipped."
            )
        pipeline_milestone(
            job_id,
            event="resume",
            detail=detail,
            status="navigating",
            status_detail=detail,
        )
    else:
        pipeline_milestone(
            job_id,
            event="start",
            detail=(
                "Start (Test Mode): PartyRock bypassed — "
                "dummy resume + DUMMY_PROFILE fast_fill only."
            ),
            status="navigating",
            status_detail=(
                "[DUMMY/TEST] PartyRock off — skipping tailor; "
                f"opening apply URL via fast_fill (dummy, headed). {apply_url0[:160]}"
            ),
        )
    append_fill_activity(
        job_id,
        event="fill",
        detail=(
            f"{'On-disk/dummy resume; ' if existing_resume else 'PartyRock skipped. '}"
            f"Opening apply URL for fast_fill: {apply_url0[:120]}"
        ),
    )
    address_text = None
    if not test_mode:
        address_text = _ensure_fill_address(job_id)
    if _pipeline_stop_if_aborted(job_id, "fast_fill launch"):
        return
    run_hybrid_fill_dummy(
        job_id,
        test_mode=test_mode,
        headed=True,
        flash_leftovers=_dummy_fill_flash_requested(fill_options),
        restore_status=fill_restore,
        preserve_activity=True,
        address_text=address_text,
        fill_run_gen=fill_run_gen,
    )


def _run_tailor_then_fill_body(
    job_id: str,
    test_mode: bool = True,
    skip_partyrock: bool = False,
    force_partyrock: bool = False,
    restore_status: str | None = None,
    fill_options: dict | None = None,
    fill_run_gen: int | None = None,
    resume_only: bool = False,
) -> None:
    fill_restore = _dummy_restore_status(restore_status or "discovered")
    resume_only = bool(resume_only) or _parse_resume_only(fill_options)
    # Generate-resume-only always re-runs PartyRock even if a PDF exists.
    if resume_only:
        force_partyrock = True
    # Skip PartyRock when a resume is already on disk (upload or prior tailor),
    # or when Test Mode explicitly bypasses PartyRock — unless the dashboard
    # requested force_partyrock (Tailor + fill / regenerate / generate-only).
    with _lock:
        data = read_jobs()
        job0 = next((j for j in data["jobs"] if j["id"] == job_id), None)
        if job0 is None:
            return
        existing_resume = resolve_job_resume_file(job0)
        apply_url0 = (job0.get("apply_url") or job0.get("job_url") or "").strip()

    skip_for_resume = existing_resume is not None and not force_partyrock
    if skip_for_resume or (test_mode and skip_partyrock and not force_partyrock):
        _fill_skipping_partyrock(
            job_id,
            test_mode=test_mode,
            existing_resume=existing_resume,
            apply_url0=apply_url0,
            fill_restore=fill_restore,
            fill_options=fill_options,
            fill_run_gen=fill_run_gen,
            resume_only=resume_only,
        )
        return

    pr_url = partyrock_url(test_mode=test_mode)
    pr_mode = partyrock_mode_label(test_mode=test_mode)
    if _pipeline_stop_if_aborted(job_id, "PartyRock start"):
        return
    clear_fill_activity(job_id)
    after_bit = (
        "generate resume only (no fill)."
        if resume_only
        else (
            "then fast_fill (dummy)." if test_mode else "then fast_fill (real profile)."
        )
    )
    pipeline_milestone(
        job_id,
        event="start",
        detail=(
            f"Start ({'Test Mode' if test_mode else 'Real'}): PartyRock {pr_mode}, "
            f"{after_bit}"
        ),
        status="tailoring",
        status_detail=(
            f"Started. Opening PartyRock ({pr_mode}): {pr_url}"
            + (" — fill will not start." if resume_only else "")
        ),
    )
    with _lock:
        data = read_jobs()
        job = next((j for j in data["jobs"] if j["id"] == job_id), None)
        if job is None:
            return
        session_key = job["session_key"]
        # jobs.json only holds a trimmed preview of the description at bulk-
        # discovery scale (see write_discovered_jobs.py) - the full text
        # PartyRock actually needs to tailor against lives in its own file.
        full_jd_file = RESUMES_DIR / job_id / "jd_full.txt"
        job_description = full_jd_file.read_text() if full_jd_file.exists() else (job.get("job_description") or "")
        job_title = (job.get("title") or "").strip()
        job_company = (job.get("company") or "").strip()
        job_location = (job.get("location") or "").strip()
        apply_url = job.get("apply_url") or job.get("job_url") or ""

    if not job_description.strip():
        # Deterministic extract once — do not open-end an agent fetch loop.
        if _pipeline_stop_if_aborted(job_id, "JD fetch (no description yet)"):
            return
        extract_url = (apply_url or "").strip()
        if extract_url:
            pipeline_milestone(
                job_id,
                event="jd",
                detail="No JD on file — running extract_job_posting once…",
                status_detail="No JD on file; extracting posting once…",
            )
            try:
                proc = subprocess.run(
                    [
                        PYTHON_BIN,
                        "-u",
                        str(ROOT / "scripts" / "extract_job_posting.py"),
                        extract_url,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=45,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    result = json.loads(proc.stdout)
                    description = (result.get("description") or "").strip()
                    if description:
                        job_dir = RESUMES_DIR / job_id
                        job_dir.mkdir(parents=True, exist_ok=True)
                        (job_dir / "jd_full.txt").write_text(description)
                        preview = description if len(description) <= 500 else (
                            description[: description.rfind(" ", 0, 500)]
                            + " … [full text in resumes/<id>/jd_full.txt]"
                        )
                        with _lock:
                            with locked_jobs_for_write() as data:
                                job_u = next(
                                    (j for j in data["jobs"] if j["id"] == job_id),
                                    None,
                                )
                                if job_u is not None:
                                    if result.get("company"):
                                        job_u["company"] = result["company"].strip()
                                        stamp_company_key(job_u)
                                        job_company = job_u["company"]
                                    if result.get("title"):
                                        job_u["title"] = result["title"].strip()
                                        job_title = job_u["title"]
                                    if result.get("location"):
                                        job_u["location"] = result["location"].strip()
                                        job_location = job_u["location"]
                                    job_u["job_description"] = preview
                                    job_u["updated_at"] = now_iso()
                        job_description = description
            except Exception as e:
                print(f"warn: extract_job_posting for {job_id} failed: {e}")
        if not job_description.strip():
            detail = (
                "No job description after extract_job_posting — cannot tailor. "
                "Paste a JD or fix the apply URL, then Retry."
            )
            pipeline_milestone(
                job_id,
                event="error",
                detail=detail,
                status="stuck",
                status_detail=detail,
            )
            try:
                close_job_partyrock_tab(job_id, RESUMES_DIR / job_id)
            except Exception as e:
                print(f"warn: PartyRock tab close on empty JD for {job_id}: {e}")
            return
        # Extract succeeded — refresh local job snapshot for later steps.
        with _lock:
            data = read_jobs()
            job = next((j for j in data["jobs"] if j["id"] == job_id), None)
            if job is None:
                return
            session_key = job["session_key"]
            job_title = (job.get("title") or job_title or "").strip()
            job_company = (job.get("company") or job_company or "").strip()
            job_location = (job.get("location") or job_location or "").strip()
            apply_url = job.get("apply_url") or job.get("job_url") or apply_url


    job_dir = RESUMES_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    jd_file = job_dir / "jd.txt"
    jd_file.write_text(job_description)
    resume_tex = job_dir / "resume.tex"
    resume_pdf = job_dir / "resume.pdf"
    playbook_already_sent = False

    if (
        not force_partyrock
        and resume_pdf.exists()
        and resume_tex.exists()
    ):
        # A resume was already produced for this job on some earlier
        # attempt (Start, then Cancel happened during/after filling, not
        # during tailoring) - Retry / Fill-with-resume shouldn't burn
        # another PartyRock generation for content that's already sitting
        # on disk. Tailor + fill sets force_partyrock and must re-run
        # PartyRock even when tex+pdf exist. (Upload-only PDF without tex
        # is handled earlier via resolve_job_resume_file.)
        pipeline_milestone(
            job_id,
            event="resume",
            detail="Reusing previously tailored resume (already on disk).",
            status="navigating",
            status_detail="Reusing previously tailored resume (already on disk). Navigating to apply URL.",
        )
        with _lock:
            with locked_jobs_for_write() as data:
                job = next((j for j in data["jobs"] if j["id"] == job_id), None)
                if job is not None:
                    job["resume_path"] = str(resume_pdf.relative_to(ROOT))
                    sync_job_resume_on_disk(job)
                    stamp_applied_email_if_missing(job)
                    job["updated_at"] = now_iso()
    elif (
        (fill_options or {}).get("compile_only")
        and resume_tex.exists()
        and not resume_pdf.exists()
    ):
        append_fill_activity(
            job_id,
            event="resume",
            detail=(
                "Orphan retry: resume.tex on disk — compiling to PDF "
                "(PartyRock skipped)."
            ),
            persist=True,
        )
        pipeline_milestone(
            job_id,
            event="pdf",
            detail="Orphan retry: compiling resume.tex (PartyRock skipped)…",
            status="tailoring",
            status_detail="Compiling resume.tex to PDF (PartyRock skipped)…",
        )
        if _pipeline_stop_if_aborted(job_id, "compile-only (before PDF compile)"):
            return
        compile_exit, compile_log = _run_subprocess_step(
            [TECTONIC_BIN, str(resume_tex)],
            f"tectonic_{job_id}.log", 120, track_key=session_key,
            activity_job_id=job_id,
        )
        compile_ok = compile_exit == 0 and resume_pdf.exists()
        _persist_compiled_resume_after_tectonic(
            job_id,
            resume_pdf=resume_pdf,
            compile_ok=compile_ok,
            compile_exit=compile_exit,
            compile_log=compile_log,
            resume_only=resume_only,
        )
        if not compile_ok:
            if _pipeline_stop_if_aborted(job_id, "compile-only PDF failure"):
                return
            if not _job_fill_aborted(job_id):
                log_name = Path(compile_log).name if compile_log else "tectonic.log"
                _patch_job(
                    job_id,
                    status="stuck",
                    status_detail=(
                        f"resume.tex was produced but tectonic failed to compile it "
                        f"(exit {compile_exit}, see {log_name})."
                    ),
                    question=(
                        f"Could not compile {resume_tex}. Check the log, fix LaTeX, Retry."
                    ),
                )
            return
        if _pipeline_stop_if_aborted(job_id, "compile-only (before page-fit)"):
            return
        pipeline_milestone(
            job_id,
            event="pdf",
            detail="Fitting resume within two pages…",
            status_detail="Fitting resume within two pages…",
        )
        fit_exit, fit_log = _run_subprocess_step(
            [PYTHON_BIN, "-u", str(ROOT / "scripts" / "fit_resume_pages.py"), str(resume_tex)],
            f"fit_pages_{job_id}.log", 90, track_key=session_key,
            activity_job_id=job_id,
        )
        if fit_exit != 0:
            append_fill_activity(
                job_id,
                event="pdf",
                detail=f"Page-fit best-effort exit={fit_exit} (continuing). See {fit_log.name}",
            )
            print(f"warn: fit_resume_pages.py exit={fit_exit} for {job_id} - see {fit_log}")
        else:
            append_fill_activity(
                job_id, event="pdf", detail="Resume PDF ready (≤2 pages or best effort).",
            )
    else:
        # Each run opens its own PartyRock CDP tab (partyrock_tabs.py); parallel
        # tailor across jobs is allowed. The tab closes after resume collection.
        pipeline_milestone(
            job_id,
            event="partyrock",
            detail=f"Opening PartyRock ({pr_mode}): {pr_url}",
            status="tailoring",
            status_detail=f"Opening PartyRock ({pr_mode}): {pr_url}",
        )
        if _pipeline_stop_if_aborted(job_id, "PartyRock browser open"):
            return
        try:
            # PR2-002: fail loud when CDP cannot start (not warn-only).
            _ensure_openclaw_managed_browser(required=True)
        except RuntimeError as e:
            # PR2-003: replace stale "Opening PartyRock…" with actionable stuck.
            if not _job_fill_aborted(job_id):
                _patch_job(
                    job_id,
                    status="stuck",
                    status_detail=(
                        f"PartyRock browser failed to start: {e}. "
                        "Fix: `./open_partyrock.sh` (Chrome for Testing + "
                        "OpenClaw CDP :18800), then Retry."
                    ),
                    question=(
                        "PartyRock CDP did not come up. Run `./open_partyrock.sh` "
                        "to re-auth/start CfT, then Retry. "
                        "Install CfT if needed: "
                        "python3 -m playwright install chromium"
                    ),
                )
            return
        # Re-tailor: drop any prior held tab for this job before opening a new one.
        try:
            close_job_partyrock_tab(job_id, job_dir)
        except Exception as e:
            print(f"warn: close prior PartyRock tab for {job_id}: {e}")
        if _pipeline_stop_if_aborted(job_id, "PartyRock tab prep"):
            return
        tailor_flag = "--test-mode" if test_mode else "--real"
        pipeline_milestone(
            job_id,
            event="partyrock",
            detail="Waiting on resume from PartyRock…",
            status_detail="Waiting on resume from PartyRock…",
        )
        tailor_cmd = [
            PYTHON_BIN, "-u", str(TAILOR_SCRIPT),
            "--jd-file", str(jd_file),
            "--title", job_title,
            "--company", job_company,
            "--location", job_location,
            "--out", str(resume_tex),
            "--timeout", str(TAILOR_TIMEOUT_S - 100),
            "--job-id", job_id,
            tailor_flag,
        ]
        tailor_exit, tailor_log = _run_subprocess_step(
            tailor_cmd,
            f"tailor_{job_id}.log", TAILOR_TIMEOUT_S, track_key=session_key,
            activity_job_id=job_id,
        )
        # Dashboard restart / wait-killed SIGTERM (-15) mid-PartyRock is common.
        # Retry the script once before agent fallback or stuck (resume_only).
        if (
            tailor_exit in (-15, -1)
            and not resume_tex.exists()
            and tailor_exit != FILL_ABORT_EXIT
            and not _job_fill_aborted(job_id)
        ):
            pipeline_milestone(
                job_id,
                event="partyrock",
                detail=(
                    f"PartyRock tailor interrupted (exit {tailor_exit}); "
                    "retrying once…"
                ),
                status_detail=(
                    f"PartyRock interrupted (exit {tailor_exit}) — retrying…"
                ),
            )
            if _pipeline_stop_if_aborted(job_id, "PartyRock tailor retry"):
                return
            try:
                close_job_partyrock_tab(job_id, job_dir)
            except Exception as e:
                print(f"warn: close PartyRock tab before retry for {job_id}: {e}")
            tailor_exit, tailor_log = _run_subprocess_step(
                tailor_cmd,
                f"tailor_{job_id}.log", TAILOR_TIMEOUT_S, track_key=session_key,
                activity_job_id=job_id,
            )

        if tailor_exit != 0 or not resume_tex.exists():
            if tailor_exit == FILL_ABORT_EXIT:
                _pipeline_stop_if_aborted(job_id, "PartyRock tailor (user abort)")
                return
            if _pipeline_stop_if_aborted(job_id, "PartyRock tailor failure"):
                return
            # Generate-resume-only: do not spawn the agent PartyRock fallback.
            # Agent turns thrash Whiskers/overlays, hit max-steps, and leave
            # jobs stuck without resume.tex — Retry Generate resume is clearer.
            if resume_only:
                detail = (
                    f"PartyRock generate-resume failed (exit {tailor_exit}). "
                    f"See {Path(tailor_log).name}. Use Retry or open "
                    "./open_partyrock.sh then Retry."
                )
                append_fill_activity(job_id, event="error", detail=detail)
                if not _job_fill_aborted(job_id):
                    _patch_job(
                        job_id,
                        status="stuck",
                        status_detail=detail,
                        question=(
                            "Generate resume failed in PartyRock. Check the tailor "
                            "log / PartyRock tab, then Retry or Skip."
                        ),
                    )
                return
            # Used to also tell the agent to "continue the pipeline: fill the
            # application" in this same message - that handed the ENTIRE rest
            # of the job (compile, page-fit, address-pick, fill) to the agent
            # unsupervised, at full agent-token cost, with no server
            # checkpoint in between. Observed live on a real run: the agent
            # ended up re-deriving pick_address.py's whole job itself (cat-ing
            # all of addresses.json and writing an ad-hoc picker) because nothing
            # here ever got a chance to inject the pre-computed address for it.
            # Now the agent's job is narrowly just "produce resume.tex" - the
            # server checks for that file below and, if it's there, falls
            # through into the exact same compile/fit/address/fill pipeline the
            # happy path already uses, instead of leaving the agent to
            # improvise all of it.
            pipeline_milestone(
                job_id,
                event="partyrock",
                detail=(
                    f"Automated PartyRock tailor failed (exit {tailor_exit}). "
                    "Falling back to agent for resume.tex only."
                ),
                status_detail=(
                    f"PartyRock script failed (exit {tailor_exit}); "
                    "agent producing resume.tex manually."
                ),
            )
            if _pipeline_stop_if_aborted(job_id, "PartyRock agent fallback"):
                return
            run_agent_message(
                session_key,
                playbook_preamble() +
                f"Automated resume tailoring failed (scripts/tailor_resume.py "
                f"exited {tailor_exit}, see {tailor_log}). Follow PLAYBOOK.md's "
                "manual PartyRock steps instead: run `./open_partyrock.sh` "
                f"(OpenClaw Chrome-for-Testing, CDP :18800, shared login — "
                f"NOT a generic IDE/browser tool) for mode {pr_mode}, open "
                f"{pr_url}, paste the job description with leading "
                f"`Role Title: {job_title or 'Unknown'}`, "
                f"`Company: {job_company or 'Unknown'}`, and "
                f"`Location: {job_location or 'Unknown'}` lines, wait for it "
                "to finish, and "
                f"save the resulting LaTeX to {resume_tex}. Do NOT compile it "
                "yourself, do NOT pick a mailing address, do NOT proceed to "
                "filling the application, and do NOT log to the Excel tracker - "
                "just save that one file, then call update_job.py with "
                "--status-detail 'Manual tailoring done, handing back to "
                "pipeline.' and end your turn. The rest of the pipeline "
                "(compile, page-fit, address-pick, fill) resumes automatically "
                "once you do.",
                timeout_s=1800,
            )
            playbook_already_sent = True
            if not resume_tex.exists():
                # DASH2-004: agent fallback left no tex — force stuck so the
                # job does not sit in tailoring forever with no question.
                append_fill_activity(
                    job_id,
                    event="error",
                    detail="Manual PartyRock fallback did not produce resume.tex — stopping.",
                )
                if not _job_fill_aborted(job_id):
                    _patch_job(
                        job_id,
                        status="stuck",
                        status_detail=(
                            "Manual PartyRock fallback did not produce resume.tex."
                        ),
                        question=(
                            f"Agent PartyRock fallback finished without writing "
                            f"{resume_tex}. Check Live Activity / PartyRock, then "
                            "Retry or Skip."
                        ),
                    )
                return
            # else: fall through into the same compile/fit/address/fill steps
            # below, exactly as if scripts/tailor_resume.py had succeeded.
        else:
            append_fill_activity(
                job_id,
                event="partyrock",
                detail=f"resume.tex ready ({resume_tex.name}) — starting PDF compile.",
                persist=True,
            )
            pipeline_milestone(
                job_id,
                event="partyrock",
                detail="Collected resume from PartyRock",
                status_detail="Collected resume from PartyRock. Converting to PDF…",
            )

        # DASH2-018: Cancel / stale gen after PartyRock must not start compile/fit.
        if _pipeline_stop_if_aborted(job_id, "PartyRock gather (before PDF compile)"):
            return

        pipeline_milestone(
            job_id,
            event="pdf",
            detail="Converting resume to PDF (tectonic)…",
            status_detail="Converting resume to PDF…",
        )
        compile_exit, compile_log = _run_subprocess_step(
            [TECTONIC_BIN, str(resume_tex)],
            f"tectonic_{job_id}.log", 120, track_key=session_key,
            activity_job_id=job_id,
        )

        compile_ok = compile_exit == 0 and resume_pdf.exists()
        _persist_compiled_resume_after_tectonic(
            job_id,
            resume_pdf=resume_pdf,
            compile_ok=compile_ok,
            compile_exit=compile_exit,
            compile_log=compile_log,
            resume_only=resume_only,
        )

        if not compile_ok:
            if _pipeline_stop_if_aborted(job_id, "PDF compile failure"):
                return
            append_fill_activity(
                job_id,
                event="error",
                detail=f"PDF compile failed (exit {compile_exit}). See {compile_log.name}",
            )
            run_agent_message(
                session_key,
                (playbook_preamble() if not playbook_already_sent else "") +
                f"{resume_tex} was produced but tectonic failed to compile it "
                f"(see {compile_log}). Read the .tex file, fix the LaTeX error, and "
                f"recompile with tectonic so {resume_pdf} exists. "
                "Do NOT fill the application, do NOT pick an address, and do NOT "
                "set ready_for_review — only fix tex→pdf, then end your turn. "
                "The server resumes the pipeline after compile succeeds.",
                timeout_s=1800,
            )
            # Resume pipeline only if agent produced a PDF; else stay stuck.
            if resume_pdf.exists() and not _job_fill_aborted(job_id):
                _persist_compiled_resume_after_tectonic(
                    job_id,
                    resume_pdf=resume_pdf,
                    compile_ok=True,
                    compile_exit=0,
                    compile_log=compile_log,
                    resume_only=resume_only,
                )
                append_fill_activity(
                    job_id,
                    event="pdf",
                    detail="PDF compile recovered after agent tex fix — resuming pipeline.",
                )
            else:
                if not _job_fill_aborted(job_id):
                    _patch_job(
                        job_id,
                        status="stuck",
                        status_detail=(
                            f"Tectonic still failing after agent fix attempt "
                            f"(see {compile_log.name})."
                        ),
                        question=(
                            f"Could not compile {resume_tex}. Check the log, fix LaTeX, Retry."
                        ),
                    )
                return

        # Best-effort: shrink layout (margin/line-spacing only, never content -
        # see scripts/fit_resume_pages.py) if the resume ran past 2 pages. A
        # nonzero exit here just means it stayed over 2 pages at the tightest
        # tested layout - not worth stalling the pipeline over, so this is
        # logged, not treated as a hard failure.
        # DASH2-018: re-check abort after compile before page-fit / publish.
        if _pipeline_stop_if_aborted(job_id, "PDF compile (before page-fit)"):
            return
        pipeline_milestone(
            job_id,
            event="pdf",
            detail="Fitting resume within two pages…",
            status_detail="Fitting resume within two pages…",
        )
        fit_exit, fit_log = _run_subprocess_step(
            [PYTHON_BIN, "-u", str(ROOT / "scripts" / "fit_resume_pages.py"), str(resume_tex)],
            f"fit_pages_{job_id}.log", 90, track_key=session_key,
            activity_job_id=job_id,
        )
        if fit_exit != 0:
            append_fill_activity(
                job_id,
                event="pdf",
                detail=f"Page-fit best-effort exit={fit_exit} (continuing). See {fit_log.name}",
            )
            print(f"warn: fit_resume_pages.py exit={fit_exit} for {job_id} - see {fit_log}")
        else:
            append_fill_activity(
                job_id, event="pdf", detail="Resume PDF ready (≤2 pages or best effort).",
            )

    # Permanent user-facing copy for Command Center Documents/Resumes
    # (symlink → resumes/by_company/). After fit so the published PDF is final.
    published_name = None
    if resume_pdf.exists():
        with _lock:
            with locked_jobs_for_write() as data:
                job = next((j for j in data["jobs"] if j["id"] == job_id), None)
                if job is not None:
                    pub = _publish_resume_by_company(job, resume_pdf, data)
                    job["updated_at"] = now_iso()
                    if pub is not None:
                        published_name = pub.name
                    else:
                        published_name = conventional_resume_filename(job) or None
        if published_name is not None:
            append_fill_activity(
                job_id,
                event="resume",
                detail=f"Published resume → {published_name}",
            )

    if resume_only:
        if resume_pdf.exists():
            _complete_resume_only(
                job_id, test_mode=test_mode, resume_label=published_name
            )
        else:
            pipeline_milestone(
                job_id,
                event="error",
                detail="Generate resume only: no PDF produced.",
                status="stuck",
                status_detail=(
                    f"{_fill_mode_prefix(test_mode)} Generate resume only failed — "
                    "no PDF on disk."
                ),
            )
        return

    # The browser tool's file-upload only accepts paths under
    # ~/.openclaw/media/inbound - observed live, the agent tried uploading
    # resumes/<id>/resume.pdf directly, got "Invalid path: must stay within
    # inbound media directory", and burned a retry round-trip copying it
    # itself before every single fill turn. Doing that copy here instead
    # means the agent is never handed a path it can't actually use.
    INBOUND_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    if published_name:
        inbound_resume = INBOUND_MEDIA_DIR / published_name
        shutil.copyfile(resume_pdf, inbound_resume)
    _cleanup_old_inbound_resumes()

    # -----------------------------------------------------------------
    # After PartyRock + PDF: open apply_url via Playwright fast_fill.
    # Test Mode → prepare_dummy_run. Real → prepare_real_run (shared policy
    # + unique identity). Flash ON for both (same leftover quality as dummy).
    # Never agent browser fill here — that hung on Ashby/Bumble (analyze
    # forever / SIGTERM → status stuck at navigating).
    # Tailored PDF kept on disk; real fill uses it via --job-id.
    # -----------------------------------------------------------------
    apply_url_s = (apply_url or "").strip()
    prefix = _fill_mode_prefix(test_mode)
    if not apply_url_s:
        pipeline_milestone(
            job_id,
            event="error",
            detail="Tailor done but job has no apply_url — cannot start fill.",
            status="stuck",
            status_detail=(
                f"{prefix} Resume tailored, but no apply_url/job_url on this "
                "job — fill skipped."
            ),
        )
        return

    # Real mode (incl. skip-PartyRock): pick mailing address once and hand it
    # to fast_fill via FASTFILL_ADDRESS_TEXT — deterministic by job_id.
    address_text: str | None = None
    if not test_mode:
        address_text = _ensure_fill_address(job_id, job_location=job_location)
        if address_text is None:
            # Fall back to pick_address.py subprocess with --job-id seed.
            addr_exit, addr_log = _run_subprocess_step(
                [
                    PYTHON_BIN,
                    "-u",
                    str(ROOT / "scripts" / "pick_address.py"),
                    str(resume_tex if resume_tex.exists() else resume_pdf),
                    "--location",
                    job_location,
                    "--job-id",
                    job_id,
                ],
                f"pick_address_{job_id}.log", 15, track_key=session_key,
                activity_job_id=job_id,
            )
            if addr_exit == 0:
                try:
                    pick = json.loads(Path(addr_log).read_text(encoding="utf-8"))
                    address_text = _format_address_pick(pick)
                    if address_text:
                        _patch_job(job_id, applied_address=address_text)
                        append_fill_activity(
                            job_id,
                            event="address",
                            detail=f"Mailing address for fill: {address_text}",
                        )
                except Exception as e:
                    print(
                        f"warn: could not parse pick_address output for {job_id}: {e}"
                    )
            else:
                print(
                    f"warn: pick_address.py exit={addr_exit} for {job_id} - "
                    f"see {addr_log}; prepare_real_run will retry"
                )

    mode_bit = "dummy" if test_mode else "real profile"
    # Same Flash default as Fast fill button (ON unless env/payload disables).
    start_flash = _dummy_fill_flash_requested(fill_options)
    pipeline_milestone(
        job_id,
        event="fill",
        detail=f"Opening apply URL for fast_fill ({mode_bit}): {apply_url_s[:120]}",
        status="navigating",
        status_detail=(
            f"{prefix} Opening apply URL via Playwright fast_fill "
            f"(headed, {mode_bit}"
            f"{', flash ON' if start_flash else ''}). Never submits. "
            f"{apply_url_s[:160]}"
        ),
    )
    # headed=True so the form is visible for review. The separate PartyRock
    # target has already closed after resume collection.
    # Flash / captcha-wait / hold-open / refill identical for dummy and real.
    if _pipeline_stop_if_aborted(job_id, "fast_fill launch"):
        return
    run_hybrid_fill_dummy(
        job_id,
        test_mode=test_mode,
        headed=True,
        flash_leftovers=start_flash,
        restore_status=fill_restore,
        preserve_activity=True,
        address_text=address_text,
        fill_run_gen=fill_run_gen,
    )


def run_agent_message(session_key: str, message: str, timeout_s: int = 1200,
                       thinking: str = "medium") -> None:
    """Run an agent turn, tracking the process so it can be cancelled.

    Default thinking level is "medium", not the model/provider's own
    default (observed as "high" in request-shaping logs). Most turns here
    are routine field-fill/status-update decisions, not genuinely hard
    reasoning problems - "high" burns meaningfully more reasoning tokens
    per call for no real benefit on those, and at hundreds/thousands of
    jobs that difference adds up. Pass thinking="high" explicitly for a
    specific call if it's dealing with something that actually needs it."""
    turn_start = time.monotonic()
    # OpenClaw-free: the turn is a direct DeepSeek tool-loop run in-process by
    # agent_runner (no `openclaw agent` subprocess). It writes the same human
    # log here plus a structured events file for the reconcile loop / activity
    # feed. Graceful degradation: with no DEEPSEEK_API_KEY (or a loop that
    # can't proceed) it returns a non-zero exit and the block below surfaces
    # the job as `stuck` for a human — exactly the old "exit 127" behavior.
    ROOT.joinpath("logs").mkdir(exist_ok=True)
    log_name = session_key.rsplit(":", 1)[-1]
    log_path = ROOT / "logs" / f"agent_turn_{log_name}.log"
    # Truncate the human log at the start of each turn (Popen used mode "w").
    try:
        log_path.write_text("")
    except OSError:
        pass
    # Cross-process backstop for the double-start guarantee (in-process
    # tracking via agent_runner.active_turn_keys() is primary).
    with run_guard.session_lock(session_key):
        exit_code = agent_runner.run_turn(
            session_key, message,
            log_path=log_path, timeout_s=timeout_s, thinking=thinking,
        )
    _log_timing(f"agent_turn[{log_name}]", time.monotonic() - turn_start, f"exit={exit_code}")
    if exit_code != 0:
        # Surface silent CLI failures (e.g. missing node → 127) into any
        # job activity buffer that shares this session key's job id suffix.
        # Also fail honestly: never leave navigating/filling/tailoring forever
        # after SIGTERM/timeout (Bumble Ashby hung → exit 143, status stuck
        # at navigating until manual Cancel).
        try:
            hint = ""
            try:
                hint = (log_path.read_text(encoding="utf-8", errors="replace") or "")[:200]
            except Exception:
                pass
            job_id_guess = log_name.removeprefix("job-") if log_name.startswith("job-") else ""
            detail = (
                f"Agent turn exited {exit_code}"
                + (f": {hint.strip()}" if hint.strip() else "")
            )[:500]
            if job_id_guess:
                append_fill_activity(
                    job_id_guess,
                    event="error",
                    detail=detail,
                )
                with _lock:
                    with locked_jobs_for_write() as data:
                        job = next(
                            (j for j in data["jobs"] if j["id"] == job_id_guess), None
                        )
                        if job is not None and job.get("status") in IN_PROGRESS_STATUSES:
                            job["status"] = "stuck"
                            job["status_detail"] = (
                                f"Agent fill aborted (exit {exit_code}). "
                                "Never submitted. Retry Start or use Fast fill."
                            )[:500]
                            job["updated_at"] = now_iso()
        except Exception:
            pass


def abort_gateway_session(session_key: str) -> None:
    """Cancel a running agent turn for this session key.

    OpenClaw-free: turns run in-process, so we simply signal the runner's
    per-key cancel event (checked between tool steps), replacing the old
    OPENCLAW_DIRECT_ABORT trick of connecting a throwaway client. No-op if no
    turn is currently running on the key. (Name kept for call sites.)"""
    try:
        agent_runner.cancel_turn(session_key)
    except Exception as e:
        print(f"warn: abort_gateway_session failed: {e}")


_TAIL_LINE_RE = re.compile(
    r"^(?P<time>\d\d:\d\d:\d\d)\s+(?P<event>\S+)\s+\S+\s*(?P<detail>.*)$"
)


def _read_continuous_poll_pid() -> int | None:
    try:
        raw = CONTINUOUS_POLL_PID_FILE.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        pid = int(raw)
        return pid if pid > 0 else None
    except (OSError, ValueError):
        return None


def _systemd_jobhunter_poll_enabled() -> bool:
    """True when the WSL system unit is enabled (canonical poller)."""
    try:
        r = subprocess.run(
            ["systemctl", "is-enabled", "--quiet", "jobhunter-poll.service"],
            timeout=2,
        )
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _systemd_jobhunter_poll_pid() -> int | None:
    """PID of system ``jobhunter-poll.service`` if active (canonical WSL poller)."""
    try:
        out = subprocess.check_output(
            ["systemctl", "show", "-p", "MainPID", "--value", "jobhunter-poll.service"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
        pid = int((out or "0").strip() or 0)
    except (OSError, ValueError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None
    if pid > 0 and _pid_is_alive(pid):
        return pid
    return None


def _find_orphan_continuous_poll_pid() -> int | None:
    """Locate a live continuous_poll.py when the supervised pid file is missing.

    Never returns the systemd ``jobhunter-poll`` MainPID — that process is owned
    by systemctl and must not be adopted/killed by the dashboard helper.
    """
    systemd_pid = _systemd_jobhunter_poll_pid()
    from jobhunter.platform.process import pids_matching

    for pid in pids_matching("scripts/continuous_poll.py"):
        if systemd_pid is not None and pid == systemd_pid:
            continue
        if pid > 0 and _pid_is_alive(pid):
            return pid
    return None


def _cleanup_continuous_poll_stale_files() -> None:
    """Remove pid file when the supervised loop is not alive."""
    pid = _read_continuous_poll_pid()
    if pid is not None and _pid_is_alive(pid):
        return
    # Recover if poller survived a dashboard restart without rewriting the pid file.
    orphan = _find_orphan_continuous_poll_pid()
    if orphan is not None:
        try:
            CONTINUOUS_POLL_PID_FILE.parent.mkdir(parents=True, exist_ok=True)
            CONTINUOUS_POLL_PID_FILE.write_text(str(orphan), encoding="utf-8")
        except OSError:
            pass
        return
    try:
        CONTINUOUS_POLL_PID_FILE.unlink(missing_ok=True)
    except OSError:
        pass


def _poll_pid_uptime_s(pid: int | None) -> float | None:
    """Elapsed seconds for a live poll PID (best-effort via ``ps -o etimes``)."""
    if not pid:
        return None
    try:
        out = subprocess.check_output(
            ["ps", "-p", str(int(pid)), "-o", "etimes="],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if not out:
            return None
        return float(out.split()[0])
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return None


def _continuous_poll_health_snapshot() -> dict:
    """Cheap state-file snapshot for POLL hover (no due-scheduler work)."""
    out: dict = {
        "poll_started_at": None,
        "state_updated_at": None,
        "unit_count": 0,
        "source_count": 0,
        "open_circuits": [],
        "adzuna_us": None,
        "adzuna": None,
        "ats_due_count": None,
    }
    try:
        if not CONTINUOUS_POLL_STATE_FILE.is_file():
            return out
        raw = json.loads(CONTINUOUS_POLL_STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return out
        out["poll_started_at"] = raw.get("started_at")
        out["state_updated_at"] = raw.get("updated_at")
        units = raw.get("units") if isinstance(raw.get("units"), dict) else {}
        sources = raw.get("sources") if isinstance(raw.get("sources"), dict) else {}
        out["unit_count"] = len(units)
        out["source_count"] = len(sources)
        now = datetime.now(timezone.utc)
        due = 0
        circuits: list[dict] = []
        for uid, rec in units.items():
            if not isinstance(rec, dict):
                continue
            nd = _parse_poll_ts(rec.get("next_due_at"))
            if nd is not None and nd <= now:
                due += 1
            cu = _parse_poll_ts(rec.get("circuit_open_until"))
            if cu is not None and cu > now:
                circuits.append({
                    "id": str(uid),
                    "kind": "unit",
                    "reason": rec.get("circuit_reason"),
                    "until": rec.get("circuit_open_until"),
                })
        for sid, rec in sources.items():
            if not isinstance(rec, dict):
                continue
            nd = _parse_poll_ts(rec.get("next_due_at") or rec.get("due_at"))
            if nd is not None and nd <= now:
                due += 1
            cu = _parse_poll_ts(rec.get("circuit_open_until"))
            if cu is not None and cu > now:
                circuits.append({
                    "id": str(sid),
                    "kind": "source",
                    "reason": rec.get("circuit_reason"),
                    "until": rec.get("circuit_open_until"),
                })
            if sid in ("adzuna_us", "adzuna"):
                out[sid] = {
                    "last_checked_at": rec.get("last_checked_at"),
                    "last_exit_code": rec.get("last_exit_code"),
                    "runs": rec.get("runs"),
                    "circuit_open_until": rec.get("circuit_open_until"),
                    "circuit_reason": rec.get("circuit_reason"),
                    "outcome": rec.get("outcome"),
                }
        out["ats_due_count"] = due
        out["open_circuits"] = circuits[:12]
        out["adzuna_term_idx"] = raw.get("adzuna_term_idx")
    except Exception as e:
        print(f"warn: continuous poll health snapshot failed: {e}")
    return out


def continuous_poll_status(*, schedule_heal: bool = True) -> dict:
    """Return supervised continuous poll process state for the dashboard."""
    if schedule_heal:
        try:
            _schedule_stale_catchup_heal_if_needed()
        except Exception as e:
            print(f"warn: stale catch-up heal schedule failed: {e}")
        try:
            _schedule_poll_wedge_heal_if_needed()
        except Exception as e:
            print(f"warn: poll wedge heal schedule failed: {e}")
    _cleanup_continuous_poll_stale_files()
    systemd_pid = _systemd_jobhunter_poll_pid()
    pid = _read_continuous_poll_pid()
    running = (pid is not None and _pid_is_alive(pid)) or systemd_pid is not None
    pause = _read_continuous_poll_discovery_pause()
    discovery_running = _discovery_running_blocks_poll()
    orch = _poll_orchestrator.read_orchestrator(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
    fields = _poll_orchestrator.status_fields(orch)
    catchup = bool(fields.get("catchup")) or (_catchup_active and discovery_running)
    live_pid = systemd_pid or (pid if (pid is not None and _pid_is_alive(pid)) else None)
    health = _continuous_poll_health_snapshot()
    return {
        "running": running or catchup,
        "pid": live_pid,
        "uptime_s": _poll_pid_uptime_s(live_pid) if live_pid else None,
        # True only when Discover forced poll OFF (restore intent on disk).
        "paused_for_discovery": bool(pause.get("active")) and not catchup,
        "restore_after_discovery": bool(pause.get("restore")) if pause.get("active") else False,
        # True while any discovery session is running (blocks poll start).
        "discovery_running": discovery_running,
        **fields,
        "catchup": catchup,
        "state_updated_at": health.get("state_updated_at"),
        "poll_started_at": health.get("poll_started_at"),
        "ats_due_count": health.get("ats_due_count"),
        "open_circuits": health.get("open_circuits") or [],
    }


def _discovery_running_blocks_poll() -> bool:
    """True while Discover (or any discovery session) owns the pipeline."""
    with _discovery_lock:
        return bool(_discovery_state.get("running"))


def _read_continuous_poll_discovery_pause() -> dict:
    """Load Discover↔poll pause intent from disk (survives dashboard restart)."""
    return _poll_discovery_pause.read_pause_file(CONTINUOUS_POLL_DISCOVERY_PAUSE_FILE)


def _write_continuous_poll_discovery_pause(*, active: bool, restore: bool) -> dict:
    return _poll_discovery_pause.write_pause_file(
        CONTINUOUS_POLL_DISCOVERY_PAUSE_FILE,
        active=active,
        restore=restore,
        now_iso=now_iso,
        warn=print,
    )


def _pause_continuous_poll_for_discovery() -> dict:
    """Force continuous poll OFF for Discover; remember prior ON/OFF for restore.

    Idempotent: if already paused for Discover, keep the existing restore flag
    (do not treat the already-stopped process as "was off").
    """
    existing = _read_continuous_poll_discovery_pause()
    if existing.get("active"):
        # Ensure poll is still stopped while Discover owns the pipeline.
        status = continuous_poll_status()
        if status.get("running"):
            _stop_continuous_poll_supervised()
        return existing
    was_running = bool(continuous_poll_status().get("running"))
    if was_running:
        body, code = _stop_continuous_poll_supervised()
        if code >= 400:
            print(f"warn: stop continuous poll for Discover failed: {body}")
    return _write_continuous_poll_discovery_pause(active=True, restore=was_running)


def _restore_continuous_poll_after_discovery() -> dict:
    """After Discover finishes, turn continuous poll back ON only if it was ON."""
    pause = _read_continuous_poll_discovery_pause()
    if not pause.get("active"):
        return {"ok": True, "restored": False, "reason": "not paused"}
    restore = bool(pause.get("restore"))
    _write_continuous_poll_discovery_pause(active=False, restore=False)
    if not restore:
        return {"ok": True, "restored": False, "reason": "was off"}
    if _discovery_running_blocks_poll():
        # Another Discover started before we restored — re-arm pause as ON.
        _write_continuous_poll_discovery_pause(active=True, restore=True)
        return {"ok": True, "restored": False, "reason": "discovery still running"}
    body, code = _start_continuous_poll_supervised()
    if code == 409 and body.get("error") == "already running":
        return {"ok": True, "restored": True, "already_running": True, **body}
    if code >= 400:
        print(f"warn: restore continuous poll after Discover failed: {body}")
        return {"ok": False, "restored": False, "error": body.get("error"), **body}
    return {"ok": True, "restored": True, **body}


def _reconcile_continuous_poll_discovery_pause() -> None:
    """If pause file is orphaned (Discover not running), restore or clear it."""
    pause = _read_continuous_poll_discovery_pause()
    if not pause.get("active"):
        return
    if _discovery_running_blocks_poll() or is_session_running(DISCOVERY_SESSION_KEY):
        # Ensure poll stays off while Discover owns the pipeline.
        if continuous_poll_status().get("running"):
            _stop_continuous_poll_supervised()
        return
    try:
        _restore_continuous_poll_after_discovery()
    except Exception as e:
        print(f"warn: reconcile continuous poll discovery pause failed: {e}")


def _continuous_poll_mod():
    import continuous_poll as cp  # noqa: E402
    return cp


def continuous_poll_sources_payload() -> dict:
    """GET /api/continuous-poll/sources — current per-source ON/OFF map."""
    return _continuous_poll_mod().poll_sources_api_get()


def save_continuous_poll_sources(payload: dict | None) -> dict:
    """POST/PATCH /api/continuous-poll/sources — set one or all sources."""
    return _continuous_poll_mod().poll_sources_api_save(payload)


def _poll_hhmm(ts: str | None) -> str:
    """Format ISO ts as local HH:MM for compact activity lines."""
    if not ts:
        return "--:--"
    try:
        raw = str(ts).strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local = dt.astimezone()
        return local.strftime("%H:%M")
    except Exception:
        return str(ts)[11:16] if len(str(ts)) >= 16 else "--:--"


def _poll_source_from_unit(unit_id: str | None, platform: str | None = None) -> str | None:
    if platform:
        return str(platform).strip() or None
    uid = str(unit_id or "").strip()
    if not uid:
        return None
    if ":" in uid:
        return uid.split(":", 1)[0] or None
    return uid or None


def _parse_poll_ts(ts: str | None) -> datetime | None:
    """Parse poll metrics ISO timestamp to aware UTC datetime."""
    if not ts:
        return None
    try:
        raw = str(ts).strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _count_poll_requests(
    metrics_rows: list[dict],
    *,
    now: datetime | None = None,
    window_s: float = 600.0,
) -> dict:
    """Count ``type=request`` lines: total in rows + last ``window_s`` seconds.

    Also returns a per-source breakdown for future UI use.
    """
    now_dt = now or datetime.now(timezone.utc)
    cutoff = now_dt - timedelta(seconds=window_s)
    total = 0
    recent = 0
    by_source: dict[str, int] = {}
    by_source_10m: dict[str, int] = {}
    for row in metrics_rows:
        if row.get("type") != "request":
            continue
        total += 1
        src = _poll_source_from_unit(
            row.get("unit_id"), row.get("platform") or row.get("source_id")
        ) or row.get("host") or "unknown"
        src = str(src)
        by_source[src] = by_source.get(src, 0) + 1
        ts = _parse_poll_ts(row.get("ts"))
        if ts is not None and ts >= cutoff:
            recent += 1
            by_source_10m[src] = by_source_10m.get(src, 0) + 1
    return {
        "request_count_total": total,
        "request_count_10m": recent,
        "request_count_by_source": by_source,
        "request_count_by_source_10m": by_source_10m,
    }


def _format_poll_activity_line(row: dict) -> str | None:
    """Human-readable one-liner for the continuous-poll log window."""
    rtype = row.get("type")
    hhmm = _poll_hhmm(row.get("ts"))
    if rtype == "tick":
        scheduled = row.get("units_scheduled")
        if scheduled is None:
            scheduled = row.get("units_planned")
        completed = row.get("units_completed")
        if completed is None:
            completed = row.get("units_run")
        new_urls = row.get("new_urls")
        relevant = row.get("relevant_new")
        parts = [f"tick {scheduled if scheduled is not None else '?'} units"]
        if completed is not None:
            parts[0] = f"tick {completed}/{scheduled if scheduled is not None else '?'} units"
        extras = []
        if new_urls is not None:
            extras.append(f"{new_urls} new")
        if relevant is not None:
            extras.append(f"{relevant} relevant")
        if extras:
            parts.append(", ".join(extras))
        if row.get("discover_yielded"):
            parts.append("(yielded to Discover)")
        return f"{hhmm} {' · '.join(parts)}"
    if rtype == "board":
        src = _poll_source_from_unit(row.get("unit_id"), row.get("platform") or row.get("source_id"))
        unit = row.get("unit_id") or src or "?"
        # Prefer short label: greenhouse/okta over greenhouse:okta
        label = str(unit).replace(":", "/", 1) if unit else "?"
        outcome = row.get("outcome") or "unknown"
        bits = [f"{hhmm} {label} → {outcome}"]
        new_urls = row.get("new_urls")
        relevant = row.get("relevant_new")
        if outcome == "changed" and (new_urls is not None or relevant is not None):
            detail = []
            if new_urls is not None:
                detail.append(f"+{new_urls} new")
            if relevant is not None:
                detail.append(f"{relevant} relevant")
            if detail:
                bits.append(f"({', '.join(detail)})")
        return " ".join(bits)
    if rtype == "yield":
        status = row.get("discover_status") or "running"
        return f"{hhmm} yield → Discover ({status})"
    if rtype == "request":
        src = row.get("source_id") or row.get("platform") or row.get("host") or "request"
        status = row.get("status")
        err = row.get("error_type")
        if row.get("was_304"):
            return f"{hhmm} {src} → unchanged (304)"
        if err:
            return f"{hhmm} {src} → failed ({err})"
        if status:
            return f"{hhmm} {src} → HTTP {status}"
        return f"{hhmm} {src} → request"
    return None


def _compact_poll_event(row: dict) -> dict:
    """Strip bulky fields; keep UI-relevant keys only (no secrets)."""
    keep = (
        "type", "ts", "platform", "unit_id", "source_id", "outcome",
        "new_urls", "relevant_new", "urls_seen", "last_change_at",
        "tick_ms", "units_scheduled", "units_completed", "units_planned",
        "units_run", "discover_yielded", "discover_status", "host",
        "status", "was_304", "error_type", "url_class",
    )
    out = {k: row[k] for k in keep if k in row and row[k] is not None}
    return out


def continuous_poll_activity(*, limit: int = 80) -> dict:
    """Recent continuous-poll activity for the live dashboard panel.

    Combines ``logs/poll_metrics.jsonl`` (tick/board/yield + request summary)
    with recent unit/source updates from ``logs/continuous_poll_state.json``.
    """
    limit = max(10, min(int(limit or 80), 200))
    status = continuous_poll_status()

    metrics_rows: list[dict] = []
    # Large tail so request totals / 10m window stay accurate (file rotates ~10MB).
    metrics_scan_rows: list[dict] = []
    try:
        from poll_log import read_tail

        metrics_scan_rows = read_tail(POLL_METRICS_FILE, max_lines=50_000)
        metrics_rows = metrics_scan_rows[-max(limit * 4, 200):]
    except Exception:
        metrics_rows = []
        metrics_scan_rows = []

    request_counts = _count_poll_requests(metrics_scan_rows or metrics_rows)

    preferred: list[dict] = []
    request_summary: list[dict] = []
    for row in metrics_rows:
        rtype = row.get("type")
        if rtype in ("tick", "board", "yield", "scheduler_decision", "circuit"):
            preferred.append(row)
        elif rtype == "request":
            request_summary.append(row)

    # Prefer tick/board; fill remaining slots with a thin request sample.
    selected = preferred[-limit:]
    if len(selected) < limit and request_summary:
        need = limit - len(selected)
        # Keep only one request per host/status to avoid noise.
        seen_req: set[tuple] = set()
        thin: list[dict] = []
        for row in reversed(request_summary):
            key = (row.get("host"), row.get("status"), row.get("error_type"), row.get("source_id"))
            if key in seen_req:
                continue
            seen_req.add(key)
            thin.append(row)
            if len(thin) >= need:
                break
        selected = list(reversed(thin)) + selected
        selected = selected[-limit:]

    # Recent units/sources from state (board events may not be emitted yet).
    recent_units: list[dict] = []
    recent_sources: list[dict] = []
    state_updated_at = None
    try:
        if CONTINUOUS_POLL_STATE_FILE.is_file():
            raw_state = json.loads(
                CONTINUOUS_POLL_STATE_FILE.read_text(encoding="utf-8")
            )
            if isinstance(raw_state, dict):
                state_updated_at = raw_state.get("updated_at")
                units = raw_state.get("units") or {}
                if isinstance(units, dict):
                    scored: list[tuple[str, str, dict]] = []
                    for uid, rec in units.items():
                        if not isinstance(rec, dict):
                            continue
                        ts = rec.get("last_checked_at") or ""
                        if not ts:
                            continue
                        scored.append((str(ts), str(uid), rec))
                    scored.sort(key=lambda x: x[0], reverse=True)
                    for ts, uid, rec in scored[:40]:
                        platform = _poll_source_from_unit(uid)
                        recent_units.append({
                            "unit_id": uid,
                            "platform": platform,
                            "outcome": rec.get("outcome"),
                            "ts": ts,
                            "tier": rec.get("tier"),
                            "runs": rec.get("runs"),
                        })
                sources = raw_state.get("sources") or {}
                if isinstance(sources, dict):
                    src_scored: list[tuple[str, str, dict]] = []
                    for sid, rec in sources.items():
                        if not isinstance(rec, dict):
                            continue
                        ts = rec.get("last_checked_at") or ""
                        if not ts:
                            continue
                        src_scored.append((str(ts), str(sid), rec))
                    src_scored.sort(key=lambda x: x[0], reverse=True)
                    for ts, sid, rec in src_scored[:20]:
                        recent_sources.append({
                            "source_id": sid,
                            "outcome": rec.get("outcome"),
                            "ts": ts,
                            "last_exit_code": rec.get("last_exit_code"),
                            "runs": rec.get("runs"),
                        })
    except Exception:
        pass

    # Synthesize board-like lines from state when metrics lack board events.
    has_board = any(r.get("type") == "board" for r in selected)
    synthetic_boards: list[dict] = []
    if not has_board:
        for u in recent_units[:25]:
            synthetic_boards.append({
                "type": "board",
                "ts": u.get("ts"),
                "unit_id": u.get("unit_id"),
                "platform": u.get("platform"),
                "outcome": u.get("outcome") or "unknown",
                "relevant_new": None,
                "synthetic": True,
            })
        for s in recent_sources[:10]:
            synthetic_boards.append({
                "type": "board",
                "ts": s.get("ts"),
                "unit_id": s.get("source_id"),
                "platform": s.get("source_id"),
                "source_id": s.get("source_id"),
                "outcome": s.get("outcome") or (
                    "changed" if s.get("last_exit_code") == 0 else "unknown"
                ),
                "relevant_new": None,
                "synthetic": True,
            })

    display_rows = list(selected)
    if synthetic_boards:
        # Merge + sort by ts, keep last `limit`
        display_rows = sorted(
            display_rows + synthetic_boards,
            key=lambda r: str(r.get("ts") or ""),
        )[-limit:]

    lines: list[dict] = []
    for row in display_rows:
        text = _format_poll_activity_line(row)
        if not text:
            continue
        lines.append({
            "ts": row.get("ts"),
            "kind": row.get("type") or "event",
            "text": text,
            "source_id": _poll_source_from_unit(
                row.get("unit_id"), row.get("platform") or row.get("source_id")
            ),
            "outcome": row.get("outcome"),
            "synthetic": bool(row.get("synthetic")),
        })

    by_source: dict[str, int] = {}
    for row in display_rows:
        if row.get("type") not in ("board", "request") and not row.get("synthetic"):
            continue
        src = _poll_source_from_unit(
            row.get("unit_id"), row.get("platform") or row.get("source_id")
        )
        if not src:
            continue
        by_source[src] = by_source.get(src, 0) + 1
    for u in recent_units[:20]:
        src = u.get("platform")
        if src:
            by_source[src] = by_source.get(src, 0) + 1

    # Last outcome / unit / tick from newest preferred data.
    last_tick_at = None
    last_unit = None
    last_source = None
    last_outcome = None
    new_urls = None
    relevant_new = None
    for row in reversed(display_rows):
        if row.get("type") == "tick" and last_tick_at is None:
            last_tick_at = row.get("ts")
        if row.get("type") == "board" and last_unit is None:
            last_unit = row.get("unit_id")
            last_source = _poll_source_from_unit(
                row.get("unit_id"), row.get("platform") or row.get("source_id")
            )
            last_outcome = row.get("outcome")
            if row.get("new_urls") is not None:
                new_urls = row.get("new_urls")
            if row.get("relevant_new") is not None:
                relevant_new = row.get("relevant_new")
        if last_tick_at and last_unit:
            break
    if last_tick_at is None and state_updated_at:
        last_tick_at = state_updated_at
    if last_unit is None and recent_units:
        last_unit = recent_units[0].get("unit_id")
        last_source = recent_units[0].get("platform")
        last_outcome = recent_units[0].get("outcome")

    active_sources = sorted(by_source.keys(), key=lambda s: (-by_source[s], s))[:12]

    health = _continuous_poll_health_snapshot()
    # Prefer activity-derived state_updated_at when present.
    if state_updated_at and not health.get("state_updated_at"):
        health["state_updated_at"] = state_updated_at

    return {
        **status,
        "last_tick_at": last_tick_at,
        "last_source": last_source,
        "last_unit": last_unit,
        "last_outcome": last_outcome,
        "new_urls": new_urls,
        "relevant_new": relevant_new,
        "by_source": by_source,
        "active_sources": active_sources,
        "lines": lines[-limit:],
        "events": [_compact_poll_event(r) for r in selected[-min(40, limit):]],
        "recent_units": recent_units[:25],
        "state_updated_at": state_updated_at or health.get("state_updated_at"),
        "request_count_total": request_counts["request_count_total"],
        "request_count_10m": request_counts["request_count_10m"],
        "request_count_by_source": request_counts["request_count_by_source"],
        "request_count_by_source_10m": request_counts["request_count_by_source_10m"],
        "poll_started_at": health.get("poll_started_at"),
        "unit_count": health.get("unit_count"),
        "source_count": health.get("source_count"),
        "ats_due_count": health.get("ats_due_count"),
        "open_circuits": health.get("open_circuits") or [],
        "adzuna_us": health.get("adzuna_us"),
        "adzuna": health.get("adzuna"),
        "adzuna_term_idx": health.get("adzuna_term_idx"),
    }


def _backup_discovery_checkpoint(*, suffix: str = "heal") -> str | None:
    """Copy checkpoint aside before a heal/clear. Returns backup path or None."""
    try:
        if not DISCOVERY_CHECKPOINT_FILE.is_file():
            return None
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        safe = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(suffix or "heal")).strip("-") or "heal"
        dest = DISCOVERY_CHECKPOINT_FILE.with_name(
            f"{DISCOVERY_CHECKPOINT_FILE.name}.bak.{safe}.{stamp}"
        )
        dest.write_bytes(DISCOVERY_CHECKPOINT_FILE.read_bytes())
        return str(dest)
    except Exception as e:
        print(f"warn: checkpoint backup failed: {e}")
        return None


def _stranded_listing_dates(
    *,
    today: str | None = None,
    lookback_days: int | None = None,
) -> list[str]:
    """Calendar days to scan for stranded Discover listings (newest first)."""
    ck = None
    try:
        ck = _load_discovery_checkpoint()
    except Exception:
        ck = None
    anchor = str(
        today
        or (ck or {}).get("date")
        or _discovery_checkpoint_meta.get("date")
        or _today_local_iso()
    )
    try:
        base = datetime.fromisoformat(anchor[:10]).date()
    except ValueError:
        base = datetime.now().date()
        anchor = base.isoformat()
    n = STRANDED_LISTING_LOOKBACK_DAYS if lookback_days is None else max(0, int(lookback_days))
    days = [(base - timedelta(days=i)).isoformat() for i in range(n + 1)]
    # Always include checkpoint date even if outside lookback window.
    ck_day = str((ck or {}).get("date") or "").strip()
    if ck_day and ck_day not in days:
        days.append(ck_day)
    return days


def _merged_paths_for_stranded_day(
    day: str,
    *,
    merged_paths: set[str] | None = None,
    ck: dict | None = None,
) -> set[str]:
    """Merged listing keys for one day (checkpoint + multi-day stamp)."""
    if merged_paths is not None:
        raw_merged = set(merged_paths)
    else:
        raw_merged = set(_discovery_checkpoint_meta.get("merged_paths") or ())
        if isinstance(ck, dict) and str(ck.get("date") or "") == str(day):
            raw_merged |= set(ck.get("merged_paths") or ())
        try:
            stamp_path = LISTINGS_MERGED_STAMP_FILE
            if stamp_path.is_file():
                stamp = json.loads(stamp_path.read_text(encoding="utf-8"))
                if isinstance(stamp, dict):
                    by_date = stamp.get("by_date")
                    if isinstance(by_date, dict):
                        raw_merged |= set(by_date.get(str(day)) or ())
                    elif str(stamp.get("date") or "") == str(day):
                        # Legacy single-day stamp format.
                        raw_merged |= set(stamp.get("merged_paths") or ())
        except Exception:
            pass
    return {listing_path_key(p) for p in raw_merged}


def _collect_stranded_listing_pairs(
    *,
    today: str | None = None,
    merged_paths: set[str] | None = None,
    lookback_days: int | None = None,
) -> tuple[str, list[tuple[str, Path]]]:
    """Discover listing files that still need ingest (orphans + unmerged).

    Scans today plus ``STRANDED_LISTING_LOOKBACK_DAYS`` prior days so day-roll
    cannot strand yesterday's qualified/raw listings (e.g. Sep 2 after Sep 3).
    """
    ck = None
    try:
        ck = _load_discovery_checkpoint()
    except Exception:
        ck = None
    days = _stranded_listing_dates(today=today, lookback_days=lookback_days)
    primary = days[0] if days else _today_local_iso()
    enabled = _discovery_enabled_set() or set(DISCOVERY_SOURCE_IDS)
    pending: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for day in days:
        merged = _merged_paths_for_stranded_day(
            day, merged_paths=merged_paths, ck=ck if isinstance(ck, dict) else None,
        )
        orphans = scan_orphan_listings(
            LISTINGS_DIR,
            date=day,
            merged_paths=merged,
            enabled_ids=enabled,
        )
        for sid, path in orphans:
            key = listing_path_key(path)
            if key in seen or key in merged:
                continue
            pending.append((sid, path))
            seen.add(key)
        try:
            unmerged = _discovery_unmerged_nonempty_paths(date=day, merged_paths=merged)
        except Exception:
            unmerged = []
        for path_str in unmerged:
            path = Path(path_str)
            key = listing_path_key(path)
            if key in seen or key in merged:
                continue
            sid = path.name.replace(f"{day}-", "").replace(".json", "")
            if sid.startswith("adzuna-us"):
                sid = "adzuna_us"
            elif sid.startswith("adzuna-in"):
                sid = "adzuna"
            pending.append((sid, path))
            seen.add(key)
    return primary, pending


def _record_listings_merged_stamp(day: str, paths: list[Path] | list[str]) -> None:
    """Remember merged listing paths after heal (multi-day stamp)."""
    stamp_path = LISTINGS_MERGED_STAMP_FILE
    existing: dict = {}
    try:
        if stamp_path.is_file():
            raw = json.loads(stamp_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                existing = raw
    except Exception:
        existing = {}
    by_date: dict = {}
    if isinstance(existing.get("by_date"), dict):
        by_date = {
            str(k): list(v)
            for k, v in existing["by_date"].items()
            if isinstance(v, list)
        }
    # Migrate legacy single-day shape into by_date.
    legacy_day = str(existing.get("date") or "").strip()
    if legacy_day and legacy_day not in by_date:
        by_date[legacy_day] = list(existing.get("merged_paths") or [])
    merged = {listing_path_key(p) for p in (by_date.get(str(day)) or [])}
    merged |= {listing_path_key(p) for p in paths}
    by_date[str(day)] = sorted(merged)
    # Keep a rolling window so the stamp file cannot grow forever.
    keep_days = max(7, STRANDED_LISTING_LOOKBACK_DAYS + 2)
    try:
        ranked = sorted(by_date.keys(), reverse=True)
        by_date = {k: by_date[k] for k in ranked[:keep_days]}
    except Exception:
        pass
    payload = {
        "date": str(day),
        "merged_at": now_iso(),
        "merged_paths": by_date.get(str(day)) or [],
        "by_date": by_date,
    }
    try:
        stamp_path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(stamp_path, payload)
    except Exception as e:
        print(f"warn: listings merge stamp write failed: {e}")


def _nest_prune_reasons_from_settings() -> set[str]:
    """Enabled Nest reasons from prune_settings (never invent unresolved)."""
    try:
        settings = load_prune_settings()
        reasons = set(settings.get("reasons") or [])
    except Exception:
        reasons = set(AUTO_PRUNE_REASONS)
    # Safety: unresolved_apply_url only when explicitly present in settings.
    return {r for r in reasons if r in PRUNE_REASON_CODES}


def _run_post_ingest_cleanup(*, reason: str = "heal") -> dict:
    """After stranded merge: dedup_jobs then Nest prune (same as Discover end)."""
    out: dict = {"ok": True, "reason": reason}
    if _discovery_actively_running() or _discovery_running_blocks_poll():
        out["ok"] = False
        out["skipped"] = "discovery_running"
        return out
    try:
        exit_code, log_path = _run_subprocess_step(
            [PYTHON_BIN, "-u", str(ROOT / "scripts" / "dedup_jobs.py")],
            f"heal_dedup_jobs_{reason}.log",
            DEDUP_JOBS_TIMEOUT_S,
            track_key=f"{DISCOVERY_SESSION_KEY}:heal_dedup",
            log_parse_mode="dedup_jobs",
        )
        out["dedup_exit"] = exit_code
        out["dedup_log"] = str(log_path) if log_path else None
        if exit_code != 0:
            out["ok"] = False
            print(f"warn: post-ingest dedup_jobs exit={exit_code} ({log_path})")
    except Exception as e:
        out["ok"] = False
        out["dedup_error"] = str(e)
        print(f"warn: post-ingest dedup failed ({reason}): {e}")
    try:
        reasons = _nest_prune_reasons_from_settings()
        # Prefer Nest auto set when settings empty; still respect unresolved opt-in.
        if not reasons:
            reasons = set(AUTO_PRUNE_REASONS)
        summary = _run_prune_once({"reasons": sorted(reasons)}, manual=False)
        out["prune"] = summary
        print(
            f"coverage heal [{reason}]: post-ingest prune "
            f"moved={summary.get('moved')} by_reason={summary.get('by_reason') or {}}"
        )
    except Exception as e:
        out["ok"] = False
        out["prune_error"] = str(e)
        print(f"warn: post-ingest prune failed ({reason}): {e}")
    return out


def _ingest_stranded_listings(*, reason: str = "heal") -> dict:
    """Merge recent unmerged Discover listing files (never strands on timeout).

    Uses the same ``_batch_merge_listings`` path as Discover completion.
    Safe while Discover is *not* actively owning the pipeline.
    Scans today + ``STRANDED_LISTING_LOOKBACK_DAYS`` prior days.
    """
    if _discovery_actively_running() or _discovery_running_blocks_poll():
        return {"ok": False, "reason": "discovery_running", "merged": 0, "paths": []}
    try:
        day, pending = _collect_stranded_listing_pairs()
    except Exception as e:
        return {"ok": False, "error": str(e), "merged": 0, "paths": [], "reason": reason}
    if not pending:
        return {"ok": True, "reason": "none", "merged": 0, "paths": [], "date": day}

    skip_file = ROOT / "logs" / "tracked-companies-skip.json"
    if not skip_file.exists():
        try:
            skip_file.parent.mkdir(parents=True, exist_ok=True)
            skip_file.write_text("[]\n", encoding="utf-8")
        except OSError as e:
            return {
                "ok": False,
                "error": f"skip file: {e}",
                "merged": 0,
                "paths": [],
                "reason": reason,
            }

    # Group by listing date so write_discovered gets the correct day stamp.
    by_day: dict[str, list[tuple[str, Path]]] = {}
    for sid, path in pending:
        # Prefer date prefix on filename (YYYY-MM-DD-…).
        name = path.name
        file_day = name[:10] if len(name) >= 10 and name[4] == "-" and name[7] == "-" else day
        by_day.setdefault(file_day, []).append((sid, path))

    print(
        f"coverage heal [{reason}]: merging {len(pending)} stranded listing(s) "
        f"across {sorted(by_day.keys())}"
    )
    # Heal must not burn hours on Playwright JD fetches — stamp rows first;
    # JD backfill / poll_batch_pipeline fill descriptions afterward.
    os.environ.setdefault("WRITE_DISCOVERED_STAMP_FIRST", "1")
    merged_listings: list[Path] = []
    try:
        for file_day, group in sorted(by_day.items()):
            merged_listings.extend(
                _batch_merge_listings(
                    group, file_day, skip_file, phase_tag=f"heal_{reason}_{file_day}",
                )
            )
    except Exception as e:
        print(f"warn: stranded listing merge failed ({reason}): {e}")
        return {
            "ok": False,
            "error": str(e),
            "merged": len(merged_listings),
            "paths": [str(p) for p in merged_listings],
            "reason": reason,
            "date": day,
            "pending": len(pending),
        }

    # Best-effort: record merged_paths on disk checkpoint / in-memory meta so
    # a later heal does not re-ingest the same files forever.
    merged_paths = set(_discovery_checkpoint_meta.get("merged_paths") or ())
    merges_ok = int(_discovery_checkpoint_meta.get("merges_ok") or 0)
    for listing in merged_listings:
        key = listing_path_key(listing)
        if key not in merged_paths:
            merged_paths.add(key)
            merges_ok += 1
    _discovery_checkpoint_meta["merged_paths"] = merged_paths
    _discovery_checkpoint_meta["merges_ok"] = merges_ok
    if _discovery_checkpoint_meta.get("date") is None:
        _discovery_checkpoint_meta["date"] = day
    try:
        ck = _load_discovery_checkpoint()
        if isinstance(ck, dict) and ck.get("status") in (
            "incomplete", "completing", "running",
        ):
            ck_merged = set(ck.get("merged_paths") or [])
            ck_merged |= {listing_path_key(p) for p in merged_listings}
            ck["merged_paths"] = sorted(ck_merged)
            ck["merges_ok"] = max(int(ck.get("merges_ok") or 0), merges_ok)
            ck["updated_at"] = now_iso()
            _atomic_write_json(DISCOVERY_CHECKPOINT_FILE, ck)
    except Exception as e:
        print(f"warn: checkpoint merged_paths update after heal merge failed: {e}")

    paths = [str(p) for p in merged_listings]
    for file_day, group in by_day.items():
        try:
            group_merged = [
                p for p in merged_listings
                if any(listing_path_key(p) == listing_path_key(gp) for _, gp in group)
            ]
            if group_merged:
                _record_listings_merged_stamp(file_day, group_merged)
        except Exception as e:
            print(f"warn: merge stamp after heal failed ({file_day}): {e}")
    print(f"coverage heal [{reason}]: merged {len(paths)} listing(s)")
    return {
        "ok": True,
        "reason": reason,
        "merged": len(paths),
        "paths": paths,
        "date": day,
        "dates": sorted(by_day.keys()),
        "pending": len(pending),
    }


def _run_coverage_self_heal_once(*, reason: str = "periodic") -> dict:
    """Startup/periodic: merge stranded listings; clear dead pause; stale ck heal.

    Never leaves lean poll blocked by an orphaned ``pause_active`` when Discover
    is not live. Incomplete checkpoints are cleared only via the stale/timeout
    heal (or when already idle with nothing left to merge) — not on every tick.
    After a successful stranded merge, runs dedup_jobs + Nest prune (same cleanup
    Discover completion uses) so Open does not accumulate dirt.
    """
    out: dict = {"ok": True, "reason": reason}
    try:
        out["merge"] = _ingest_stranded_listings(reason=reason)
    except Exception as e:
        out["merge"] = {"ok": False, "error": str(e)}
        out["ok"] = False
    merged_n = int((out.get("merge") or {}).get("merged") or 0)
    if merged_n > 0:
        try:
            out["cleanup"] = _run_post_ingest_cleanup(reason=reason)
            if not (out["cleanup"] or {}).get("ok", True):
                out["ok"] = False
        except Exception as e:
            out["cleanup"] = {"ok": False, "error": str(e)}
            out["ok"] = False
            print(f"warn: coverage self-heal post-ingest cleanup failed: {e}")
    try:
        _reconcile_continuous_poll_discovery_pause()
        out["pause_reconciled"] = True
    except Exception as e:
        out["pause_reconciled"] = False
        out["pause_error"] = str(e)
        print(f"warn: coverage self-heal pause reconcile failed: {e}")
    # Stale catch-up / incomplete (timer-based) — merges already attempted above.
    try:
        stale = _heal_stale_catchup_if_needed(force=(reason.startswith("startup")))
        if stale:
            out["stale_heal"] = stale
    except Exception as e:
        out["stale_heal"] = {"ok": False, "error": str(e)}
        print(f"warn: coverage self-heal stale catch-up failed: {e}")
    # Idle incomplete with nothing left to merge/scrape → close so poll is free.
    if not _discovery_actively_running() and not _discovery_running_blocks_poll():
        try:
            ck = _load_discovery_checkpoint()
            if isinstance(ck, dict) and ck.get("status") in (
                "incomplete", "completing", "running",
            ):
                day = str(ck.get("date") or _today_local_iso())
                merged = set(ck.get("merged_paths") or [])
                # Also honor multi-day heal stamp so idle clear is accurate.
                merged |= _merged_paths_for_stranded_day(day, ck=ck)
                orphans = scan_orphan_listings(
                    LISTINGS_DIR,
                    date=day,
                    merged_paths=merged,
                    enabled_ids=_discovery_enabled_set() or set(DISCOVERY_SOURCE_IDS),
                )
                scrape_left = False
                try:
                    scrape_left = bool(
                        scrape_work_remaining(ck, _discovery_enabled_set() or None)
                    )
                except Exception:
                    scrape_left = False
                if not orphans and not scrape_left:
                    heal = _heal_stranded_discovery_checkpoint(
                        reason=f"selfheal_idle_{reason}",
                    )
                    out["checkpoint_heal"] = heal
        except Exception as e:
            out["checkpoint_heal"] = {"ok": False, "error": str(e)}
            print(f"warn: coverage self-heal idle checkpoint clear failed: {e}")
    return out


def _clear_discovery_resume_cta() -> None:
    """Drop click-to-resume Incomplete banner after checkpoint heal/clear.

    Orch/catch-up heals clear the on-disk checkpoint but historically left
    ``resume_available`` + ``Incomplete — click Discover…`` in memory, which
    the Discovery toolbar still renders even when merge coverage hides Discover.
    """
    with _discovery_lock:
        if _discovery_state.get("running"):
            return
        _discovery_state["resume_available"] = False
        err = _discovery_state.get("error")
        if not isinstance(err, str):
            return
        low = err.lower()
        if (
            err.startswith("Incomplete")
            or err.startswith("Completing previous")
            or "click discover" in low
            or "auto-resum" in low
        ):
            _discovery_state["error"] = None


def _reconcile_discovery_resume_against_checkpoint() -> None:
    """If no resumable checkpoint remains on disk, drop the Incomplete CTA."""
    with _discovery_lock:
        if _discovery_state.get("running"):
            return
        wants_resume = bool(_discovery_state.get("resume_available"))
        err = _discovery_state.get("error")
        stale_cta = isinstance(err, str) and (
            err.startswith("Incomplete")
            or err.startswith("Completing previous")
            or "click discover" in err.lower()
            or "auto-resum" in err.lower()
        )
        if not wants_resume and not stale_cta:
            return
    checkpoint = _load_discovery_checkpoint()
    if checkpoint and _checkpoint_still_resumable(checkpoint):
        status = checkpoint.get("status")
        if status in ("incomplete", "completing", "running"):
            return
    _clear_discovery_resume_cta()


def _heal_stranded_discovery_checkpoint(*, reason: str = "poll_off") -> dict:
    """Clear or close stranded incomplete checkpoints so poll never starves.

    Never leaves status=incomplete with empty ownership when coverage is OFF.
    Always clears the in-memory Incomplete / click-Discover CTA when the
    checkpoint is gone (including already-healed ``no_checkpoint``).
    """
    global _catchup_lookback_override_days, _catchup_active
    _catchup_lookback_override_days = None
    _catchup_active = False
    if _discovery_running_blocks_poll():
        return {"ok": False, "reason": "discovery_running"}
    checkpoint = _load_discovery_checkpoint()
    if not checkpoint:
        _clear_discovery_resume_cta()
        return {"ok": True, "reason": "no_checkpoint"}
    status = checkpoint.get("status")
    if status not in ("incomplete", "completing", "running"):
        _clear_discovery_resume_cta()
        return {"ok": True, "reason": f"status_{status}"}
    backup = _backup_discovery_checkpoint(suffix=reason)
    sources = checkpoint.get("sources") or {}
    scrape_left = False
    try:
        scrape_left = bool(_checkpoint_has_leftover(checkpoint, set(DISCOVERY_SOURCE_IDS)))
    except Exception:
        scrape_left = bool(sources)
    needs_completion = False
    try:
        needs_completion = bool(_checkpoint_needs_completion(checkpoint))
    except Exception:
        needs_completion = False
    # Corrupt / empty incomplete: clear.
    if not scrape_left and not needs_completion:
        try:
            _clear_discovery_checkpoint()
        except Exception as e:
            return {"ok": False, "error": str(e), "backup": backup}
        _clear_discovery_resume_cta()
        return {
            "ok": True,
            "reason": "cleared_empty",
            "trigger": reason,
            "backup": backup,
        }
    # Prefer closing idle completed (completion done but status stuck).
    try:
        if hasattr(sys.modules[__name__], "_close_idle_completed_checkpoint"):
            _close_idle_completed_checkpoint(checkpoint, trigger="heal")
            if not _load_discovery_checkpoint():
                _clear_discovery_resume_cta()
                return {
                    "ok": True,
                    "reason": "closed_idle",
                    "trigger": reason,
                    "backup": backup,
                }
    except Exception:
        pass
    # Still stranded: clear rather than leave incomplete forever (P0).
    try:
        _clear_discovery_checkpoint()
    except Exception as e:
        return {"ok": False, "error": str(e), "backup": backup}
    _clear_discovery_resume_cta()
    return {
        "ok": True,
        "reason": "cleared_stranded",
        "trigger": reason,
        "had_scrape": scrape_left,
        "backup": backup,
    }


_last_stale_catchup_heal_check_mono: float = 0.0
_STALE_CATCHUP_HEAL_CHECK_INTERVAL_S = 30.0
_stale_catchup_heal_active = False
_stale_catchup_heal_schedule_lock = threading.Lock()
_stale_catchup_heal_thread: threading.Thread | None = None


def _schedule_stale_catchup_heal_if_needed(*, force: bool = False) -> None:
    """Kick timer heal on a daemon thread — never block status/activity GET."""
    global _stale_catchup_heal_thread
    if _stale_catchup_heal_active:
        return
    now_mono = time.monotonic()
    if not force and (now_mono - _last_stale_catchup_heal_check_mono) < _STALE_CATCHUP_HEAL_CHECK_INTERVAL_S:
        return
    with _stale_catchup_heal_schedule_lock:
        if _stale_catchup_heal_active:
            return
        t = _stale_catchup_heal_thread
        if t is not None and t.is_alive():
            return

        def _run() -> None:
            try:
                _heal_stale_catchup_if_needed(force=force)
            except Exception as e:
                print(f"warn: stale catch-up heal thread failed: {e}")

        _stale_catchup_heal_thread = threading.Thread(
            target=_run,
            daemon=True,
            name="stale-catchup-heal",
        )
        _stale_catchup_heal_thread.start()


_POLL_WEDGE_STALE_S = 900.0
_last_poll_wedge_heal_check_mono: float = 0.0
_POLL_WEDGE_HEAL_CHECK_INTERVAL_S = 60.0
_poll_wedge_heal_active = False
_poll_wedge_heal_schedule_lock = threading.Lock()
_poll_wedge_heal_thread: threading.Thread | None = None


def _poll_state_stale_seconds() -> float | None:
    """Seconds since continuous_poll_state.json updated_at (None if unknown)."""
    try:
        if not CONTINUOUS_POLL_STATE_FILE.is_file():
            return None
        raw = json.loads(CONTINUOUS_POLL_STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return None
        ts = _parse_poll_ts(raw.get("updated_at"))
        if ts is None:
            return None
        return max(0.0, (datetime.now(timezone.utc) - ts).total_seconds())
    except Exception:
        return None


def _heal_wedged_poll_if_needed(*, force: bool = False) -> dict | None:
    """Restart poll when PID is alive but state file stopped updating."""
    global _last_poll_wedge_heal_check_mono, _poll_wedge_heal_active
    if _poll_wedge_heal_active:
        return None
    now_mono = time.monotonic()
    if not force and (now_mono - _last_poll_wedge_heal_check_mono) < _POLL_WEDGE_HEAL_CHECK_INTERVAL_S:
        return None
    _last_poll_wedge_heal_check_mono = now_mono

    pause = _read_continuous_poll_discovery_pause()
    if pause.get("active"):
        return None
    if _discovery_running_blocks_poll():
        return None
    orch = _poll_orchestrator.read_orchestrator(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
    if str(orch.get("intent") or "").lower() != "on":
        return None
    pid = _read_continuous_poll_pid()
    if pid is None or not _pid_is_alive(pid):
        return None
    if _catchup_active or bool(orch.get("state") == "catchup"):
        return None
    stale_s = _poll_state_stale_seconds()
    if stale_s is None or stale_s < _POLL_WEDGE_STALE_S:
        return None

    print(f"coverage: wedged poll heal (state stale {int(stale_s)}s) — restarting")
    _poll_wedge_heal_active = True
    try:
        stop_body, stop_code = _stop_continuous_poll_supervised()
        start_body, start_code = _start_continuous_poll_supervised()
        return {
            "ok": start_code < 400,
            "reason": "wedged_poll",
            "stale_s": int(stale_s),
            "stop": stop_body,
            "start": start_body,
            "start_code": start_code,
        }
    finally:
        _poll_wedge_heal_active = False


def _schedule_poll_wedge_heal_if_needed(*, force: bool = False) -> None:
    """Kick wedged-poll heal on a daemon thread — never block status GET."""
    global _poll_wedge_heal_thread
    if _poll_wedge_heal_active:
        return
    now_mono = time.monotonic()
    if not force and (now_mono - _last_poll_wedge_heal_check_mono) < _POLL_WEDGE_HEAL_CHECK_INTERVAL_S:
        return
    with _poll_wedge_heal_schedule_lock:
        if _poll_wedge_heal_active:
            return
        t = _poll_wedge_heal_thread
        if t is not None and t.is_alive():
            return

        def _run() -> None:
            try:
                _heal_wedged_poll_if_needed(force=force)
            except Exception as e:
                print(f"warn: poll wedge heal thread failed: {e}")

        _poll_wedge_heal_thread = threading.Thread(
            target=_run,
            daemon=True,
            name="poll-wedge-heal",
        )
        _poll_wedge_heal_thread.start()


def _heal_stale_catchup_if_needed(*, force: bool = False) -> dict | None:
    """Timeout heal: stranded catch-up / incomplete merge → force polling.

    Soft timer (default 45m): when Discover is *not* live. Hard timer
    (default 360m): also force-finishes a live hung catch-up. Runs at most
    every ~30s from status polls (or immediately when ``force``).
    """
    global _last_stale_catchup_heal_check_mono, _catchup_lookback_override_days
    global _catchup_active, _stale_catchup_heal_active
    if _stale_catchup_heal_active:
        return None
    now_mono = time.monotonic()
    if not force and (now_mono - _last_stale_catchup_heal_check_mono) < _STALE_CATCHUP_HEAL_CHECK_INTERVAL_S:
        return None
    _last_stale_catchup_heal_check_mono = now_mono

    if not _poll_orchestrator.merge_enabled():
        return None
    discovery_running = bool(
        _discovery_running_blocks_poll() or is_session_running(DISCOVERY_SESSION_KEY)
    )
    orch = _poll_orchestrator.read_orchestrator(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
    checkpoint = None
    try:
        checkpoint = _load_discovery_checkpoint()
    except Exception:
        checkpoint = None
    should, reason = _poll_orchestrator.should_force_polling_heal(
        orch,
        checkpoint,
        discovery_running=discovery_running,
    )
    if not should:
        return None

    print(f"coverage: stale catch-up/incomplete heal ({reason}) — forcing polling")
    _stale_catchup_heal_active = True
    try:
        _catchup_lookback_override_days = None
        _catchup_active = False
        # Hard timeout while Discover is live: force-finish the hung catch-up.
        if reason == "hard_timeout_live_catchup" and discovery_running:
            try:
                _force_finish_stuck_discovery_abort(
                    detail=f"Aborted — catch-up hard timeout ({reason})",
                )
            except Exception as e:
                print(f"warn: force-finish hung catch-up failed: {e}")
        # Merge any listing files from this run *before* clearing checkpoint /
        # marking polling — timeout must never mean "success with orphans".
        merge_result: dict = {"ok": True, "merged": 0, "reason": "skipped"}
        try:
            merge_result = _ingest_stranded_listings(reason=f"timeout_{reason}")
        except Exception as e:
            merge_result = {"ok": False, "error": str(e), "merged": 0}
            print(f"warn: timeout heal merge failed: {e}")
        backup = None
        try:
            backup = _backup_discovery_checkpoint(suffix=f"stale-{reason}")
        except Exception:
            backup = None
        heal = {"ok": True, "reason": reason, "backup": backup}
        try:
            heal = _heal_stranded_discovery_checkpoint(reason=f"stale_{reason}")
            if backup and not heal.get("backup"):
                heal["backup"] = backup
        except Exception as e:
            heal = {"ok": False, "error": str(e), "reason": reason, "backup": backup}
        try:
            _write_continuous_poll_discovery_pause(active=False, restore=False)
        except Exception:
            pass
        try:
            orch_out = _poll_orchestrator.mark_catchup_timed_out_polling(
                CONTINUOUS_POLL_ORCHESTRATOR_FILE,
                reason=reason,
            )
        except Exception:
            try:
                orch_out = _poll_orchestrator.mark_catchup_done_polling(
                    CONTINUOUS_POLL_ORCHESTRATOR_FILE
                )
            except Exception as e:
                orch_out = {"error": str(e)}
                try:
                    orch_out = _poll_orchestrator.mark_polling(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
                except Exception as e2:
                    orch_out = {"error": str(e2)}
        poll_body: dict = {}
        try:
            pid = _read_continuous_poll_pid()
            if pid is None or not _pid_is_alive(pid):
                poll_body, code = _start_continuous_poll_supervised()
                poll_body = {**poll_body, "start_code": code}
            else:
                poll_body = {"ok": True, "already_running": True, "pid": pid}
        except Exception as e:
            poll_body = {"ok": False, "error": str(e)}
        return {
            "ok": bool(heal.get("ok")),
            "reason": reason,
            "merge": merge_result,
            "checkpoint_heal": heal,
            "orchestrator": {
                "state": (orch_out or {}).get("state") if isinstance(orch_out, dict) else None,
                "intent": (orch_out or {}).get("intent") if isinstance(orch_out, dict) else None,
            },
            "poll": poll_body,
        }
    finally:
        _stale_catchup_heal_active = False


def _seed_poll_after_catchup() -> None:
    try:
        import continuous_poll as cp
        cp.seed_poll_freshness_after_catchup()
    except Exception as e:
        print(f"warn: seed poll freshness after catch-up failed: {e}")


def _catchup_gap_history() -> dict:
    """Alternate stamps when orchestrator lacks ``last_poll_stopped_at``.

    Prefer poll tick / discover finished over inventing Discover-max lookback.
    """
    tick_candidates: list[str | None] = []
    try:
        if CONTINUOUS_POLL_STATE_FILE.is_file():
            raw = json.loads(CONTINUOUS_POLL_STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                tick_candidates.append(raw.get("updated_at"))
                sources = raw.get("sources") or {}
                if isinstance(sources, dict):
                    for rec in sources.values():
                        if not isinstance(rec, dict):
                            continue
                        tick_candidates.append(rec.get("last_ok_at"))
                        tick_candidates.append(rec.get("last_checked_at"))
                units = raw.get("units") or {}
                if isinstance(units, dict):
                    for rec in units.values():
                        if not isinstance(rec, dict):
                            continue
                        tick_candidates.append(rec.get("last_ok_at"))
                        tick_candidates.append(rec.get("last_checked_at"))
    except Exception as e:
        print(f"warn: catch-up gap history from poll state failed: {e}")

    discover_candidates: list[str | None] = []
    try:
        ck = _load_discovery_checkpoint()
        if isinstance(ck, dict):
            discover_candidates.extend([
                ck.get("finished_at"),
                ck.get("last_finished_at"),
                ck.get("updated_at"),
            ])
    except Exception:
        pass
    try:
        if DISCOVERY_LAST_RUN_FILE.is_file():
            data = json.loads(DISCOVERY_LAST_RUN_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                discover_candidates.extend([
                    data.get("last_successful_discover_at"),
                    data.get("finished_at"),
                    data.get("last_finished_at"),
                ])
    except Exception as e:
        print(f"warn: catch-up gap history from discovery_last_run failed: {e}")
    try:
        discover_candidates.append(_last_successful_discover_at())
    except Exception:
        pass
    try:
        discover_candidates.extend([
            _discovery_state.get("last_finished_at"),
            _discovery_state.get("finished_at"),
        ])
    except Exception:
        pass

    return {
        "last_poll_tick_at": _poll_orchestrator.latest_iso(*tick_candidates),
        "last_discover_finished_at": _poll_orchestrator.latest_iso(*discover_candidates),
    }


def _start_coverage_with_catchup() -> tuple[dict, int]:
    """CONTINUOUS ON: catch-up for off-duration, then lean poll (merge flag)."""
    global _catchup_lookback_override_days, _catchup_active
    if not _poll_orchestrator.merge_enabled():
        return _start_continuous_poll_supervised()

    orch = _poll_orchestrator.read_orchestrator(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
    incomplete = False
    try:
        ck = _load_discovery_checkpoint()
        incomplete = bool(ck and ck.get("status") in ("incomplete", "completing"))
    except Exception:
        incomplete = False
    history = _catchup_gap_history()
    plan = _poll_orchestrator.plan_start(
        orch,
        incomplete_checkpoint=incomplete,
        history=history,
    )

    if plan.get("action") != "catchup":
        _poll_orchestrator.mark_polling(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
        return _start_continuous_poll_supervised()

    lookback = int(plan["catchup_lookback_days"])
    gap = float(plan["gap_hours"] or 0)
    if _discovery_running_blocks_poll():
        status = continuous_poll_status()
        return {
            "ok": False,
            **status,
            "error": "catch-up already running",
        }, 409

    # Force restore=True so finish starts lean poll even if poll was off.
    _write_continuous_poll_discovery_pause(active=True, restore=True)
    _catchup_lookback_override_days = lookback
    _catchup_active = True
    enabled = enabled_sources_from_settings()
    regions = enabled_discovery_regions()
    if "india" not in regions:
        enabled = {sid for sid in enabled if sid not in INDIA_ONLY_SOURCE_IDS}
    # Scout stays off unless already in enabled settings / poll scout on.
    if not continuous_poll_status().get("running"):
        try:
            import continuous_poll as cp
            if not cp.continuous_poll_scout_enabled():
                enabled = {sid for sid in enabled if sid not in ("indeed", "linkedin")}
        except Exception:
            enabled = {sid for sid in enabled if sid not in ("indeed", "linkedin")}

    if not enabled:
        _catchup_lookback_override_days = None
        _catchup_active = False
        _write_continuous_poll_discovery_pause(active=False, restore=False)
        return {"ok": False, "error": "no catch-up sources enabled"}, 400

    if not _begin_discovery(enabled, fresh=False):
        # If already running, surface status
        _catchup_lookback_override_days = None
        _catchup_active = False
        return {"ok": False, "error": "discovery is already running", **continuous_poll_status()}, 409

    with _discovery_lock:
        _discovery_state["mode"] = "catchup"
        _discovery_state["phase_label"] = (
            f"Catching up ({lookback}d off-window)…"
        )
        run_id = _discovery_state.get("run_id")

    _poll_orchestrator.mark_intent_on_catchup(
        CONTINUOUS_POLL_ORCHESTRATOR_FILE,
        gap_hours=gap,
        lookback_days=lookback,
        run_id=run_id,
    )
    threading.Thread(target=run_scout_scrape_then_dedup, daemon=True).start()
    body = {
        "ok": True,
        "started": True,
        "state": "catchup",
        "gap_hours": gap,
        "catchup_lookback_days": lookback,
        "gap_anchor": plan.get("gap_anchor"),
        **continuous_poll_status(),
    }
    return body, 200


def _start_continuous_poll_supervised() -> tuple[dict, int]:
    # Discover owns the pipeline: refuse start until Discover finishes (API
    # clients cannot race the UI toggle back on mid-run).
    # Catch-up path uses _start_coverage_with_catchup instead.
    if _discovery_running_blocks_poll() and not _catchup_active:
        status = continuous_poll_status()
        return {
            "ok": False,
            **status,
            "paused_for_discovery": True,
            "error": "discovery is running — continuous poll stays off until Discover finishes",
        }, 409
    with _continuous_poll_lock:
        if _discovery_running_blocks_poll() and not _catchup_active:
            status = continuous_poll_status(schedule_heal=False)
            return {
                "ok": False,
                **status,
                "paused_for_discovery": True,
                "error": "discovery is running — continuous poll stays off until Discover finishes",
            }, 409
        status = continuous_poll_status(schedule_heal=False)
        systemd_pid = _systemd_jobhunter_poll_pid()
        if systemd_pid is not None or _systemd_jobhunter_poll_enabled():
            return {
                "ok": False,
                "error": "already running",
                "via": "systemd",
                "pid": systemd_pid,
                **status,
            }, 409
        # status["running"] is True during catchup label — only block on real pid
        pid = _read_continuous_poll_pid()
        if pid is not None and _pid_is_alive(pid):
            return {"ok": False, "error": "already running", **status}, 409
        if not CONTINUOUS_POLL_SUPERVISED_SH.is_file():
            return {"ok": False, "error": "supervised script missing"}, 500
        CONTINUOUS_POLL_LOG.parent.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env["JOBHUNTER_CONTINUOUS_POLL"] = "1"
        # Modest ATS drain budget (overridable); keeps --status/unit batches moving.
        env.setdefault("JOBHUNTER_UNITS_PER_TICK", "64")
        log_f = None
        try:
            log_f = open(CONTINUOUS_POLL_LOG, "a", encoding="utf-8")
            subprocess.Popen(
                ["/bin/bash", str(CONTINUOUS_POLL_SUPERVISED_SH)],
                cwd=str(ROOT),
                stdout=log_f,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                env=env,
            )
        except Exception as e:
            return {"ok": False, "error": str(e)}, 500
        finally:
            # The detached child inherits its descriptor; do not leak the
            # dashboard's copy on each fallback start.
            if log_f is not None:
                log_f.close()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            status = continuous_poll_status(schedule_heal=False)
            pid = _read_continuous_poll_pid()
            if pid is not None and _pid_is_alive(pid):
                _poll_orchestrator.mark_polling(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
                return {"ok": True, "state": "polling", **continuous_poll_status(schedule_heal=False)}, 200
            time.sleep(0.1)
        return {
            "ok": False,
            "error": "start timed out (check logs/continuous_poll_supervised.out)",
            **continuous_poll_status(schedule_heal=False),
        }, 500


def _stop_continuous_poll_supervised() -> tuple[dict, int]:
    with _continuous_poll_lock:
        systemd_pid = _systemd_jobhunter_poll_pid()
        pid = _read_continuous_poll_pid()
        # Never SIGTERM the system unit — Discover pause yields inside the poller.
        if pid is not None and systemd_pid is not None and pid == systemd_pid:
            try:
                CONTINUOUS_POLL_PID_FILE.unlink(missing_ok=True)
            except OSError:
                pass
            return {
                "ok": True,
                "skipped_systemd": True,
                "pid": systemd_pid,
                **continuous_poll_status(schedule_heal=False),
            }, 200
        if pid is None or not _pid_is_alive(pid):
            _cleanup_continuous_poll_stale_files()
            return {"ok": True, **continuous_poll_status(schedule_heal=False)}, 200
        try:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        except ProcessLookupError:
            _cleanup_continuous_poll_stale_files()
            return {"ok": True, **continuous_poll_status(schedule_heal=False)}, 200
        except OSError:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                _cleanup_continuous_poll_stale_files()
                return {"ok": True, **continuous_poll_status(schedule_heal=False)}, 200
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            if not _pid_is_alive(pid):
                try:
                    os.waitpid(pid, os.WNOHANG)
                except (ChildProcessError, OSError):
                    pass
                _cleanup_continuous_poll_stale_files()
                return {"ok": True, **continuous_poll_status(schedule_heal=False)}, 200
            time.sleep(0.1)
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except (ProcessLookupError, OSError):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        try:
            os.waitpid(pid, os.WNOHANG)
        except (ChildProcessError, OSError):
            pass
        _cleanup_continuous_poll_stale_files()
        return {"ok": True, "forced": True, **continuous_poll_status(schedule_heal=False)}, 200


def _find_cron_job() -> dict | None:
    """The daily discovery schedule, as a cron-job-shaped dict.

    OpenClaw-free: backed by the in-process scheduler's local settings
    (``logs/cron_settings.json``) instead of ``openclaw cron list``. Always
    returns a job dict (the schedule always "exists" as a local setting), so
    the dashboard toggle/schedule controls keep working."""
    return scheduler_mod.settings_to_job_dict()


def _parse_cron_hm(expr: str | None) -> tuple[int, int]:
    """Return (minute, hour) from a 5-field cron expr. Default 0 9 * * *."""
    parts = str(expr or "").strip().split()
    if len(parts) < 2:
        return 0, 9
    try:
        minute = int(parts[0])
        hour = int(parts[1])
    except ValueError:
        return 0, 9
    if not (0 <= minute <= 59 and 0 <= hour <= 23):
        return 0, 9
    return minute, hour


def _cron_job_public(job: dict) -> dict:
    """Enrich cron job JSON with hour/minute for the dashboard UI."""
    out = dict(job)
    schedule = job.get("schedule") if isinstance(job.get("schedule"), dict) else {}
    minute, hour = _parse_cron_hm(schedule.get("expr"))
    out["minute"] = minute
    out["hour"] = hour
    out["time"] = f"{hour:02d}:{minute:02d}"
    return out


def get_activity(session_key: str, tail: int = 60) -> list[dict]:
    """Structured lifecycle events for a session's agent turns.

    OpenClaw-free: reads the events the in-process ``agent_runner`` appends to
    ``logs/agent_events_<key>.jsonl`` (including a terminal ``session.ended``),
    replacing ``openclaw sessions tail``. The reconcile loop keys its
    auto-retry decision off the same ``session.ended`` event as before."""
    try:
        return agent_runner.read_events(session_key, tail=tail)
    except Exception as e:
        return [{"time": "", "event": "error", "detail": str(e)}]


IN_PROGRESS_STATUSES = {"navigating", "filling", "tailoring", "resuming"}
RECONCILE_INTERVAL_S = 20
STALE_AFTER_S = 90
# Startup reconcile uses ignore_age, but still spare jobs updated this recently
# so a mid-PartyRock dashboard restart does not instantly stuck+close the tab.
STARTUP_ORPHAN_GRACE_S = 120
NOTIFY_STATUSES = {"stuck", "blocked_captcha"}
NOTIFY_INTERVAL_S = 5
# Nest prune default when prune_settings.json is missing. Live settings use
# interval_s=86400 (daily). 0 = off until Nest settings enable a schedule.
AUTO_DELETE_SWEEP_INTERVAL_S = 0
_notified_fingerprints: dict[str, str] = {}

# Apply / application URL opens (dashboard click + CAPTCHA "Open Application").
# Default: Brave on macOS. Override app name via JOB_HUNTER_APPLY_BROWSER.
DEFAULT_APPLY_BROWSER_APP = "Brave Browser"


def open_url_in_brave(url: str) -> dict:
    """Open an http(s) apply URL in Brave Browser (macOS).

    Returns ``{"ok": True, "browser": "brave"}`` or
    ``{"ok": False, "error": "..."}``. Never shells unvalidated schemes.
    """
    url = (url or "").strip()
    if not url:
        return {"ok": False, "error": "url required"}
    try:
        parsed = urlparse(url)
    except Exception:
        return {"ok": False, "error": "invalid url"}
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return {"ok": False, "error": "url must be http(s) with a host"}

    app = (
        (os.environ.get("JOB_HUNTER_APPLY_BROWSER") or DEFAULT_APPLY_BROWSER_APP)
        .strip()
        or DEFAULT_APPLY_BROWSER_APP
    )
    if sys.platform == "darwin":
        cmd = ["open", "-a", app, url]
        browser_label = "brave" if app == DEFAULT_APPLY_BROWSER_APP else app
    elif shutil.which("xdg-open"):
        cmd = ["xdg-open", url]
        browser_label = "default"
    else:
        cmd = ["open", url]
        browser_label = "default"

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=20
        )
    except Exception as e:
        return {"ok": False, "error": str(e)}
    if result.returncode != 0:
        err = (result.stderr or result.stdout or "open failed").strip()
        return {"ok": False, "error": err[:300]}
    return {"ok": True, "browser": browser_label}


def _job_fingerprint(job: dict) -> str:
    return f"{job.get('status')}|{job.get('question') or ''}|{job.get('status_detail') or ''}"


def _send_desktop_notification(job: dict) -> None:
    """A stuck job otherwise only surfaces by having the dashboard tab open
    and looking at it - nothing pings you if you're away. `display dialog`
    (not `display notification`) is used deliberately: a notification
    banner auto-dismisses after a few seconds no matter what, that's a
    system-level behavior with no per-call override - a real modal dialog
    is the only osascript primitive that stays on screen until dismissed.

    For blocked_captcha specifically, the agent has correctly stopped
    rather than solving/bypassing the CAPTCHA (never do that) - the only
    legitimate way forward is a human finishing it by hand, so this offers
    an "Open Application" button that opens apply_url directly, landing
    exactly where the agent left off instead of making you dig the URL out
    of the dashboard yourself.

    Runs in its own thread since the dialog blocks until the user clicks a
    button (could be minutes) - it must never block notify_stuck_jobs_loop's
    5s poll, or a second job going stuck wouldn't be noticed until the
    first dialog is dismissed."""
    company = job.get("company") or "A job"
    is_captcha = job.get("status") == "blocked_captcha"
    if is_captcha:
        body = job.get("status_detail") or f"{job.get('title', '')} - blocked by CAPTCHA"
    else:
        body = job.get("question") or job.get("status_detail") or "Needs your input"
    body = body.strip().replace("\n", " ")[:300]
    title = f"Job Hunter needs you: {company}"
    apply_url = (job.get("apply_url") or job.get("job_url") or "").strip()

    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace('"', '\\"')

    offer_open = is_captcha and apply_url
    if offer_open:
        script = (
            f'display dialog "{esc(body)}" with title "{esc(title)}" '
            'buttons {"Dismiss", "Open Application"} default button "Open Application" '
            'with icon caution'
        )
    else:
        script = (
            f'display dialog "{esc(body)}" with title "{esc(title)}" '
            'buttons {"OK"} default button "OK" with icon caution'
        )

    def _run():
        try:
            result = subprocess.run(
                ["osascript", "-e", "beep", "-e", script],
                capture_output=True, text=True,
            )
            if offer_open and "Open Application" in result.stdout:
                open_url_in_brave(apply_url)
        except Exception as e:
            print(f"warn: desktop notification failed: {e}")

    threading.Thread(target=_run, daemon=True).start()


def _send_answer_dialog(job: dict) -> None:
    """For a stuck job with an open question, an OK-only dialog still means
    walking to the dashboard to type the actual reply. `display dialog`'s
    `default answer` bakes a real text field into the same dialog - typing
    an answer and clicking Send calls submit_job_answer() directly, the
    exact same path the dashboard's own "Send answer" button uses, so the
    reply reaches the agent without ever opening the browser tab. Clicking
    Cancel (or closing the dialog) just leaves the job stuck, unchanged -
    the dashboard is still there as a fallback."""
    job_id = job["id"]
    company = job.get("company") or "A job"
    question = (job.get("question") or "").strip().replace("\n", " ")[:300]
    title = f"Job Hunter needs you: {company}"

    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace('"', '\\"')

    script = (
        f'display dialog "{esc(question)}" with title "{esc(title)}" '
        'default answer "" buttons {"Cancel", "Send"} default button "Send" with icon caution'
    )

    def _run():
        try:
            result = subprocess.run(
                ["osascript", "-e", "beep", "-e", script],
                capture_output=True, text=True,
            )
            if result.returncode != 0:
                return  # Cancel clicked, or dialog dismissed - nothing to send
            m = re.search(r"text returned:(.*)$", result.stdout.strip())
            answer = m.group(1).strip() if m else ""
            if answer:
                submit_job_answer(job_id, answer)
        except Exception as e:
            print(f"warn: answer dialog failed: {e}")

    threading.Thread(target=_run, daemon=True).start()


def notify_stuck_jobs_loop() -> None:
    """The agent edits jobs.json directly via its own exec/write tools,
    bypassing every one of this server's API handlers - polling here is the
    only place that catches every path into a stuck state, not just the
    ones that happen to go through _handle_answer/_handle_start. Seeds
    "already notified" from whatever's already stuck at startup so a server
    restart doesn't re-fire notifications for old, already-seen blockers."""
    _notify_last_mtime: int | None = None
    try:
        data = read_jobs()
        for job in data.get("jobs", []):
            if job.get("status") in NOTIFY_STATUSES:
                _notified_fingerprints[job["id"]] = _job_fingerprint(job)
    except Exception:
        pass
    while True:
        time.sleep(NOTIFY_INTERVAL_S)
        try:
            # Reparsing the multi-MB jobs.json every 5s is wasteful when
            # nothing wrote it; skip the pass entirely on an unchanged mtime.
            try:
                mtime_ns = JOBS_FILE.stat().st_mtime_ns
            except OSError:
                mtime_ns = None
            if mtime_ns is not None and mtime_ns == _notify_last_mtime:
                continue
            data = read_jobs()
            _notify_last_mtime = mtime_ns
            still_stuck_ids = set()
            for job in data.get("jobs", []):
                if job.get("status") not in NOTIFY_STATUSES:
                    continue
                still_stuck_ids.add(job["id"])
                fp = _job_fingerprint(job)
                if _notified_fingerprints.get(job["id"]) != fp:
                    _notified_fingerprints[job["id"]] = fp
                    if job.get("status") == "stuck" and job.get("question"):
                        _send_answer_dialog(job)
                    else:
                        _send_desktop_notification(job)
            # Forget jobs no longer stuck, so if one gets stuck again later
            # - even with the exact same question - it notifies again.
            for job_id in list(_notified_fingerprints):
                if job_id not in still_stuck_ids:
                    _notified_fingerprints.pop(job_id, None)
        except Exception as e:
            print(f"warn: notify_stuck_jobs_loop error: {e}")


_auto_retried_job_ids: set[str] = set()


def _force_stuck_orphaned_in_progress(*, ignore_age: bool = False) -> list[str]:
    """DASH2-002: IN_PROGRESS with no live tracked proc → stuck.

    After a dashboard crash/restart, local fast-fill jobs can remain
    ``filling``/``navigating``/``tailoring`` forever because reconcile used
    to require an OpenClaw ``session.ended`` event. Call with
    ``ignore_age=True`` at startup (no procs survived the restart); the
    reconcile loop uses age > ``STALE_AFTER_S``.
    """
    forced: list[str] = []
    with _lock:
        with locked_jobs_for_write() as data:
            for job in data.get("jobs") or []:
                if job.get("status") not in IN_PROGRESS_STATUSES:
                    continue
                if job.get("status") in FILL_ABORT_STATUSES:
                    continue
                session_key = job.get("session_key")
                with _running_procs_lock:
                    proc = _running_procs.get(session_key) if session_key else None
                if proc is not None and proc.poll() is None:
                    continue
                if not ignore_age:
                    try:
                        updated_ts = datetime.fromisoformat(
                            str(job.get("updated_at") or "").replace("Z", "+00:00")
                        )
                    except Exception:
                        updated_ts = None
                    age_s = (now_dt() - updated_ts).total_seconds() if updated_ts else 9999
                    if age_s < STALE_AFTER_S:
                        continue
                else:
                    # ignore_age (startup): procs are gone, but give a short grace so a
                    # restart mid-PartyRock wait does not immediately stuck + CDP-close.
                    try:
                        updated_ts = datetime.fromisoformat(
                            str(job.get("updated_at") or "").replace("Z", "+00:00")
                        )
                    except Exception:
                        updated_ts = None
                    age_s = (now_dt() - updated_ts).total_seconds() if updated_ts else 9999
                    if age_s < STARTUP_ORPHAN_GRACE_S:
                        continue
                jid = job.get("id") or "?"
                job["status"] = "stuck"
                job["status_detail"] = (
                    "No running fill/tailor process — in-progress status was orphaned "
                    "(server restart or crashed worker). Use Retry or Skip."
                )
                job["question"] = (
                    "This job was left in-progress with nothing running. "
                    "Check Live Activity, then Retry or Skip."
                )
                job["updated_at"] = now_iso()
                _append_timeline_locked(
                    job,
                    _timeline_entry(
                        event="stuck",
                        detail=job["status_detail"],
                        at=job["updated_at"],
                    ),
                )
                forced.append(str(jid))
    # CDP close is intentionally outside the jobs lock: a restart/dead worker
    # must not leave its tracked PartyRock page idle, and network I/O must not
    # block unrelated dashboard reads/writes.
    for jid in forced:
        try:
            close_job_partyrock_tab(jid, RESUMES_DIR / jid)
        except Exception as e:
            print(f"warn: PartyRock tab close on orphan reconcile for {jid}: {e}")
    return forced


def reconcile_loop():
    """Background thread: if a job's status claims it's in progress but its
    process isn't actually running anymore, surface that in the dashboard
    instead of showing a status that's gone stale forever. This catches
    error/aborted/timeout endings AND a plain successful completion that
    simply never updated jobs.json's own status - observed live: a turn
    can end cleanly (session.ended/success) without the agent making any
    further status-changing move, which left a job showing "resuming"
    long after the gateway itself considered the session done. From the
    dashboard's perspective a stale in-progress status with nothing
    actually running is equally broken either way.

    Before bothering a human, tries exactly one automatic retry - this
    covers the class of problem actually observed live (a transient
    DeepSeek API timeout that killed a turn 26 seconds in, with no error
    surfaced, on an otherwise-healthy job). Capped at one attempt per job
    id so a genuinely broken job doesn't retry forever silently; the
    second failure goes to a human exactly as before, noting a retry
    already happened.

    DASH2-002: local fast-fill orphans (no gateway ``session.ended``) are
    force-stuck once age exceeds ``STALE_AFTER_S`` with no live proc.
    """
    while True:
        time.sleep(RECONCILE_INTERVAL_S)
        try:
            # Phase 1 (locked, fast): find which jobs look stale enough to
            # need a get_activity() check - no subprocess calls in here.
            candidates = []
            with _lock:
                data = read_jobs()
                for job in data["jobs"]:
                    if job.get("status") not in IN_PROGRESS_STATUSES:
                        continue
                    session_key = job.get("session_key")
                    with _running_procs_lock:
                        proc = _running_procs.get(session_key)
                    if proc and proc.poll() is None:
                        continue  # genuinely still running (tracked subprocess)
                    # Agent turns run in-process (no Popen); the runner's
                    # active-turn registry is authoritative for those.
                    if session_key and agent_runner.is_turn_active(session_key):
                        continue
                    try:
                        updated_ts = datetime.fromisoformat(job["updated_at"].replace("Z", "+00:00"))
                    except Exception:
                        updated_ts = None
                    age_s = (now_dt() - updated_ts).total_seconds() if updated_ts else 9999
                    if age_s < STALE_AFTER_S:
                        continue  # give it a moment before flagging
                    candidates.append((job["id"], session_key, job.get("status") or ""))

            if not candidates:
                continue

            # Phase 2 (unlocked, slow): the actual gateway subprocess calls.
            # This must never happen while _lock is held - it used to, and
            # every other dashboard request (any GET/POST needing the lock)
            # would queue up behind however long these calls took.
            to_retry = []  # (job_id, session_key, detail)
            to_stuck = []  # (job_id, detail)
            to_orphan_stuck = []  # (job_id, detail) — local fill, no session.ended
            for job_id, session_key, job_status in candidates:
                events = get_activity(session_key, tail=5) if session_key else []
                last = events[-1] if events else None
                # UI-018 / DASH2-010: only agent turns (tailoring/resuming) get
                # auto agent retry. Local fast_fill uses filling/navigating —
                # never spawn run_agent_message for those.
                agentish = job_status in ("tailoring", "resuming")
                if last and last.get("event") == "session.ended" and agentish:
                    detail = last.get("detail") or "session.ended"
                    if job_id not in _auto_retried_job_ids:
                        _auto_retried_job_ids.add(job_id)
                        to_retry.append((job_id, session_key, detail))
                    else:
                        to_stuck.append((job_id, detail))
                else:
                    # DASH2-002 / UI-018: no live proc + aged past STALE, or
                    # non-agent fill with session.ended noise. Force stuck —
                    # do not spawn an agent retry for a local fill.
                    to_orphan_stuck.append(
                        (
                            job_id,
                            "No running fill/tailor process; in-progress status "
                            "orphaned past stale window.",
                        )
                    )

            if not to_retry and not to_stuck and not to_orphan_stuck:
                continue

            # Phase 3 (locked, fast): apply whatever changed. Re-reads
            # jobs.json fresh in case something else wrote to it during
            # phase 2's unlocked window.
            with _lock:
                with locked_jobs_for_write() as data:
                    by_id = {j["id"]: j for j in data["jobs"]}
                    for job_id, session_key, detail in to_retry:
                        job = by_id.get(job_id)
                        if job is None:
                            continue
                        if job.get("status") not in IN_PROGRESS_STATUSES:
                            continue
                        job["status_detail"] = (
                            f"Previous run ended ({detail}) without finishing - "
                            "automatically retrying once before asking for help."
                        )
                        job["updated_at"] = now_iso()
                    for job_id, detail in to_stuck:
                        job = by_id.get(job_id)
                        if job is None:
                            continue
                        if job.get("status") not in IN_PROGRESS_STATUSES:
                            continue
                        job["status"] = "stuck"
                        job["status_detail"] = (
                            f"Session ended ({detail}) and nothing is currently running - an "
                            "automatic retry was already attempted once and also didn't finish."
                        )
                        job["question"] = (
                            f"The last two runs ended ({detail}) without reaching a stopping "
                            "point, including one automatic retry. Check Live Activity for "
                            "details. Reply here to give guidance, or use Start to retry "
                            "manually / Skip to give up on this one."
                        )
                        job["updated_at"] = now_iso()
                    for job_id, detail in to_orphan_stuck:
                        job = by_id.get(job_id)
                        if job is None:
                            continue
                        if job.get("status") not in IN_PROGRESS_STATUSES:
                            continue
                        job["status"] = "stuck"
                        job["status_detail"] = (
                            "No running fill/tailor process — in-progress status was orphaned "
                            "(server restart or crashed worker). Use Retry or Skip."
                        )
                        job["question"] = (
                            "This job was left in-progress with nothing running. "
                            "Check Live Activity, then Retry or Skip."
                        )
                        job["updated_at"] = now_iso()
                        _append_timeline_locked(
                            job,
                            _timeline_entry(
                                event="stuck",
                                detail=job["status_detail"],
                                at=job["updated_at"],
                            ),
                        )

            # Fire retry turns after releasing the lock - each spawns its
            # own thread anyway, no reason to hold the lock for it.
            for job_id, session_key, detail in to_retry:
                retry_message = (
                    "Your previous turn on this job ended without reaching a "
                    f"stopping point (session ended: {detail}). Check the job's "
                    "current real-world state (jobs.json status/status_detail, and "
                    "the actual page if a browser session is open) and continue from "
                    "there - don't restart from scratch if progress was already made. "
                    "If you're genuinely stuck, set status to stuck with a question "
                    "as usual."
                )
                threading.Thread(
                    target=run_agent_message, args=(session_key, retry_message),
                    daemon=True,
                ).start()
        except Exception as e:
            print(f"warn: reconcile_loop error: {e}")


def now_dt():
    return datetime.now(timezone.utc)


def _append_deleted_timeline(job: dict, *, detail: str, at: str | None = None) -> None:
    """Caller must already hold ``_lock`` (uses ``_append_timeline_locked``)."""
    _append_timeline_locked(
        job,
        _timeline_entry(
            event="deleted",
            detail=detail,
            at=at or job.get("updated_at") or now_iso(),
        ),
    )


def _mark_job_soft_deleted(
    job: dict,
    *,
    deleted_reason: str,
    status_detail: str,
    duplicate_of: str | None = None,
) -> None:
    """In-lock soft-delete fields (Deleted trash). Caller must hold ``_lock``."""
    now = now_iso()
    job["status"] = "deleted"
    job["deleted_at"] = now
    job["deleted_reason"] = deleted_reason
    job["status_detail"] = status_detail
    job["updated_at"] = now
    if duplicate_of:
        job["duplicate_of"] = duplicate_of
    _append_deleted_timeline(job, detail=status_detail, at=now)


_PROGRESS_CANCEL_ORIGINS = frozenset(
    {"tailoring", "navigating", "filling", "resuming", "resume_ready"}
)
_STUCK_CANCEL_ORIGINS = frozenset({"stuck", "blocked_captcha"})
_READY_CANCEL_ORIGINS = frozenset({"ready_for_review"})
# Live Cancel on In Progress / Stuck demotes to Open (``discovered``); Ready stays Ready.
_CANCEL_TO_OPEN_ORIGINS = _PROGRESS_CANCEL_ORIGINS | _STUCK_CANCEL_ORIGINS


def _clear_job_run_markers_locked(job: dict) -> None:
    """Drop live-run fields; keep resume_path. Caller must hold ``_lock``."""
    job["question"] = None
    job["pending_command"] = None
    job.pop("ready_announced", None)


def _park_job_after_cancel(job: dict, *, origin_status: str | None = None) -> None:
    """Abort the run and park the job in the correct OmniDex queue bucket.

    In Progress / Stuck / CAPTCHA → Open (``discovered``) so Fill can retry.
    Ready → stay ``ready_for_review``.

    Caller must already hold ``_lock``.
    """
    origin = (origin_status or job.get("status") or "").strip()
    if origin in _CANCEL_TO_OPEN_ORIGINS:
        _reset_job_to_open_after_cancel(job)
        return
    resume_path = job.get("resume_path")
    now = now_iso()
    if origin in _READY_CANCEL_ORIGINS:
        job["status"] = "ready_for_review"
        job["status_detail"] = "Run cancelled by user — still Ready for review."
    else:
        job["status_detail"] = "Cancelled by user — run stopped."
    job["updated_at"] = now
    _clear_job_run_markers_locked(job)
    if resume_path:
        job["resume_path"] = resume_path
    _append_timeline_locked(
        job,
        _timeline_entry(
            event="cancelled",
            detail=job["status_detail"],
            at=now,
        ),
    )


def _reset_job_to_open_after_cancel(job: dict) -> None:
    """Move a job to Open (``discovered``) after Cancel or legacy migration.

    Keeps resume_path / disk resume. Caller must already hold ``_lock``.
    """
    resume_path = job.get("resume_path")
    now = now_iso()
    job["status"] = "discovered"
    job["status_detail"] = "Cancelled by user — returned to Open."
    job["updated_at"] = now
    _clear_job_run_markers_locked(job)
    if resume_path:
        job["resume_path"] = resume_path
    _append_timeline_locked(
        job,
        _timeline_entry(
            event="cancelled_reset",
            detail=job["status_detail"],
            at=now,
        ),
    )


def _find_duplicate_merge_pair(
    jobs: list, job: dict, preferred_id: str | None = None
) -> tuple[dict, dict] | None:
    """Return (winner, loser) for a duplicate skip/merge, or None if no partner."""
    try:
        from dedup_jobs import pick_winner, should_merge
    except Exception as e:
        print(f"warn: dedup_jobs import for merge failed: {e}")
        return None
    inactive = {"deleted", "applied"} | set(LEGACY_SKIP_STATUSES)
    by_id = {j.get("id"): j for j in jobs if j.get("id")}
    candidates: list[dict] = []
    if preferred_id and preferred_id in by_id and preferred_id != job.get("id"):
        other = by_id[preferred_id]
        if other.get("status") not in inactive:
            candidates.append(other)
    if not candidates:
        for other in jobs:
            if other is job or other.get("id") == job.get("id"):
                continue
            if other.get("status") in inactive:
                continue
            try:
                if should_merge(job, other):
                    candidates.append(other)
            except Exception:
                continue
    if not candidates:
        return None
    partner = candidates[0]
    for other in candidates[1:]:
        partner, _ = pick_winner(partner, other)
    return pick_winner(job, partner)


def migrate_triage_holding_pen_once() -> dict:
    """Map legacy Skipped holding pen → Deleted; cancelled → Open (retry).

    Choice (documented): skipped_* → deleted with reason preserved in
    deleted_reason / status_detail; cancelled → discovered so Fill can retry
    (resume_path kept). Idempotent.
    """
    counts = {"skipped_to_deleted": 0, "cancelled_to_open": 0}
    reason_map = {
        "skipped_manual": "skipped_manual",
        "skipped_duplicate": "duplicate",
        "skipped_contract": "contract",
        "skipped_easy_apply": "easy_apply",
    }
    to_block: list[dict] = []
    with _lock:
        with locked_jobs_for_write() as data:
            for job in data.get("jobs") or []:
                st = job.get("status")
                if st in LEGACY_SKIP_STATUSES:
                    detail = (job.get("status_detail") or "").strip() or (
                        f"Migrated from {st} (Skipped holding pen removed)."
                    )
                    _mark_job_soft_deleted(
                        job,
                        deleted_reason=reason_map.get(st, "skipped_manual"),
                        status_detail=detail,
                        duplicate_of=job.get("duplicate_of"),
                    )
                    counts["skipped_to_deleted"] += 1
                    if st != "skipped_duplicate":
                        to_block.append(dict(job))
                elif st == "cancelled":
                    _reset_job_to_open_after_cancel(job)
                    # Migration copy: clarify backlog reset (not a fresh Cancel click).
                    job["status_detail"] = (
                        "Migrated from cancelled — returned to Open for retry."
                    )
                    counts["cancelled_to_open"] += 1
    for snap in to_block:
        try:
            block_deleted_job(snap, keep_tombstone=True)
        except TypeError:
            try:
                block_deleted_job(snap)
            except Exception as e:
                print(f"warn: block on triage migrate {snap.get('id')}: {e}")
        except Exception as e:
            print(f"warn: block on triage migrate {snap.get('id')}: {e}")
    return counts


# Same-origin UI is served from this loopback port; anything else presenting a
# cross-origin browser Origin on /api/* gets 403. Requests with no Origin
# header (curl/CLI/same-origin GET navigations) are always allowed.
DASHBOARD_ALLOWED_ORIGINS = _dashboard_auth_mod.DASHBOARD_ALLOWED_ORIGINS


def _dashboard_loopback_origins() -> frozenset[str]:
    """Loopback origins for the bound dashboard port (CSRF guard)."""
    return _dashboard_auth_mod.dashboard_loopback_origins()


def _origin_allowed(origin: str | None, request_host: str | None = None) -> bool:
    """Allow no-Origin requests, loopback, Tailscale, RFC1918 LAN, and configured hosts."""
    return _dashboard_auth_mod.origin_allowed(origin, request_host)


# Remote fill worker (Mac Chrome) — when set, fast_fill runs on the worker host.
_fill_worker_events: dict[str, threading.Event] = {}
_fill_worker_results: dict[str, tuple[int, bool]] = {}
_fill_worker_events_lock = threading.Lock()


def _fill_worker_url() -> str:
    return (os.environ.get("JOBHUNTER_FILL_WORKER_URL") or "").strip().rstrip("/")


def _fill_worker_token() -> str:
    return (os.environ.get("JOBHUNTER_FILL_WORKER_TOKEN") or "").strip()


def _fill_worker_configured() -> bool:
    return bool(_fill_worker_url() and _fill_worker_token())


def _fill_worker_callback_url() -> str:
    host = (os.environ.get("JOBHUNTER_FILL_WORKER_CALLBACK_HOST") or "127.0.0.1").strip()
    port = int((os.environ.get("JOBHUNTER_DASHBOARD_PORT") or "8787").strip() or "8787")
    return f"http://{host}:{port}/api/fill-worker/report"


def _register_fill_worker_wait(job_id: str) -> threading.Event:
    ev = threading.Event()
    with _fill_worker_events_lock:
        _fill_worker_events[job_id] = ev
        _fill_worker_results.pop(job_id, None)
    return ev


def _complete_fill_worker_wait(job_id: str, exit_code: int, timed_out: bool) -> None:
    with _fill_worker_events_lock:
        _fill_worker_results[job_id] = (exit_code, timed_out)
        ev = _fill_worker_events.pop(job_id, None)
    if ev is not None:
        ev.set()


def _run_fill_via_remote_worker(
    *,
    job_id: str,
    apply_url: str,
    test_mode: bool,
    headed: bool,
    timeout_s: int,
    preserve_activity: bool,
    log_path: Path,
) -> tuple[int, bool]:
    """Delegate fast_fill to Mac (or other) HTTP worker; wait for callback."""
    if not preserve_activity:
        clear_fill_activity(job_id)
    append_fill_activity(
        job_id,
        event="fill",
        detail="Dispatching fast_fill to remote worker…",
    )
    payload = {
        "job_id": job_id,
        "apply_url": apply_url,
        "test_mode": bool(test_mode),
        "headed": bool(headed),
        "timeout_s": int(timeout_s),
        "callback_url": _fill_worker_callback_url(),
        "log_name": log_path.name,
    }
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        f"{_fill_worker_url()}/fill",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {_fill_worker_token()}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            if resp.status not in (200, 202):
                raise RuntimeError(f"worker HTTP {resp.status}")
    except Exception as e:
        append_fill_activity(
            job_id,
            event="error",
            detail=f"Remote fill worker dispatch failed: {e}"[:200],
        )
        return -1, False

    ev = _register_fill_worker_wait(job_id)
    deadline = time.monotonic() + max(1, int(timeout_s))
    timed_out = False
    exit_code = -1
    while True:
        if _job_fill_hard_aborted(job_id):
            append_fill_activity(
                job_id,
                event="abort",
                detail="Fill stopped while waiting on remote worker.",
            )
            return FILL_ABORT_EXIT, False
        if ev.wait(timeout=1.0):
            with _fill_worker_events_lock:
                result = _fill_worker_results.pop(job_id, None)
            if result is not None:
                exit_code, timed_out = result
            break
        if time.monotonic() >= deadline:
            timed_out = True
            append_fill_activity(
                job_id,
                event="error",
                detail=f"Remote fill worker timed out after {timeout_s}s.",
            )
            exit_code = -1
            break
    append_fill_activity(
        job_id,
        event="run_end",
        detail=f"Remote worker exited {exit_code}" + (" (timed out)" if timed_out else ""),
    )
    return exit_code, timed_out


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_HEAD(self):
        """HEAD must succeed — some embedded browsers / proxies probe before GET."""
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        # Match GET /api/jobs so probes do not 404 while the list endpoint works.
        if parts == ["api", "jobs"]:
            _http_head_jobs(
                self,
                parsed,
                origin_allowed=_origin_allowed,
                parse_query=_parse_jobs_list_query,
                cached_response=_cached_jobs_list_response,
            )
            return
        if parts == ["api", "build"] or parts == ["api", "health"]:
            _http_head_probe(self, parts, dashboard_build_info)
            return
        if not parts:
            path, ctype = STATIC_DIR / "index.html", "text/html"
        elif parts[0] == "app.js":
            path, ctype = STATIC_DIR / "app.js", "application/javascript"
        elif parts[0] == "job_sort.js":
            path, ctype = STATIC_DIR / "job_sort.js", "application/javascript"
        elif parts[0] in ("pipeline-demo", "pipeline-demo.html"):
            path, ctype = STATIC_DIR / "pipeline-demo.html", "text/html"
        elif parts[0] == "pipeline-demo.js":
            path, ctype = STATIC_DIR / "pipeline-demo.js", "application/javascript"
        elif parts[0] in ("pipeline-demo-particles", "pipeline-demo-particles.html"):
            path, ctype = STATIC_DIR / "pipeline-demo-particles.html", "text/html"
        elif parts[0] == "pipeline-demo-particles.js":
            path, ctype = STATIC_DIR / "pipeline-demo-particles.js", "application/javascript"
        elif parts[0] == "discovery-pipeline.js":
            path, ctype = STATIC_DIR / "discovery-pipeline.js", "application/javascript"
        elif parts[0] == "manifest.webmanifest":
            path, ctype = STATIC_DIR / "manifest.webmanifest", "application/manifest+json"
        elif parts[0] == "service-worker.js":
            path, ctype = STATIC_DIR / "service-worker.js", "application/javascript"
        elif len(parts) == 2 and parts[0] == "icons" and parts[1] in (
            "icon-192.png",
            "icon-512.png",
            "apple-touch-icon.png",
        ):
            path, ctype = STATIC_DIR / "icons" / parts[1], "image/png"
        else:
            self.send_response(404)
            self.end_headers()
            return
        if not path.exists():
            self.send_response(404)
            self.end_headers()
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if ctype in ("text/html", "application/javascript"):
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
        self.end_headers()

    def _parse_cookies(self) -> dict[str, str]:
        raw = self.headers.get("Cookie") or ""
        out: dict[str, str] = {}
        for part in raw.split(";"):
            if "=" not in part:
                continue
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
        return out

    def _request_host_header(self) -> str:
        return (self.headers.get("Host") or "").split(":", 1)[0].strip().lower()

    def _request_client_is_loopback(self) -> bool:
        # Handler.__new__ unit tests may omit client_address; treat as non-loopback.
        peer = (getattr(self, "client_address", None) or ("", 0))[0]
        return peer in ("127.0.0.1", "::1")

    def _request_host_is_loopback(self) -> bool:
        host = self._request_host_header()
        return host in ("127.0.0.1", "localhost", "::1")

    def _request_is_local_owner_bypass(self) -> bool:
        if not _auth_required():
            return False
        return self._request_client_is_loopback() and self._request_host_is_loopback()

    def _resolve_request_role(self) -> str | None:
        if self._request_is_local_owner_bypass():
            return "owner"
        cookies = self._parse_cookies()
        token = cookies.get(_dashboard_auth_mod.SESSION_COOKIE_NAME)
        if token and _session_token_valid(token):
            role = _session_token_role(token) or "owner"
            self._pending_session_token = _issue_session_token(role)
            return role
        bearer = _dashboard_auth_mod.bearer_role(ROOT, self.headers.get("Authorization"))
        if bearer:
            return bearer
        return None

    def _request_role(self) -> str | None:
        role = getattr(self, "_cached_request_role", None)
        if role is not None:
            return role
        role = self._resolve_request_role()
        self._cached_request_role = role
        return role

    def _request_authenticated(self) -> bool:
        return self._request_role() is not None or not _auth_required()

    def _request_is_guest(self) -> bool:
        return self._request_role() == "guest"

    def _reject_if_unauthenticated(self) -> bool:
        if not _auth_required():
            return False
        if self._request_is_local_owner_bypass():
            return False
        if self._request_role() is not None:
            return False
        self._clear_session_cookie()
        self._send_json({"error": "authentication required"}, 401)
        return True

    def _reject_if_guest(self, action: str = "modify dashboard state") -> bool:
        if not self._request_is_guest():
            return False
        self._send_json(
            {"error": "forbidden", "role": "guest", "action": action},
            403,
        )
        return True

    def _reject_if_not_owner(self, action: str = "modify dashboard state") -> bool:
        if self._reject_if_unauthenticated():
            return True
        if self._reject_if_guest(action=action):
            return True
        return False

    def _request_is_https(self) -> bool:
        proto = (self.headers.get("X-Forwarded-Proto") or "").split(",", 1)[0].strip().lower()
        if proto == "https":
            return True
        return (self.headers.get("X-Forwarded-Ssl") or "").lower() == "on"

    def _set_session_cookie(self, token: str) -> None:
        parts = [
            f"{_dashboard_auth_mod.SESSION_COOKIE_NAME}={token}",
            "HttpOnly",
            "Path=/",
            "SameSite=Lax",
            f"Max-Age={SESSION_IDLE_TIMEOUT_S}",
        ]
        if self._request_is_https():
            parts.append("Secure")
        self.send_header("Set-Cookie", "; ".join(parts))

    def _clear_session_cookie(self) -> None:
        """Queue a session-clear cookie for the next ``_send_json`` / response.

        Must NOT call ``send_header`` before ``send_response`` — BaseHTTP would
        emit ``Set-Cookie`` before the status line, which breaks Windows
        portproxy / Tailscale Serve (protocol violation → 502).
        """
        self._pending_session_token = None
        self._pending_clear_session_cookie = True

    def _emit_clear_session_cookie(self) -> None:
        parts = [
            f"{_dashboard_auth_mod.SESSION_COOKIE_NAME}=",
            "HttpOnly",
            "Path=/",
            "SameSite=Lax",
            "Max-Age=0",
        ]
        if self._request_is_https():
            parts.append("Secure")
        self.send_header("Set-Cookie", "; ".join(parts))

    def _flush_session_cookie_header(self) -> None:
        token = getattr(self, "_pending_session_token", None)
        if token:
            self._set_session_cookie(token)
            self._pending_session_token = None
            self._pending_clear_session_cookie = False
            return
        if getattr(self, "_pending_clear_session_cookie", False):
            self._emit_clear_session_cookie()
            self._pending_clear_session_cookie = False

    def _login_wants_html_redirect(self) -> bool:
        ct = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        return ct == "application/x-www-form-urlencoded"

    def _handle_login(self, payload: dict) -> None:
        password = str(payload.get("password") or "").strip()
        role = _dashboard_auth_mod.password_role(ROOT, password)
        if role is None:
            self._send_json({"error": "invalid password"}, 401)
            return
        token = _issue_session_token(role)
        if self._login_wants_html_redirect():
            self.send_response(302)
            self._set_session_cookie(token)
            self.send_header("Location", "/")
            self.end_headers()
            return
        self._pending_clear_session_cookie = False
        self._pending_session_token = token
        self._send_json({"ok": True, "role": role})

    def _handle_logout(self) -> None:
        self._clear_session_cookie()
        self._send_json({"ok": True})

    def _handle_session_info(self) -> None:
        role = self._request_role()
        if role is None and _auth_required() and not self._request_is_local_owner_bypass():
            self._reject_if_unauthenticated()
            return
        if role is None and not _auth_required():
            role = "owner"
        self._send_json({"ok": True, "role": role or "owner", "auth_required": _auth_required()})

    def _handle_fill_worker_report(self, payload: dict) -> None:
        token = (self.headers.get("Authorization") or "").strip()
        expected = f"Bearer {_fill_worker_token()}"
        if not _fill_worker_token() or token != expected:
            self._send_json({"error": "forbidden"}, 403)
            return
        job_id = str(payload.get("job_id") or "").strip()
        if not job_id:
            self._send_json({"error": "job_id required"}, 400)
            return
        event = str(payload.get("event") or "fill").strip() or "fill"
        detail = str(payload.get("detail") or "").strip()
        if detail:
            append_fill_activity(job_id, event=event, detail=detail[:500])
        if event == "run_end":
            try:
                exit_code = int(payload.get("exit_code", 0))
            except (TypeError, ValueError):
                exit_code = 0
            timed_out = bool(payload.get("timed_out"))
            _complete_fill_worker_wait(job_id, exit_code, timed_out)
        self._send_json({"ok": True})

    def _serve_login_or_index(self) -> None:
        if _auth_required() and not self._request_authenticated():
            if self._request_is_local_owner_bypass():
                self._send_file(STATIC_DIR / "index.html", "text/html")
                return
            login_path = STATIC_DIR / "login.html"
            if login_path.is_file():
                self._send_file(login_path, "text/html")
            else:
                self._send_json({"error": "authentication required"}, 401)
            return
        self._send_file(STATIC_DIR / "index.html", "text/html")

    def _reject_if_origin_blocked(self) -> bool:
        """Return True after sending 403 when Origin is not allowed."""
        hdrs = getattr(self, "headers", None)
        if hdrs is not None and not _origin_allowed(hdrs.get("Origin"), hdrs.get("Host")):
            self._send_json({"error": "origin not allowed"}, 403)
            return True
        return False

    def _send_json(self, obj=None, status=200, *, headers=None, body_bytes=None):
        body = body_bytes if body_bytes is not None else json.dumps(obj).encode()
        hdrs = getattr(self, "headers", None)
        if hdrs is not None and not _origin_allowed(hdrs.get("Origin"), hdrs.get("Host")):
            body = json.dumps({"error": "origin not allowed"}).encode()
            status = 403
        # Gzip large JSON for phone/Tailscale polls (stamp lists can be multi-MB).
        # Tailscale Serve often omits Accept-Encoding when proxying upstream; without
        # forced gzip, a ~30MB /api/jobs body 502s on Serve/portproxy. Browsers and
        # modern curl (--compressed) accept Content-Encoding: gzip.
        accept = ""
        host = ""
        if hdrs is not None:
            accept = (hdrs.get("Accept-Encoding") or "").lower()
            host = (hdrs.get("Host") or "").lower()
        force_gzip = len(body) >= 512_000  # Serve/portproxy choke on multi-MB plaintext
        client_gzip = "gzip" in accept or host.endswith(".ts.net")
        use_gzip = (
            status != 304
            and len(body) >= 2048
            and (client_gzip or force_gzip)
        )
        out = gzip.compress(body, compresslevel=6) if use_gzip else body
        self.send_response(status)
        self._flush_session_cookie_header()
        if status != 304:
            self.send_header("Content-Type", "application/json")
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(out)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if out:
            self.wfile.write(out)

    def _send_file(self, path: Path, content_type: str, inline_filename: str | None = None, *, attachment: bool = False, extra_headers: dict[str, str] | None = None):
        if not path.exists():
            self._send_json({"error": "not found"}, 404)
            return
        body = path.read_bytes()
        # Cache-bust ops JS on every server start so hard-refresh isn't folklore.
        if path.name == "index.html" and content_type == "text/html":
            stamp = DASHBOARD_BUILD_ID.encode("ascii", "ignore")
            body = body.replace(
                b'src="/job_sort.js"',
                b'src="/job_sort.js?v=' + stamp + b'"',
            )
            body = body.replace(
                b'src="/discovery-pipeline.js"',
                b'src="/discovery-pipeline.js?v=' + stamp + b'"',
            )
            body = body.replace(
                b'src="/app.js"',
                b'src="/app.js?v=' + stamp + b'"',
            )
            meta = (
                b'<meta name="jh-build" content="'
                + stamp
                + b'">\n<meta name="jh-port" content="'
                + str(_dashboard_bound_port).encode("ascii", "ignore")
                + b'">\n'
            )
            if b'name="jh-build"' not in body:
                body = body.replace(b"</head>", meta + b"</head>", 1)
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        # HTML/JS carry the ops UI (inline CSS in index.html). Chrome --app=
        # windows cache aggressively; no-cache keeps app-icon and browser tabs
        # on the same live stylesheet instead of a stale washed-out shell.
        if content_type in ("text/html", "application/javascript"):
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
            self.send_header("X-JH-Build", DASHBOARD_BUILD_ID)
        if inline_filename:
            # Without this, some browsers default to downloading a PDF
            # rather than opening it in the tab - explicit "inline" (not
            # "attachment") forces the view-in-tab behavior regardless of
            # the browser's own default.
            disp = "attachment" if attachment else "inline"
            self.send_header("Content-Disposition", f'{disp}; filename="{inline_filename}"')
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _job(self, data, job_id):
        return next((j for j in data["jobs"] if j["id"] == job_id), None)

    @contextmanager
    def _locked_job(self, job_id, *, allow_purge: bool = False):
        """Hold ``_lock`` + EX flock while yielding ``(data, job)``.

        Full read-mutate-write under ``locked_jobs_for_write`` so discovery
        adds cannot be wiped by a stale snapshot. Callers mutate ``data`` in
        place; it is written on clean exit (do not call ``write_jobs``).
        """
        with _lock:
            with locked_jobs_for_write(allow_purge=allow_purge) as data:
                yield data, self._job(data, job_id)

    # POST /api/jobs/<id>/<action> → (handler method name, whether it takes the
    # JSON payload). Data-driven replacement for the hand-unrolled per-action
    # `len(parts)==4 and parts[3]=="…"` index checks. Matching + precedence are
    # identical: dispatch is gated on the same `len==4 and parts[0:2]==api/jobs`
    # guard, and any action not in this table falls through to the exact-path
    # routes below exactly as an unmatched `if` chain did. (The multipart
    # `resume` upload is intentionally absent — it is routed before the body is
    # read, above.)
    _JOB_ACTION_POST = {
        "answer": ("_handle_answer", True),
        "approve_command": ("_handle_approve_command", True),
        "cancel": ("_handle_cancel", False),
        "skip": ("_handle_skip", True),
        "restore": ("_handle_restore", False),
        "edit": ("_handle_edit_applied", True),
        "apply-url": ("_handle_apply_url_edit", True),
        "jd": ("_handle_jd_edit", True),
        "submitted": ("_handle_mark_submitted", False),
        "claim-ready-announcement": ("_handle_claim_ready_announcement", False),
        "resume-latex": ("_handle_resume_latex_save", True),
        "start": ("_handle_start", True),
        "resolve-apply": ("_handle_resolve_apply", True),
        "fetch-jd": ("_handle_fetch_jd", True),
        "enrich": ("_handle_enrich", True),
    }

    # ---------------------------------------------------------------- GET
    def do_GET(self):
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]

        if not parts:
            self._serve_login_or_index()
            return
        if parts == ["login"]:
            login_path = STATIC_DIR / "login.html"
            if login_path.is_file():
                self._send_file(login_path, "text/html")
            else:
                self._send_json({"error": "not found"}, 404)
            return
        # Classic UI retired — keep bookmark redirects to Ops `/`.
        if parts[0] in ("classic", "classic.html", "classic.js"):
            self.send_response(302)
            self.send_header("Location", "/")
            self.end_headers()
            return
        # Ops preview merged into `/` — redirect so bookmarks still work.
        if parts[0] in ("ops-preview", "ops-preview.html"):
            self.send_response(302)
            self.send_header("Location", "/")
            self.end_headers()
            return
        if parts[0] == "app.js":
            self._send_file(STATIC_DIR / "app.js", "application/javascript")
            return
        if parts[0] == "job_sort.js":
            self._send_file(STATIC_DIR / "job_sort.js", "application/javascript")
            return
        # Dummy Discovery Pipeline UI comparison (A/B/C) — no real Discover wiring.
        if parts[0] in ("pipeline-demo", "pipeline-demo.html"):
            self._send_file(STATIC_DIR / "pipeline-demo.html", "text/html")
            return
        if parts[0] == "pipeline-demo.js":
            self._send_file(STATIC_DIR / "pipeline-demo.js", "application/javascript")
            return
        # Enhanced particle pipeline demo (per-source share) — also used by in-app Discovery tab.
        if parts[0] in ("pipeline-demo-particles", "pipeline-demo-particles.html"):
            self._send_file(STATIC_DIR / "pipeline-demo-particles.html", "text/html")
            return
        if parts[0] == "pipeline-demo-particles.js":
            self._send_file(STATIC_DIR / "pipeline-demo-particles.js", "application/javascript")
            return
        if parts[0] == "discovery-pipeline.js":
            self._send_file(STATIC_DIR / "discovery-pipeline.js", "application/javascript")
            return
        if parts[0] == "manifest.webmanifest":
            self._send_file(STATIC_DIR / "manifest.webmanifest", "application/manifest+json")
            return
        if parts[0] == "service-worker.js":
            self._send_file(
                STATIC_DIR / "service-worker.js",
                "application/javascript",
                extra_headers={"Service-Worker-Allowed": "/"},
            )
            return
        if len(parts) == 2 and parts[0] == "icons" and parts[1] in (
            "icon-192.png",
            "icon-512.png",
            "apple-touch-icon.png",
        ):
            self._send_file(STATIC_DIR / "icons" / parts[1], "image/png")
            return
        if parts == ["api", "session"]:
            self._handle_session_info()
            return
        if parts == ["api", "stats"]:
            if self._reject_if_unauthenticated():
                return
            with _lock:
                data = read_jobs()
            self._send_json(aggregate_stats(data.get("jobs", [])))
            return
        if len(parts) == 2 and parts[0] == "resume":
            if self._reject_if_unauthenticated():
                return
            with _lock:
                data = read_jobs()
            job = self._job(data, parts[1])
            if not job:
                self._send_json({"error": "not found"}, 404)
                return
            disk = _ensure_conventional_resume_pdf(job["id"])
            if disk is None:
                self._send_json({"error": "not found"}, 404)
                return
            filename = disk.name
            qs = parse_qs(parsed.query)
            want_download = (qs.get("download") or [""])[0].lower() in ("1", "true", "yes")
            self._send_file(
                disk,
                "application/pdf",
                inline_filename=filename,
                attachment=want_download,
            )
            return
        if parts == ["api", "jobs"]:
            # Stamp-only paged list — never opens resumes/<id>/jd_full.txt.
            # If-None-Match / ETag + paging live in http_jobs.handle_get_jobs.
            # Do not take `_lock`; omit JD bodies (GET …/description on expand).
            _http_get_jobs(
                self,
                parsed,
                parse_query=_parse_jobs_list_query,
                cached_response=_cached_jobs_list_response,
            )
            return
        if parts == ["api", "jobs", "search"]:
            if self._reject_if_unauthenticated():
                return
            # Lightweight JD grep — separate from cold /api/jobs list.
            qs = parse_qs(parsed.query)
            raw_q = (qs.get("q") or [""])[0]
            tokens = re.split(r"[\s,]+", raw_q.strip()) if raw_q else []
            try:
                timeout_s = float((qs.get("timeout") or ["2.5"])[0])
            except (TypeError, ValueError):
                timeout_s = 2.5
            try:
                limit = int((qs.get("limit") or ["8000"])[0])
            except (TypeError, ValueError):
                limit = 8000
            # Prefer in-memory jobs when cache is warm; else a plain read.
            # Never builds the slim list response or re-stamps chips.
            try:
                data = read_jobs()
                job_list = data.get("jobs", [])
            except Exception:
                job_list = []
            t0 = time.monotonic()
            hits = search_jobs_jd_tokens(
                tokens, jobs=job_list, timeout_s=timeout_s, limit=limit
            )
            self._send_json({
                "q": raw_q,
                "hits": hits,
                "ms": int((time.monotonic() - t0) * 1000),
            })
            return
        if parts == ["api", "status"]:
            if self._reject_if_unauthenticated():
                return
            if self._request_is_guest():
                self._send_json(_guest_runtime_status())
                return
            self._send_json(runtime_status())
            return
        if parts == ["api", "build"]:
            _http_get_build(self, dashboard_build_info)
            return
        if parts == ["api", "health"]:
            _http_get_health(self)
            return
        if parts == ["api", "discover"]:
            if self._reject_if_unauthenticated():
                return
            if self._request_is_guest():
                self._send_json(_guest_discovery_status())
                return
            self._send_json(discovery_status())
            return
        if parts == ["api", "discover", "settings"]:
            if self._reject_if_unauthenticated() or self._reject_if_guest():
                return
            self._send_json(load_discovery_settings())
            return
        if parts == ["api", "prune", "settings"]:
            if self._reject_if_unauthenticated() or self._reject_if_guest():
                return
            self._send_json(load_prune_settings())
            return
        if len(parts) == 4 and parts[0:2] == ["api", "jobs"] and parts[3] == "description":
            # File-first: do not parse jobs.json on the hot click path.
            raw, source = fetch_job_description_for_api(parts[2])
            if raw is None:
                self._send_json({"error": "not found"}, 404)
                return
            cleaned = sanitize_job_description_for_display(raw)
            self._send_json({
                "id": parts[2],
                "job_description": cleaned,
                "source": source,
                "chars": len(cleaned),
            })
            return
        if len(parts) == 4 and parts[0:2] == ["api", "jobs"] and parts[3] == "copy-kit":
            qs = parse_qs(parsed.query)
            if "test_mode" not in qs:
                self._send_json(
                    {
                        "error": (
                            "test_mode required (true = dummy identity, "
                            "false = real profile)"
                        )
                    },
                    400,
                )
                return
            try:
                test_mode = _parse_test_mode({"test_mode": qs.get("test_mode", [""])[0]})
            except ValueError as e:
                self._send_json({"error": str(e)}, 400)
                return
            with _lock:
                data = read_jobs()
                job = self._job(data, parts[2])
                job = dict(job) if job else None
            if not job:
                self._send_json({"error": "not found"}, 404)
                return
            self._send_json(_copy_kit_for_job(job, test_mode=test_mode))
            return
        if len(parts) == 4 and parts[0:2] == ["api", "jobs"] and parts[3] == "resume-latex":
            with _lock:
                data = read_jobs()
            job = self._job(data, parts[2])
            if not job:
                self._send_json({"error": "not found"}, 404)
                return
            payload = _resume_latex_for_job(job)
            payload["id"] = job["id"]
            status = 409 if payload.get("missing_tex") else 200
            self._send_json(payload, status)
            return
        if len(parts) == 3 and parts[0:2] == ["api", "jobs"]:
            with _lock:
                data = read_jobs()
            job = self._job(data, parts[2])
            if not job:
                self._send_json({"error": "not found"}, 404)
                return
            self._send_json(slim_job_for_list(job))
            return
        if len(parts) == 4 and parts[0:2] == ["api", "jobs"] and parts[3] == "activity":
            with _lock:
                data = read_jobs()
            job = self._job(data, parts[2])
            if not job:
                self._send_json({"error": "not found"}, 404)
                return
            # Lifecycle timeline: live fill while running, else jobs.json
            # timeline / synthesized fields. Never OpenClaw session.tail here.
            self._send_json({"events": get_job_activity(job, tail=200)})
            return
        if parts == ["api", "profile"]:
            if self._reject_if_unauthenticated() or self._reject_if_guest():
                return
            if PROFILE_FILE.exists():
                self._send_json(json.loads(PROFILE_FILE.read_text()))
            else:
                self._send_json({})
            return
        if parts == ["api", "cron"]:
            if self._reject_if_unauthenticated() or self._reject_if_guest():
                return
            try:
                job = _find_cron_job()
                if not job:
                    self._send_json({"error": "not found"}, 404)
                else:
                    self._send_json(_cron_job_public(job))
            except Exception as e:
                self._send_json({"error": str(e)}, 500)
            return
        if parts == ["api", "continuous-poll"]:
            if self._reject_if_unauthenticated() or self._reject_if_guest():
                return
            try:
                self._send_json(continuous_poll_status())
            except Exception as e:
                self._send_json({"error": str(e)}, 500)
            return
        if parts == ["api", "continuous-poll", "sources"]:
            if self._reject_if_unauthenticated() or self._reject_if_guest():
                return
            try:
                self._send_json(continuous_poll_sources_payload())
            except Exception as e:
                self._send_json({"error": str(e)}, 500)
            return
        if parts == ["api", "continuous-poll", "activity"]:
            if self._reject_if_unauthenticated() or self._reject_if_guest():
                return
            try:
                qs = parse_qs(parsed.query or "")
                limit_raw = (qs.get("limit") or ["80"])[0]
                try:
                    limit = int(limit_raw)
                except (TypeError, ValueError):
                    limit = 80
                self._send_json(continuous_poll_activity(limit=limit))
            except Exception as e:
                self._send_json({"error": str(e)}, 500)
            return
        if parts == ["api", "metrics", "timeline"]:
            if self._reject_if_unauthenticated() or self._reject_if_guest():
                return
            self._send_json(_metrics_timeline_payload())
            return
        self._send_json({"error": "not found"}, 404)

    # --------------------------------------------------------------- POST
    def do_POST(self):
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        length = int(self.headers.get("Content-Length", 0))
        # Multipart resume upload — do not JSON-parse the body.
        if len(parts) == 4 and parts[0:2] == ["api", "jobs"] and parts[3] == "resume":
            if self._reject_if_not_owner():
                return
            self._handle_resume_upload(parts[2], length)
            return
        raw = self.rfile.read(length) if length else b"{}"

        if parts == ["api", "login"]:
            ct = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ct == "application/x-www-form-urlencoded" and raw.strip():
                payload = {k: (v[0] if v else "") for k, v in parse_qs(raw.decode("utf-8", errors="replace")).items()}
            else:
                try:
                    payload = json.loads(raw) if raw.strip() else {}
                except json.JSONDecodeError:
                    payload = {}
            if not isinstance(payload, dict):
                payload = {}
            self._handle_login(payload)
            return
        if parts == ["api", "logout"]:
            self._handle_logout()
            return
        if parts == ["api", "fill-worker", "report"]:
            try:
                payload = json.loads(raw) if raw.strip() else {}
            except json.JSONDecodeError:
                self._send_json({"error": "bad json"}, 400)
                return
            if not isinstance(payload, dict):
                payload = {}
            self._handle_fill_worker_report(payload)
            return

        try:
            payload = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            # sendBeacon sometimes arrives as text/plain; tolerate empty body.
            if not raw.strip():
                payload = {}
            else:
                try:
                    payload = json.loads(raw.decode("utf-8", errors="replace"))
                except Exception:
                    self._send_json({"error": "bad json"}, 400)
                    return
        if not isinstance(payload, dict):
            payload = {}

        if parts == ["api", "heartbeat"]:
            body, code = record_ui_heartbeat(str(payload.get("client_id") or ""))
            self._send_json(body, code)
            return
        if parts == ["api", "open-url"]:
            if self._reject_if_origin_blocked() or self._reject_if_not_owner():
                return
            self._handle_open_url(payload)
            return
        if parts == ["api", "shutdown"]:
            if self._reject_if_origin_blocked() or self._reject_if_not_owner():
                return
            body, code = request_ui_shutdown(
                str(payload.get("client_id") or "") or None,
                force=bool(payload.get("force")),
            )
            self._send_json(body, code)
            return
        if parts == ["api", "restart"]:
            if self._reject_if_origin_blocked() or self._reject_if_not_owner():
                return
            body, code = request_ui_restart(
                str(payload.get("client_id") or "") or None,
            )
            self._send_json(body, code)
            return
        if len(parts) == 4 and parts[0:2] == ["api", "jobs"]:
            route = self._JOB_ACTION_POST.get(parts[3])
            if route is not None:
                if self._reject_if_not_owner():
                    return
                if parts[3] == "start" and self._reject_if_origin_blocked():
                    return
                method_name, takes_payload = route
                handler = getattr(self, method_name)
                if takes_payload:
                    handler(parts[2], payload)
                else:
                    handler(parts[2])
                return
        if parts == ["api", "profile"]:
            if self._reject_if_not_owner():
                return
            self._handle_profile_update(payload)
            return
        if parts == ["api", "jobs", "add"]:
            if self._reject_if_not_owner():
                return
            self._handle_add_job(payload)
            return
        if parts == ["api", "jobs", "empty-deleted"]:
            if self._reject_if_not_owner():
                return
            self._handle_empty_deleted()
            return
        if parts == ["api", "jobs", "empty-deleted-reason"]:
            if self._reject_if_not_owner():
                return
            self._handle_empty_deleted_reason(payload)
            return
        if parts == ["api", "jobs", "export", "pdf"]:
            if self._reject_if_origin_blocked() or self._reject_if_not_owner():
                return
            self._handle_jobs_export_pdf(payload)
            return
        if parts == ["api", "jobs", "export", "xlsx"]:
            if self._reject_if_origin_blocked() or self._reject_if_not_owner():
                return
            self._handle_jobs_export_xlsx(payload)
            return
        if parts == ["api", "prune"]:
            if self._reject_if_not_owner():
                return
            self._handle_prune(payload)
            return
        if parts == ["api", "prune", "settings"]:
            if self._reject_if_not_owner():
                return
            self._handle_prune_settings(payload)
            return
        if parts == ["api", "discover"]:
            if self._reject_if_not_owner():
                return
            self._handle_discover(payload)
            return
        if parts == ["api", "discover", "settings"]:
            if self._reject_if_not_owner():
                return
            self._handle_discover_settings(payload)
            return
        if parts == ["api", "discover", "abort"]:
            if self._reject_if_not_owner():
                return
            self._handle_discover_abort(payload)
            return
        if parts == ["api", "discover", "resolve-links"]:
            if self._reject_if_origin_blocked() or self._reject_if_not_owner():
                return
            self._handle_discover_resolve_links(payload)
            return
        if parts == ["api", "discover", "cleanup"]:
            if self._reject_if_origin_blocked() or self._reject_if_not_owner():
                return
            self._handle_discover_cleanup(payload)
            return
        if parts == ["api", "cron", "toggle"]:
            if self._reject_if_not_owner():
                return
            self._handle_cron_toggle(payload)
            return
        if parts == ["api", "cron", "schedule"]:
            if self._reject_if_not_owner():
                return
            self._handle_cron_schedule(payload)
            return
        if parts == ["api", "continuous-poll", "start"]:
            if self._reject_if_not_owner():
                return
            self._handle_continuous_poll_start()
            return
        if parts == ["api", "continuous-poll", "stop"]:
            if self._reject_if_not_owner():
                return
            self._handle_continuous_poll_stop()
            return
        if parts == ["api", "continuous-poll", "sources"]:
            if self._reject_if_not_owner():
                return
            self._handle_continuous_poll_sources(payload)
            return
        self._send_json({"error": "not found"}, 404)

    def do_PATCH(self):
        """PATCH /api/continuous-poll/sources — same body as POST."""
        self.do_POST()

    # ------------------------------------------------------------- DELETE
    def do_DELETE(self):
        if self._reject_if_origin_blocked() or self._reject_if_not_owner():
            return
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) == 4 and parts[0:2] == ["api", "jobs"] and parts[3] == "resume":
            self._handle_resume_clear(parts[2])
            return
        if len(parts) == 3 and parts[0:2] == ["api", "jobs"]:
            job_id = parts[2]
            removed = None
            blocked = []
            session_key = None
            with locked_jobs_for_write() as data:
                for j in data["jobs"]:
                    if j.get("id") == job_id:
                        removed = j
                        break
                if removed is None:
                    self._send_json({"error": "not found"}, 404)
                    return
                session_key = removed.get("session_key")
                # Soft-delete: keep row for Deleted trash view; block URLs now.
                if removed.get("status") != "deleted":
                    _bump_job_fill_gen_locked(removed)
                    _mark_job_soft_deleted(
                        removed,
                        deleted_reason="user",
                        status_detail="Deleted by user from dashboard.",
                    )
            # Kill any in-flight fill/tailor so it cannot undelete at fill-end.
            _graceful_stop_fill_session(session_key, job_id=job_id)
            if session_key:
                abort_gateway_session(session_key)
            try:
                close_job_partyrock_tab(job_id, RESUMES_DIR / job_id)
            except Exception as e:
                print(f"warn: PartyRock tab close on delete for {job_id}: {e}")
            try:
                blocked = block_deleted_job(removed, keep_tombstone=True)
            except TypeError:
                blocked = block_deleted_job(removed)
            except Exception as e:
                print(f"warn: block_deleted_job failed: {e}")
            self._send_json({
                "ok": True,
                "deleted": True,
                "soft": True,
                "blocked_urls": blocked,
            })
            return
        self._send_json({"error": "not found"}, 404)

    # ----------------------------------------------------------- handlers
    def _handle_answer(self, job_id, payload):
        answer = payload.get("answer", "")
        if not submit_job_answer(job_id, answer):
            self._send_json({"error": "not found"}, 404)
            return
        self._send_json({"ok": True})

    def _handle_approve_command(self, job_id, payload):
        approve = bool(payload.get("approve"))
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            command = job.get("pending_command") or ""
            job.setdefault("qa_log", []).append(
                {
                    "question": f"[command approval] {command}",
                    "answer": "approved" if approve else "denied",
                    "ts": now_iso(),
                }
            )
            job["pending_command"] = None
            job["question"] = None
            job["status"] = "resuming"
            job["updated_at"] = now_iso()
            session_key = job["session_key"]

        def resume_after_command_decision():
            if approve and command:
                binary = command.split()[0]
                # OpenClaw-free: write the allowlist glob straight to the local
                # exec-approvals JSON (approvals_store), no `openclaw approvals`.
                try:
                    approvals_store.allowlist_add(f"{binary}*", "job-hunter",
                                                  path=EXEC_APPROVALS_FILE)
                except Exception as e:
                    print(f"warn: allowlist add failed: {e}")
                _ensure_job_hunter_ask_off()
                message = f"Approved. Run this exact command now: {command}"
            else:
                message = f"Denied: '{command}'. Do not run it. Find a different approach or ask a different question."
            run_agent_message(session_key, message)

        threading.Thread(target=resume_after_command_decision, daemon=True).start()
        self._send_json({"ok": True})

    def _handle_cancel(self, job_id):
        """Abort in-flight fill/tailor (or stuck/Ready/CAPTCHA).

        Stops subprocesses, wipes fill claim/profiles, and bumps fill_gen so stale
        pipeline threads cannot clobber the post-cancel status. In Progress / Stuck /
        CAPTCHA → Open (``discovered``); Ready stays ``ready_for_review``.
        """
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            status = job.get("status")
            session_key = job.get("session_key")
            with _running_procs_lock:
                proc = _running_procs.get(session_key) if session_key else None
            proc_alive = proc is not None and proc.poll() is None
            # UI offers Cancel for in-progress, stuck/CAPTCHA, resume_ready, and Ready.
            cancellable = (
                status in IN_PROGRESS_STATUSES | NOTIFY_STATUSES
                | {"resume_ready", "ready_for_review"}
                or proc_alive
            )
            if not cancellable:
                self._send_json(
                    {
                        "error": f"job is not running (status={status})",
                        "status": status,
                    },
                    409,
                )
                return
            origin_status = status
            parked_gen = _bump_job_fill_gen_locked(job)
            _park_job_after_cancel(job, origin_status=origin_status)
            resume_kept = bool(job.get("resume_path"))
        _graceful_stop_fill_session(session_key, job_id=job_id)
        if session_key:
            abort_gateway_session(session_key)
        try:
            sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))
            from browser_launch import wipe_fill_profiles_for_job

            wiped = wipe_fill_profiles_for_job(job_id)
            if wiped.get("removed"):
                print(f"[fill] wiped profiles on cancel for {job_id}: {wiped['removed']}")
        except Exception as e:
            print(f"warn: fill profile wipe on cancel for {job_id}: {e}")
        try:
            clear_fill_activity(job_id)
        except Exception as e:
            print(f"warn: clear_fill_activity on cancel for {job_id}: {e}")
        try:
            close_job_partyrock_tab(job_id, RESUMES_DIR / job_id)
        except Exception as e:
            print(f"warn: PartyRock tab close on cancel for {job_id}: {e}")
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            cur = job.get("status")
            # Re-park only if a stale pipeline flipped us back to a live status.
            # Never clobber applied / deleted / a newer Start (fill_gen moved).
            if (
                int(job.get("fill_gen") or 0) == parked_gen
                and cur not in ({"applied", "deleted"} | set(LEGACY_SKIP_STATUSES))
                and (cur in IN_PROGRESS_STATUSES or cur == "cancelled")
            ):
                _park_job_after_cancel(job, origin_status=origin_status)
            out_status = job.get("status")
            out_detail = job.get("status_detail")
            resume_kept = bool(job.get("resume_path")) or resume_kept
        self._send_json(
            {
                "ok": True,
                "status": out_status,
                "status_detail": out_detail,
                "resume_kept": resume_kept,
            }
        )

    def _handle_skip(self, job_id, payload=None):
        """Soft-delete a job (Deleted trash) — no Skipped holding pen.

        Optional payload.reason:
          duplicate → merge URLs into winner when possible, delete loser
          contract / easy_apply / not_us / too_senior / dead_link → deleted + reason
          omitted → deleted_reason=user ("Skipped by user")

        Refuses applied / already-deleted so a stale UI cannot clobber them.
        """
        payload = payload or {}
        reason = str(payload.get("reason") or "").strip().lower()
        preferred_dup = str(payload.get("duplicate_of") or "").strip() or None
        deleted_reason, detail = SKIP_REASON_TO_DELETED.get(
            reason, ("user", "Skipped by user from dashboard.")
        )
        unskippable = {"applied", "deleted"} | set(LEGACY_SKIP_STATUSES)
        block_urls = reason != "duplicate"
        merged_into = None
        deleted_id = job_id
        survivor_id = None
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            cur = job.get("status")
            if cur in unskippable:
                self._send_json(
                    {
                        "error": f"cannot skip job in terminal status (status={cur})",
                        "status": cur,
                    },
                    409,
                )
                return
            session_key = job.get("session_key")
            jobs_list = data.get("jobs") or []
            _bump_job_fill_gen_locked(job)

            if reason == "duplicate":
                try:
                    from dedup_jobs import fold_urls_into_winner
                except Exception as e:
                    print(f"warn: fold_urls_into_winner import failed: {e}")
                    fold_urls_into_winner = None  # type: ignore
                pair = _find_duplicate_merge_pair(jobs_list, job, preferred_dup)
                if pair and fold_urls_into_winner is not None:
                    winner, loser = pair
                    fold_urls_into_winner(winner, loser)
                    winner["updated_at"] = now_iso()
                    merge_detail = (
                        f"Duplicate of {winner.get('id')}: URLs merged onto winner; "
                        f"loser soft-deleted."
                    )
                    _bump_job_fill_gen_locked(loser)
                    _mark_job_soft_deleted(
                        loser,
                        deleted_reason="duplicate",
                        status_detail=merge_detail,
                        duplicate_of=winner.get("id"),
                    )
                    # Mirror dedup_jobs.mark_loser_merged for UI "duplicate of X".
                    if winner.get("id"):
                        loser["merged_from"] = winner.get("id")

                    merged_into = winner.get("id")
                    deleted_id = loser.get("id")
                    survivor_id = winner.get("id")
                    session_key = loser.get("session_key")
                    if winner.get("id") == job_id:
                        winner["status_detail"] = (
                            f"Merged duplicate {loser.get('id')} into this job "
                            f"(alternate apply URLs kept)."
                        )
                        detail = winner["status_detail"]
                    else:
                        detail = merge_detail
                    removed_snap = dict(loser)
                    block_urls = False
                else:
                    _mark_job_soft_deleted(
                        job,
                        deleted_reason="duplicate",
                        status_detail=detail,
                    )
                    removed_snap = dict(job)
                    block_urls = True
            else:
                _mark_job_soft_deleted(
                    job,
                    deleted_reason=deleted_reason,
                    status_detail=detail,
                )
                removed_snap = dict(job)

        if session_key:
            _graceful_stop_fill_session(session_key, job_id=job_id)
            abort_gateway_session(session_key)
        try:
            close_job_partyrock_tab(job_id, RESUMES_DIR / job_id)
        except Exception as e:
            print(f"warn: PartyRock tab close on skip for {job_id}: {e}")
        # Duplicate losers must not tombstone URLs that now live on the winner.
        blocked = []
        if block_urls:
            try:
                blocked = block_deleted_job(removed_snap, keep_tombstone=True)
            except TypeError:
                blocked = block_deleted_job(removed_snap)
            except Exception as e:
                print(f"warn: block_deleted_job on skip for {job_id}: {e}")
        job_removed = deleted_id == job_id
        self._send_json(
            {
                "ok": True,
                "status": "deleted" if job_removed else "discovered",
                "status_detail": detail,
                "deleted_reason": (
                    "duplicate" if reason == "duplicate" else deleted_reason
                ),
                "deleted_id": deleted_id,
                "merged_into": merged_into,
                "survivor_id": survivor_id,
                "blocked_urls": blocked,
            }
        )

    def _handle_restore(self, job_id):
        """Move a deleted (or legacy skipped/cancelled) job back to discovered."""
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            cur = job.get("status")
            restorable = {
                "skipped_manual",
                "skipped_duplicate",
                "skipped_contract",
                "skipped_easy_apply",
                "cancelled",
                "deleted",
            }
            if cur not in restorable:
                self._send_json(
                    {
                        "error": "only deleted (or legacy skipped/cancelled) jobs can be restored",
                        "status": cur,
                    },
                    409,
                )
                return
            was_deleted = cur == "deleted" or cur in LEGACY_SKIP_STATUSES
            job["status"] = "discovered"
            job["status_detail"] = "Restored to open from dashboard."
            job["updated_at"] = now_iso()
            if was_deleted or cur == "deleted":
                job.pop("deleted_at", None)
                job.pop("deleted_reason", None)
            job.pop("duplicate_of", None)
            _append_timeline_locked(
                job,
                _timeline_entry(
                    event="restored",
                    detail=job["status_detail"],
                    at=job["updated_at"],
                ),
            )
            job_snapshot = dict(job)
        if was_deleted:
            try:
                unblock_job(job_snapshot)
            except Exception as e:
                print(f"warn: unblock_job on restore for {job_id}: {e}")
        self._send_json({"ok": True, "status": "discovered"})

    def _handle_mark_submitted(self, job_id):
        """The agent never clicks Submit - it can't know when a real
        submission happens on the actual external site, so this is purely
        a manual action the user takes after they've actually done it."""
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            session_key = job.get("session_key")
            applied_at = now_iso()
            job["status"] = "applied"
            job["status_detail"] = "Marked as applied by user from dashboard."
            _bump_job_fill_gen_locked(job)
            job["applied_at"] = applied_at
            job["updated_at"] = applied_at
            # Phase 5: never leave Applied without a mailing address when the
            # resume city → fixture bank can resolve one (same as backfill).
            if not str(job.get("applied_address") or "").strip():
                resolved = resolve_applied_address_for_job(job)
                if resolved:
                    job["applied_address"] = resolved
            # Email applied using = contact email parsed from that job's resume.
            stamp_applied_email_if_missing(job)
            _append_timeline_locked(
                job,
                _timeline_entry(
                    event="applied",
                    detail=job["status_detail"],
                    at=job["updated_at"],
                ),
            )
            company, role = job.get("company"), job.get("title")
        # DASH2-006: kill in-flight fill/tailor like Cancel/Delete so Chromium
        # does not keep running after status is already applied.
        _graceful_stop_fill_session(session_key, job_id=job_id)
        if session_key:
            abort_gateway_session(session_key)
        _release_fill_job(job_id)
        try:
            clear_fill_activity(job_id)
        except Exception as e:
            print(f"warn: clear_fill_activity on mark-applied for {job_id}: {e}")
        try:
            sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))
            from fill_pause import stop_native_hud

            stop_native_hud()
        except Exception as e:
            print(f"warn: stop native HUD on mark-applied for {job_id}: {e}")
        try:
            sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))
            from browser_launch import wipe_fill_profiles_for_job

            wiped = wipe_fill_profiles_for_job(job_id)
            if wiped.get("removed"):
                print(
                    f"[fill] wiped profiles on mark-applied for {job_id}: {wiped['removed']}"
                )
        except Exception as e:
            print(f"warn: fill profile wipe on mark-applied for {job_id}: {e}")
        if company:
            try:
                cmd = [PYTHON_BIN, str(ROOT / "scripts" / "tracker.py"), "update-status",
                       "--company", company, "--status", "Submitted"]
                if role:
                    # Without --role, tracker.py's update-status matches
                    # every row for this company - real observed impact:
                    # JPMorganChase alone has 12 tracked roles, so marking
                    # ONE of them submitted would have silently flipped
                    # all 12 rows to "Submitted" in the Excel tracker.
                    cmd += ["--role", role]
                subprocess.run(cmd, capture_output=True, timeout=15)
            except Exception as e:
                print(f"warn: failed to update tracker status for {job_id}: {e}")
        # Idempotent cleanup for legacy/manual holds; active tabs for other jobs
        # are tracked separately and left untouched.
        try:
            pr_close = close_job_partyrock_tab(job_id, RESUMES_DIR / job_id)
            if pr_close.get("target_id"):
                print(
                    f"PartyRock tab for {job_id}: {pr_close.get('reason')} "
                    f"target={pr_close.get('target_id')}"
                )
        except Exception as e:
            print(f"warn: PartyRock tab close on mark-applied for {job_id}: {e}")
        self._send_json({"ok": True, "status": "applied"})

    @staticmethod
    def _job_needs_enrich_resolve(job: dict) -> bool:
        """True when apply URL is still LinkedIn/aggregator and worth resolving."""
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
        return rau.needs_apply_resolution(job)

    def _handle_resolve_apply(self, job_id, payload=None):
        """Resolve company ATS apply URL (LinkedIn session redirect and/or public search).

        High confidence upgrades apply_url (LinkedIn kept on job_url/alts).
        Medium records a candidate without overwriting. Easy Apply / no ATS
        host / Workday-iCIMS / CAPTCHA stay as-is. Default write=True (user
        clicked); pass ``{"write": false}`` for dry-run.
        """
        payload = payload or {}
        if _try_enqueue_job_action(self, "resolve-apply", job_id, payload):
            return
        write = True if "write" not in payload else bool(payload.get("write"))
        try:
            import resolve_apply_urls as rau
        except ImportError as e:
            self._send_json({"error": f"resolver unavailable: {e}"}, 500)
            return
        try:
            out = rau.resolve_job_id(str(job_id), write=write)
        except Exception as e:
            self._send_json({"error": str(e)[:300]}, 500)
            return
        if not isinstance(out, dict):
            self._send_json({"error": "resolver returned nothing"}, 500)
            return
        if not out.get("ok"):
            err = str(out.get("error") or "resolve failed")
            code = 404 if "no job found" in err.lower() else 400
            self._send_json(out, code)
            return
        self._send_json(out)

    def _handle_fetch_jd(self, job_id, payload=None):
        """Fetch full JD from apply URL (API/HTML extract; never submit, never CAPTCHA)."""
        payload = payload or {}
        if _try_enqueue_job_action(self, "fetch-jd", job_id, payload):
            return
        force = bool(payload.get("force"))
        try:
            import backfill_missing_jds as bfm
        except ImportError as e:
            self._send_json({"error": f"fetch unavailable: {e}"}, 500)
            return
        with _lock:
            data = read_jobs()
            job = Handler._job(self, data, job_id)
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            snap = dict(job)
        fetch_timeout_s = 85
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(bfm.fetch_jd_for_job_record, snap, force=force)
            try:
                out = future.result(timeout=fetch_timeout_s)
            except concurrent.futures.TimeoutError:
                self._send_json(
                    {
                        "ok": False,
                        "reason": "timeout",
                        "message": (
                            "Fetch JD timed out — try again or paste the JD manually."
                        ),
                    },
                    504,
                )
                return
        if out.get("skipped"):
            self._send_json({**out, "job": slim_job_for_list(snap)})
            return
        if not out.get("ok"):
            reason = str(out.get("reason") or "")
            if out.get("stamp_blocked") or reason in (
                "blocked",
                "challenge",
                "captcha",
                "jd_fetch_blocked",
                "jd_fetch_challenge",
            ):
                with self._locked_job(job_id) as (_data, job):
                    if job is not None:
                        bfm.stamp_jd_fetch_blocked(job, reason)
                        response_job = slim_job_for_list(job)
                    else:
                        response_job = None
                _invalidate_jobs_list_cache()
                payload = {**out, "job": response_job}
                self._send_json(payload, 400)
                return
            code = 404 if reason == "missing job id" else 400
            self._send_json(out, code)
            return
        text = (out.get("text") or "").strip()
        with self._locked_job(job_id) as (_data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            bfm.write_full_description(job_id, text)
            bfm.apply_jd_fields(job, text)
            job.pop("jd_fetch_status", None)
            job.pop("jd_fetch_reason", None)
            job.pop("jd_fetch_message", None)
            job.pop("jd_fetch_at", None)
            job["updated_at"] = now_iso()
            response_job = slim_job_for_list(job)
            cleaned = sanitize_job_description_for_display(text)
        _invalidate_jobs_list_cache()
        self._send_json({
            "ok": True,
            "method": out.get("method"),
            "chars": out.get("chars"),
            "job_description": cleaned,
            "source": "jd_full.txt",
            "job": response_job,
        })

    def _handle_enrich(self, job_id, payload=None):
        """Resolve ATS apply URL if needed, then fetch JD if incomplete."""
        payload = payload or {}
        if _try_enqueue_job_action(self, "enrich", job_id, payload):
            return
        force_jd = bool(payload.get("force"))
        write = True if "write" not in payload else bool(payload.get("write"))
        result: dict = {
            "ok": True,
            "resolved": False,
            "jd_filled": False,
            "resolve_method": None,
            "jd_method": None,
            "error": None,
        }
        with _lock:
            data = read_jobs()
            job = Handler._job(self, data, job_id)
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            snap = dict(job)

        resolve_out: dict | None = None
        if Handler._job_needs_enrich_resolve(snap):
            try:
                import resolve_apply_urls as rau
            except ImportError as e:
                self._send_json({"error": f"resolver unavailable: {e}"}, 500)
                return
            try:
                resolve_out = rau.resolve_job_id(str(job_id), write=write)
            except Exception as e:
                self._send_json({**result, "ok": False, "error": str(e)[:300]}, 500)
                return
            if not isinstance(resolve_out, dict) or not resolve_out.get("ok"):
                err = str((resolve_out or {}).get("error") or "resolve failed")
                code = 404 if "no job found" in err.lower() else 400
                self._send_json({**result, "ok": False, "error": err}, code)
                return
            result["resolve_method"] = resolve_out.get("method") or resolve_out.get("reason")
            conf = str(resolve_out.get("confidence") or "")
            if conf == "high" and resolve_out.get("url"):
                result["resolved"] = True
            elif str(resolve_out.get("reason") or "") not in ("", "not_needed"):
                result["error"] = (
                    resolve_out.get("message") or resolve_out.get("reason")
                )
            with _lock:
                data = read_jobs()
                job = Handler._job(self, data, job_id)
                if job is None:
                    self._send_json({"error": "not found"}, 404)
                    return
                snap = dict(job)

        try:
            import backfill_missing_jds as bfm
        except ImportError as e:
            self._send_json({"error": f"fetch unavailable: {e}"}, 500)
            return

        jd_out: dict | None = None
        if force_jd or bfm.needs_jd(snap):
            fetch_timeout_s = 85
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(bfm.fetch_jd_for_job_record, snap, force=force_jd)
                try:
                    jd_out = future.result(timeout=fetch_timeout_s)
                except concurrent.futures.TimeoutError:
                    self._send_json(
                        {
                            **result,
                            "ok": False,
                            "error": (
                                "Fetch JD timed out — try again or paste the JD manually."
                            ),
                            "jd_method": "timeout",
                        },
                        504,
                    )
                    return
            if jd_out.get("skipped"):
                pass
            elif not jd_out.get("ok"):
                reason = str(jd_out.get("reason") or "")
                if jd_out.get("stamp_blocked") or reason in (
                    "blocked",
                    "challenge",
                    "captcha",
                    "jd_fetch_blocked",
                    "jd_fetch_challenge",
                ):
                    with self._locked_job(job_id) as (_data, job):
                        if job is not None:
                            bfm.stamp_jd_fetch_blocked(job, reason)
                            result["job"] = slim_job_for_list(job)
                    _invalidate_jobs_list_cache()
                result["jd_method"] = jd_out.get("method") or reason or None
                jd_err = jd_out.get("message") or reason or "fetch failed"
                result["error"] = result["error"] or jd_err
                if not result["resolved"]:
                    code = 404 if reason == "missing job id" else 400
                    self._send_json({**result, **jd_out}, code)
                    return
            else:
                text = (jd_out.get("text") or "").strip()
                with self._locked_job(job_id) as (_data, job):
                    if job is None:
                        self._send_json({"error": "not found"}, 404)
                        return
                    bfm.write_full_description(job_id, text)
                    bfm.apply_jd_fields(job, text)
                    job.pop("jd_fetch_status", None)
                    job.pop("jd_fetch_reason", None)
                    job.pop("jd_fetch_message", None)
                    job.pop("jd_fetch_at", None)
                    job["updated_at"] = now_iso()
                    result["job"] = slim_job_for_list(job)
                    result["job_description"] = sanitize_job_description_for_display(text)
                    result["source"] = "jd_full.txt"
                    result["chars"] = jd_out.get("chars")
                _invalidate_jobs_list_cache()
                result["jd_filled"] = True
                result["jd_method"] = jd_out.get("method")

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
            and not Handler._job_needs_enrich_resolve(snap)
            and not bfm.needs_jd(snap)
        ):
            result["message"] = "Apply URL and JD already look complete."

        self._send_json(result)

    def _handle_apply_url_edit(self, job_id, payload):
        try:
            apply_url = _validated_apply_url((payload or {}).get("apply_url"))
        except ValueError as e:
            self._send_json({"error": str(e)}, 400)
            return
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            _apply_manual_apply_url(job, apply_url)
            job["updated_at"] = now_iso()
            _append_timeline_locked(
                job,
                _timeline_entry(
                    event="apply_url_edit",
                    detail=f"Apply URL set manually: {apply_url[:160]}",
                    at=job["updated_at"],
                ),
            )
            response_job = slim_job_for_list(job)
        self._send_json({"ok": True, "job": response_job})

    def _handle_jd_edit(self, job_id, payload):
        """Save a user-edited JD to jd_full.txt + jobs.json preview (local only)."""
        try:
            description = _validated_job_description(payload or {})
        except ValueError as e:
            self._send_json({"error": str(e)}, 400)
            return
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            try:
                persist_job_description(job, description)
            except ValueError as e:
                self._send_json({"error": str(e)}, 400)
                return
            except OSError as e:
                self._send_json({"error": str(e)[:300]}, 500)
                return
            job["updated_at"] = now_iso()
            n = len(description)
            _append_timeline_locked(
                job,
                _timeline_entry(
                    event="jd_edit",
                    detail=f"Job description edited locally ({n} chars)",
                    at=job["updated_at"],
                ),
            )
            cleaned = sanitize_job_description_for_display(description)
            response_job = slim_job_for_list(job)
        self._send_json({
            "ok": True,
            "job": response_job,
            "job_description": cleaned,
            "source": "jd_full.txt",
            "chars": len(cleaned),
        })

    def _handle_edit_applied(self, job_id, payload):
        try:
            fields = _validated_applied_edit(payload or {})
        except ValueError as e:
            self._send_json({"error": str(e)}, 400)
            return
        if not fields:
            self._send_json({"error": "no editable fields"}, 400)
            return
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            if job.get("status") != "applied":
                self._send_json({"error": "only applied jobs can be edited here"}, 409)
                return
            if "apply_url" in fields:
                _apply_manual_apply_url(job, fields["apply_url"])
                fields = {k: v for k, v in fields.items() if k != "apply_url"}
            job.update(fields)
            job["updated_at"] = now_iso()
            _append_timeline_locked(
                job,
                _timeline_entry(
                    event="applied_edit",
                    detail="Applied job details edited by user.",
                    at=job["updated_at"],
                ),
            )
            response_job = slim_job_for_list(job)
        self._send_json({"ok": True, "job": response_job})

    def _handle_claim_ready_announcement(self, job_id):
        """Grant the spoken 'ready for review' announcement to one client only.

        Every open dashboard tab polls independently and each has its own
        in-page 'already spoken' set, so a single Ready event was announced
        once per client (observed with 11 connected clients). The flag lives
        on the job record, so exactly one client wins the claim regardless of
        how many tabs are open or whether a page was reloaded. ``_patch_job``
        clears it when the job leaves Ready, so a genuinely new Ready event
        is announced again — once.
        """
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            if job.get("status") != "ready_for_review":
                self._send_json({"speak": False, "reason": "not ready"})
                return
            if job.get("ready_announced"):
                self._send_json({"speak": False, "reason": "already announced"})
                return
            job["ready_announced"] = True
        self._send_json({"speak": True})

    def _handle_resume_upload(self, job_id: str, content_length: int) -> None:
        """Store a user-uploaded resume under resumes/<job_id>/ and set resume_path."""
        ctype = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in ctype.lower():
            self._send_json({"error": "expected multipart/form-data"}, 400)
            return
        if content_length <= 0 or content_length > 25 * 1024 * 1024:
            self._send_json({"error": "invalid or too-large upload"}, 400)
            return
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            if job.get("status") in IN_PROGRESS_STATUSES:
                self._send_json(
                    {
                        "error": (
                            "resume upload blocked while fill/tailor is in progress "
                            "(UI-007). Cancel the run first."
                        ),
                    },
                    409,
                )
                return
        try:
            body = self.rfile.read(content_length)
            filename, file_bytes = _parse_multipart_file(body, ctype)
        except Exception as e:
            self._send_json({"error": f"multipart parse failed: {e}"[:200]}, 400)
            return
        if not file_bytes:
            self._send_json({"error": "empty file"}, 400)
            return
        ext = Path(filename or "resume.pdf").suffix.lower()
        if ext not in (".pdf", ".doc", ".docx"):
            self._send_json(
                {"error": "only .pdf / .doc / .docx resumes are accepted"},
                400,
            )
            return
        # Prefer resume.pdf so Start/Retry / View Resume share one path.
        dest_name = "resume.pdf" if ext == ".pdf" else f"uploaded_resume{ext}"
        job_dir = RESUMES_DIR / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        dest = job_dir / dest_name
        dest.write_bytes(file_bytes)
        try:
            rel = str(dest.relative_to(ROOT))
        except ValueError:
            rel = str(dest)
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            if job.get("status") in IN_PROGRESS_STATUSES:
                self._send_json(
                    {
                        "error": (
                            "resume upload blocked while fill/tailor is in progress "
                            "(UI-007). Cancel the run first."
                        ),
                    },
                    409,
                )
                return
            job["resume_path"] = rel
            sync_job_resume_on_disk(job)
            stamp_applied_email_if_missing(job)
            job["status_detail"] = f"Resume uploaded ({dest_name})."
            job["updated_at"] = now_iso()
            published = None
            if dest.suffix.lower() == ".pdf":
                published = _publish_resume_by_company(job, dest, data)
        detail = f"Uploaded resume → {rel}"
        if published is not None:
            detail += f"; by_company → {published.name}"
        append_fill_activity(
            job_id,
            event="resume",
            detail=detail,
            persist=True,
        )
        payload = {
            "ok": True,
            "resume_path": rel,
            "filename": dest_name,
            "bytes": len(file_bytes),
        }
        if published is not None:
            payload["resume_by_company_path"] = job.get("resume_by_company_path")
        self._send_json(payload)

    def _handle_resume_latex_save(self, job_id: str, payload: dict) -> None:
        """Compile pasted/edited LaTeX, fit to two pages, and set job resume."""
        latex_source = payload.get("latex")
        if not isinstance(latex_source, str):
            self._send_json({"error": "latex must be a string"}, 400)
            return
        if not latex_source.strip():
            self._send_json({"error": "LaTeX source is empty"}, 400)
            return
        if len(latex_source) > RESUME_LATEX_MAX_CHARS:
            self._send_json({"error": "LaTeX source is too large (1 MB max)"}, 413)
            return
        if "\\begin{document}" not in latex_source or "\\end{document}" not in latex_source:
            self._send_json(
                {"error": "LaTeX must include \\begin{document} and \\end{document}"},
                400,
            )
            return
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            if job.get("status") in IN_PROGRESS_STATUSES:
                self._send_json(
                    {"error": "resume editing is blocked while fill/tailor is running. Cancel first."},
                    409,
                )
                return

        job_dir = RESUMES_DIR / job_id
        result = _compile_resume_latex(job_dir, latex_source)
        if not result.get("ok"):
            self._send_json({"error": result.get("error") or "resume compile failed"}, 422)
            return

        resume_pdf = job_dir / "resume.pdf"
        rel = str(resume_pdf.relative_to(ROOT))
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            if job.get("status") in IN_PROGRESS_STATUSES:
                self._send_json(
                    {
                        "error": (
                            "resume compiled, but the job started running before it could "
                            "be selected. Cancel the run, then save again."
                        )
                    },
                    409,
                )
                return
            job["resume_path"] = rel
            sync_job_resume_on_disk(job)
            job["status_detail"] = "LaTeX resume fitted, compiled, and saved."
            job["updated_at"] = now_iso()
            published = _publish_resume_by_company(job, resume_pdf, data)
            response_job = slim_job_for_list(job)
        append_fill_activity(
            job_id,
            event="resume",
            detail=f"LaTeX resume fitted and compiled → {rel}",
            persist=True,
        )
        payload = {
            "ok": True,
            "resume_path": rel,
            "resume_on_disk": True,
            "latex": (job_dir / "resume.tex").read_text(encoding="utf-8"),
            "resume_by_company_path": (
                response_job.get("resume_by_company_path") if published is not None else None
            ),
            "job": response_job,
        }
        if result.get("warning"):
            payload["warning"] = result["warning"]
        self._send_json(payload)

    def _handle_resume_clear(self, job_id: str) -> None:
        """Clear job.resume_path (and local resumes/<id> files) for dossier Clear."""
        cleared = []
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            if job.get("status") in IN_PROGRESS_STATUSES:
                self._send_json(
                    {
                        "error": (
                            "resume clear blocked while fill/tailor is in progress "
                            "(UI-007). Cancel the run first."
                        ),
                    },
                    409,
                )
                return
            job["resume_path"] = None
            job["resume_on_disk"] = False
            job.pop("resume_by_company_path", None)
            job["status_detail"] = "Resume cleared."
            job["updated_at"] = now_iso()
        job_dir = RESUMES_DIR / job_id
        for name in (
            "resume.tex",
            "resume.pdf",
            "uploaded_resume.pdf",
            "uploaded_resume.doc",
            "uploaded_resume.docx",
        ):
            p = job_dir / name
            try:
                if p.is_file():
                    p.unlink()
                    cleared.append(str(p.relative_to(ROOT)))
            except OSError as e:
                print(f"warn: resume clear unlink failed {p}: {e}")
        append_fill_activity(
            job_id,
            event="resume",
            detail="Cleared resume on file" + (f" ({', '.join(cleared)})" if cleared else ""),
        )
        self._send_json({"ok": True, "cleared": cleared})

    def _handle_open_url(self, payload):
        """POST /api/open-url — open apply/application URL in Brave (macOS)."""
        url = str((payload or {}).get("url") or "").strip()
        result = open_url_in_brave(url)
        self._send_json(result, 200 if result.get("ok") else 400)

    def _handle_add_job(self, payload):
        url = (payload.get("url") or "").strip()
        if not url or not url.lower().startswith(("http://", "https://")):
            self._send_json({"error": "a valid http(s) url is required"}, 400)
            return
        if is_url_blocked(url):
            self._send_json({
                "error": "this URL was deleted earlier and is blocked from re-adding",
            }, 409)
            return
        with _lock:
            with locked_jobs_for_write() as data:
                norm = normalize_url(url) or url
                for job in data["jobs"]:
                    for f in ("apply_url", "job_url"):
                        existing = job.get(f)
                        if not existing:
                            continue
                        if existing == url or (normalize_url(existing) or existing) == norm:
                            self._send_json({"error": "a job with this URL already exists", "id": job["id"]}, 409)
                            return
                slug_base = re.sub(r"[^a-z0-9]+", "-", urlparse(url).netloc.lower()).strip("-") or "manual"
                job_id = f"{slug_base}-{int(time.time())}"
                job = {
                    "id": job_id,
                    "company": "",
                    "title": "",
                    "location": "",
                    "source": "manual",
                    "date_posted": None,
                    "job_url": url,
                    "apply_url": url,
                    "job_description": "",
                    "status": "discovered",
                    "status_detail": "Added manually via dashboard - fetching job details...",
                    "question": None,
                    "pending_command": None,
                    "session_key": f"agent:job-hunter:job-{job_id}",
                    "resume_path": None,
                    "created_at": now_iso(),
                    "updated_at": now_iso(),
                    "qa_log": [],
                    "timeline": [],
                }
                _append_timeline_locked(
                    job,
                    _timeline_entry(
                        event="added",
                        detail=job["status_detail"],
                        at=job["created_at"],
                    ),
                )
                data["jobs"].append(job)
        threading.Thread(target=_try_extract_manual_job_details, args=(job_id, url), daemon=True).start()
        self._send_json({"ok": True, "id": job_id})

    def _handle_profile_update(self, payload):
        if not isinstance(payload, dict):
            self._send_json({"error": "expected a JSON object"}, 400)
            return
        PROFILE_FILE.write_text(json.dumps(payload, indent=2))
        self._send_json({"ok": True})

    def _handle_discover(self, payload=None):
        # Only block a duplicate discovery run - a job actively applying
        # no longer needs to block this (jobs.json writes are properly
        # file-locked across processes now, see scripts/jobs_lock.py).
        payload = payload if isinstance(payload, dict) else {}
        # Product lock: no independent Discover when merge is on — use CONTINUOUS.
        if not _poll_orchestrator.independent_discover_allowed():
            self._send_json(
                {
                    "error": (
                        "Independent Discover is disabled — use the CONTINUOUS "
                        "coverage toggle (catch-up + lean poll)."
                    ),
                    "discovery": discovery_status(),
                    "independent_discover_allowed": False,
                },
                409,
            )
            return
        parsed = _parse_enabled_sources(payload)
        enabled = enabled_sources_from_settings() if parsed is None else parsed
        # Persist any region toggles / Built In days / source toggles in POST.
        settings_patch = {
            k: payload[k]
            for k in (
                "builtin_days_since_updated", "discover_us", "discover_india",
                "source_days", "discover_sources", "ats_fetch_mode",
            )
            if k in payload
        }
        if settings_patch:
            try:
                save_discovery_settings(settings_patch)
            except ValueError as e:
                self._send_json(
                    {"error": str(e), "discovery": discovery_status()},
                    400,
                )
                return
        # Gate India-only sources: they never run unless the India region is on.
        regions = enabled_discovery_regions()
        if "india" not in regions:
            enabled = {sid for sid in enabled if sid not in INDIA_ONLY_SOURCE_IDS}
        if not enabled:
            self._send_json(
                {"error": "enable at least one discovery source", "discovery": discovery_status()},
                400,
            )
            return
        # Default: always continue from checkpoint. Explicit fresh=true
        # clears leftover progress and starts a new incremental pass.
        fresh = bool(payload.get("fresh") or payload.get("force_fresh"))
        with _discovery_lock:
            cleanup_only = bool(_discovery_state.get("cleanup_only"))
            resolve_only = bool(_discovery_state.get("resolve_only"))
            busy = bool(_discovery_state.get("running"))
        if busy and cleanup_only:
            if not _preempt_cleanup_for_discovery():
                self._send_json(
                    {"error": "cleanup is already running", "discovery": discovery_status()},
                    409,
                )
                return
        if busy and resolve_only:
            self._send_json(
                {"error": "resolve links is already running", "discovery": discovery_status()},
                409,
            )
            return
        if is_session_running(DISCOVERY_SESSION_KEY) or not _begin_discovery(enabled, fresh=fresh):
            self._send_json({"error": "discovery is already running", "discovery": discovery_status()}, 409)
            return
        threading.Thread(target=run_scout_scrape_then_dedup, daemon=True).start()
        self._send_json({
            "ok": True,
            "started": True,
            "resumed": bool(discovery_status().get("resumed")),
            "fresh": fresh,
            "discovery": discovery_status(),
        })

    def _handle_discover_settings(self, payload=None):
        try:
            settings = save_discovery_settings(
                payload if isinstance(payload, dict) else {}
            )
        except ValueError as e:
            self._send_json({"error": str(e)}, 400)
            return
        self._send_json({"ok": True, **settings})

    def _handle_discover_abort(self, payload=None):
        payload = payload if isinstance(payload, dict) else {}
        source_id = payload.get("source_id") or payload.get("source")
        if payload.get("all") or (isinstance(source_id, str) and source_id.strip().lower() == "all"):
            source_id = None
        elif source_id is not None:
            source_id = str(source_id).strip() or None
        force = bool(payload.get("force"))
        body, code = request_discovery_abort(source_id, force=force)
        self._send_json(body, code)

    def _handle_discover_resolve_links(self, payload=None):
        payload = payload if isinstance(payload, dict) else {}
        with _discovery_lock:
            busy = bool(_discovery_state.get("running"))
            resolve_only = bool(_discovery_state.get("resolve_only"))
            cleanup_only = bool(_discovery_state.get("cleanup_only"))
        if busy:
            msg = (
                "resolve links is already running"
                if resolve_only
                else "cleanup is already running"
                if cleanup_only
                else "discovery is already running"
            )
            self._send_json({"error": msg, "discovery": discovery_status()}, 409)
            return
        limit_raw = payload.get("limit")
        limit: int | None = None
        if limit_raw is not None:
            try:
                limit = int(limit_raw)
            except (TypeError, ValueError):
                self._send_json({"error": "limit must be an integer"}, 400)
                return
            if limit <= 0:
                limit = None
        if not _begin_resolve_links():
            self._send_json(
                {"error": "resolve links is already running", "discovery": discovery_status()},
                409,
            )
            return
        threading.Thread(
            target=_run_resolve_links_standalone,
            kwargs={"limit": limit},
            daemon=True,
            name="resolve-links",
        ).start()
        self._send_json({
            "ok": True,
            "started": True,
            "reliable_only": True,
            "discovery": discovery_status(),
        })

    def _handle_discover_cleanup(self, payload=None):
        with _discovery_lock:
            busy = bool(_discovery_state.get("running"))
            resolve_only = bool(_discovery_state.get("resolve_only"))
            cleanup_only = bool(_discovery_state.get("cleanup_only"))
        if busy:
            if cleanup_only:
                self._send_json(
                    {"error": "cleanup is already running", "discovery": discovery_status()},
                    409,
                )
                return
            # Queue behind resolve/discovery — Discover must not wait on Cleanup.
            _queue_cleanup_pending()
            self._send_json({
                "ok": True,
                "queued": True,
                "discovery": discovery_status(),
            })
            return
        if not _begin_cleanup():
            self._send_json(
                {"error": "cleanup is already running", "discovery": discovery_status()},
                409,
            )
            return
        threading.Thread(
            target=_run_cleanup_manual,
            daemon=True,
            name="discovery-cleanup",
        ).start()
        self._send_json({
            "ok": True,
            "started": True,
            "discovery": discovery_status(),
        })

    def _handle_prune(self, payload=None):
        payload = payload if isinstance(payload, dict) else {}
        try:
            reasons = _normalize_prune_reasons(payload.get("reasons"))
        except ValueError as e:
            self._send_json({"error": str(e)}, 400)
            return
        summary = _run_prune_once({"reasons": reasons}, manual=True)
        self._send_json({"ok": True, **summary, "reasons": reasons})

    def _handle_prune_settings(self, payload=None):
        try:
            settings = save_prune_settings(payload if isinstance(payload, dict) else {})
        except ValueError as e:
            self._send_json({"error": str(e)}, 400)
            return
        self._send_json({"ok": True, **settings})

    def _jobs_export_context(self):
        """Shared JD loader + region config for filtered exports."""

        def _jd_text(job: dict) -> str:
            raw, _src = load_raw_job_description(job)
            if not raw:
                return ""
            return sanitize_job_description_for_display(raw)

        def _search_tokens(tokens: list[str], jobs: list[dict]) -> dict[str, list[str]]:
            return search_jobs_jd_tokens(tokens, jobs=jobs)

        regions = tuple(enabled_discovery_regions())
        return _jd_text, _search_tokens, regions

    def _matched_jobs_for_export(self, payload):
        filters = payload if isinstance(payload, dict) else {}
        try:
            data = read_jobs()
            job_list = list(data.get("jobs") or [])
        except Exception as e:
            self._send_json({"error": f"read jobs failed: {e}"}, 500)
            return None
        _jd_text, _search_tokens, regions = self._jobs_export_context()
        matched = filter_jobs_for_export(
            job_list,
            filters,
            enabled_regions=regions,
            jd_loader=_jd_text,
            search_jd_tokens=_search_tokens,
            is_aggregator=is_aggregator_url,
        )
        return _jd_text, matched

    def _handle_jobs_export_pdf(self, payload):
        """POST /api/jobs/export/pdf — filtered job listing as PDF."""
        ctx = self._matched_jobs_for_export(payload)
        if not ctx:
            return
        _jd_text, matched = ctx
        filters = payload if isinstance(payload, dict) else {}
        try:
            pdf_bytes = build_jobs_export_pdf(
                matched,
                filters=filters,
                jd_loader=_jd_text,
                is_aggregator=is_aggregator_url,
            )
        except Exception as e:
            self._send_json({"error": f"pdf build failed: {e}"}, 500)
            return

        stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
        filename = f"job-hunter-export-{stamp}.pdf"
        self.send_response(200)
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Content-Length", str(len(pdf_bytes)))
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("X-Export-Count", str(len(matched)))
        self.end_headers()
        self.wfile.write(pdf_bytes)

    def _handle_jobs_export_xlsx(self, payload):
        """POST /api/jobs/export/xlsx — filtered job listing as Excel."""
        ctx = self._matched_jobs_for_export(payload)
        if not ctx:
            return
        _jd_text, matched = ctx
        filters = payload if isinstance(payload, dict) else {}
        try:
            xlsx_bytes = build_jobs_export_xlsx(
                matched,
                filters=filters,
                jd_loader=_jd_text,
                is_aggregator=is_aggregator_url,
            )
        except Exception as e:
            self._send_json({"error": f"xlsx build failed: {e}"}, 500)
            return

        stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
        filename = f"job-hunter-export-{stamp}.xlsx"
        self.send_response(200)
        self.send_header(
            "Content-Type",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.send_header("Content-Length", str(len(xlsx_bytes)))
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("X-Export-Count", str(len(matched)))
        self.end_headers()
        self.wfile.write(xlsx_bytes)

    def _handle_empty_deleted(self):
        """Hard-purge status=deleted jobs; keep URL tombstones for dedup.

        Soft-delete already wrote tombstones when each job was deleted.
        Re-calling block_deleted_job once per row rewrote blocked_urls.json
        thousands of times (~100s+), held _lock the whole time, and made the
        Empty Deleted request look like a no-op (UI never refreshed).
        Batch-ensure tombstones once outside the lock, then purge rows.
        """
        with _lock:
            data = read_jobs()
            deleted = [j for j in (data.get("jobs") or []) if j.get("status") == "deleted"]
        blocked_n = 0
        try:
            keys = block_deleted_jobs_batch(deleted, keep_tombstone=True)
            blocked_n = len(keys or [])
        except TypeError:
            for j in deleted:
                try:
                    blocked_n += len(block_deleted_job(j, keep_tombstone=True) or [])
                except TypeError:
                    blocked_n += len(block_deleted_job(j) or [])
                except Exception as e:
                    print(f"warn: empty-deleted block failed for {j.get('id')}: {e}")
        except Exception as e:
            print(f"warn: empty-deleted batch block failed: {e}")
        with _lock:
            with locked_jobs_for_write(allow_purge=True) as data:
                before = len(data.get("jobs") or [])
                data["jobs"] = [
                    j for j in (data.get("jobs") or []) if j.get("status") != "deleted"
                ]
                purged = before - len(data["jobs"])
        self._send_json({"ok": True, "purged": purged, "blocked_keys": blocked_n})

    def _handle_empty_deleted_reason(self, payload=None):
        """Hard-purge deleted jobs whose sidebar reason-group matches ``reason``."""
        payload = payload or {}
        reason_raw = payload.get("reason")
        reason = _normalize_deleted_reason_code(
            "" if reason_raw is None else str(reason_raw)
        )
        with _lock:
            data = read_jobs()
            matched = [
                j
                for j in (data.get("jobs") or [])
                if _job_matches_empty_deleted_reason(j, reason)
            ]
        blocked_n = 0
        try:
            keys = block_deleted_jobs_batch(matched, keep_tombstone=True)
            blocked_n = len(keys or [])
        except TypeError:
            for j in matched:
                try:
                    blocked_n += len(block_deleted_job(j, keep_tombstone=True) or [])
                except TypeError:
                    blocked_n += len(block_deleted_job(j) or [])
                except Exception as e:
                    print(f"warn: empty-deleted-reason block failed for {j.get('id')}: {e}")
        except Exception as e:
            print(f"warn: empty-deleted-reason batch block failed: {e}")
        purge_ids = {j.get("id") for j in matched if j.get("id")}
        with _lock:
            with locked_jobs_for_write(allow_purge=True) as data:
                before = len(data.get("jobs") or [])
                data["jobs"] = [
                    j
                    for j in (data.get("jobs") or [])
                    if not (
                        j.get("status") == "deleted"
                        and (
                            (j.get("id") in purge_ids)
                            if purge_ids
                            else _job_matches_empty_deleted_reason(j, reason)
                        )
                    )
                ]
                purged = before - len(data["jobs"])
        self._send_json(
            {
                "ok": True,
                "purged": purged,
                "reason": reason,
                "blocked_keys": blocked_n,
            }
        )

    def _handle_start(self, job_id, payload=None):
        # Unlocked read first - read_jobs() has its own internal file lock
        # for safe reads, no need for the broader in-process _lock here.
        payload = payload or {}
        try:
            test_mode = _parse_test_mode(payload)
        except ValueError as e:
            self._send_json({"error": str(e)}, 400)
            return
        force_partyrock = False
        if "force_partyrock" in payload:
            raw = payload.get("force_partyrock")
            if isinstance(raw, bool):
                force_partyrock = raw
            elif isinstance(raw, (int, float)):
                force_partyrock = bool(raw)
            else:
                force_partyrock = str(raw).strip().lower() not in (
                    "0", "false", "no", "off", "",
                )
        resume_only = _parse_resume_only(payload)
        # Generate-resume-only always re-runs PartyRock even if a PDF exists,
        # then stops before fill.
        if resume_only:
            force_partyrock = True
        job = self._job(read_jobs(), job_id)
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        # Skip PartyRock when resume already on disk (upload or prior tailor),
        # or when Test Mode toggle disables PartyRock — unless Tailor + fill
        # explicitly forces PartyRock regeneration.
        has_resume = resolve_job_resume_file(job) is not None
        if force_partyrock:
            skip_partyrock = False
        else:
            skip_partyrock = has_resume or (
                bool(test_mode) and _parse_skip_partyrock(payload)
            )
        pr_url = None if skip_partyrock else partyrock_url(test_mode=test_mode)
        pr_mode = (
            "bypassed"
            if skip_partyrock
            else partyrock_mode_label(test_mode=test_mode)
        )
        # Only block re-starting THIS job while it's already running - other
        # jobs and discovery no longer block Start at all. Uses the fast
        # local-only check (no gateway subprocess) so clicking Start →
        # tailoring isn't delayed by an ~15s `openclaw sessions list` round
        # trip. The in-lock status claim below (IN_PROGRESS_STATUSES) is the
        # authoritative double-Start guard, including for gateway agent turns.
        if _session_running_local(job["session_key"]):
            self._send_json({"error": "this job is already running"}, 409)
            return
        with self._locked_job(job_id) as (data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            # Status claim closes the race vs Fast fill (dummy): both paths
            # register _running_procs only after Popen, so a double-click
            # could otherwise start tailor + dummy fill on the same job.
            if job.get("status") in IN_PROGRESS_STATUSES:
                self._send_json({"error": "this job is already running"}, 409)
                return
            # UI-002: refuse second Start on same job while Ready/CAPTCHA hold
            # browser is still live.
            if (
                job.get("status") in _HOLD_BLOCK_STATUSES
                and _fill_hold_browser_active()
            ):
                self._send_json(
                    {
                        "error": (
                            "this job is still held for review/CAPTCHA — "
                            "Mark as applied or close the fill browser before "
                            "starting again"
                        ),
                    },
                    409,
                )
                return
            # Capture before claiming navigating/tailoring so Test Mode fill
            # can restore stuck / blocked_captcha instead of always discovered.
            prior_restore = _dummy_restore_status(job.get("status") or "discovered")
            if skip_partyrock:
                job["status"] = "navigating"
                sync_job_resume_on_disk(job)
                resume_on_disk = resolve_job_resume_file(job)
                if resume_on_disk is not None:
                    display_name = (
                        conventional_resume_filename(job) or "resume on disk"
                    )
                    job["status_detail"] = (
                        f"{_fill_mode_prefix(test_mode)} PartyRock bypassed "
                        f"(resume on disk: {display_name}) — fill only."
                    )
                elif test_mode:
                    job["status_detail"] = (
                        "[DUMMY/TEST] PartyRock bypassed (test mode) — "
                        "dummy fixture + PartyRock skipped; starting fast_fill."
                    )
                else:
                    job["status_detail"] = (
                        f"{_fill_mode_prefix(test_mode)} PartyRock skipped — "
                        "starting fast_fill."
                    )
            else:
                job["status"] = "tailoring"
                sync_job_resume_on_disk(job)
                if resume_only:
                    job["status_detail"] = (
                        f"Started by user from dashboard. Generate resume only via "
                        f"PartyRock ({pr_mode}): {pr_url} — fill will not start."
                    )
                else:
                    job["status_detail"] = (
                        f"Started by user from dashboard. Tailoring resume via PartyRock "
                        f"({pr_mode}): {pr_url}"
                    )
            fill_run_gen = _bump_job_fill_gen_locked(job)
            job["last_start_options"] = {
                "test_mode": test_mode,
                "skip_partyrock": skip_partyrock,
                "force_partyrock": force_partyrock,
                "resume_only": resume_only,
            }
            job["updated_at"] = now_iso()
            _append_timeline_locked(
                job,
                _timeline_entry(
                    event=job["status"],
                    detail=job["status_detail"],
                    at=job["updated_at"],
                ),
            )
        clear_fill_activity(job_id)
        if not skip_partyrock:
            # PartyRock will be used → warm the CDP browser now, concurrently,
            # so it's ready by the time tailor_resume.py connects instead of
            # cold-starting sequentially right before tailoring.
            _prewarm_openclaw_browser_async()
        if skip_partyrock:
            start_detail = (
                "Start queued (dummy fixture / PartyRock skipped)."
                if test_mode
                else (
                    "Start queued (on-disk resume — PartyRock skipped)."
                    if has_resume
                    else "Start queued (PartyRock skipped) — straight to fast_fill."
                )
            )
        elif resume_only:
            start_detail = (
                f"Start queued ({pr_mode}) — generate resume only (no fill)."
            )
        else:
            start_detail = (
                f"Start queued ({pr_mode}). "
                f"{'After PartyRock → fast_fill dummy.' if test_mode else 'After PartyRock → fast_fill real.'}"
            )
        append_fill_activity(job_id, event="start", detail=start_detail, persist=True)
        threading.Thread(
            target=run_tailor_then_fill,
            args=(job_id,),
            kwargs={
                "test_mode": test_mode,
                "skip_partyrock": skip_partyrock,
                "force_partyrock": force_partyrock,
                "restore_status": prior_restore,
                "fill_options": payload,
                "fill_run_gen": fill_run_gen,
                "resume_only": resume_only,
            },
            daemon=True,
        ).start()
        self._send_json({
            "ok": True,
            "test_mode": test_mode,
            "skip_partyrock": skip_partyrock,
            "force_partyrock": force_partyrock,
            "resume_on_disk": has_resume,
            "resume_only": resume_only,
            "partyrock": not skip_partyrock,
            "partyrock_mode": pr_mode,
            "partyrock_url": pr_url,
            "fill_after_tailor": (
                "none"
                if resume_only
                else (
                    "fast_fill_skip_tailor"
                    if skip_partyrock
                    else ("fast_fill_dummy" if test_mode else "fast_fill_real")
                )
            ),
        })

    def _handle_continuous_poll_start(self):
        body, code = _start_coverage_with_catchup()
        self._send_json(body, code)

    def _handle_continuous_poll_stop(self):
        # Abort catch-up Discover if owning the pipeline.
        global _catchup_lookback_override_days, _catchup_active
        was_catchup = _catchup_active or (
            _poll_orchestrator.read_orchestrator(CONTINUOUS_POLL_ORCHESTRATOR_FILE).get("state")
            == "catchup"
        )
        if was_catchup and _discovery_running_blocks_poll():
            try:
                with _discovery_lock:
                    _discovery_state["abort_requested"] = True
            except Exception:
                pass
        body, code = _stop_continuous_poll_supervised()
        _poll_orchestrator.mark_off(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
        _catchup_lookback_override_days = None
        _catchup_active = False
        try:
            heal = _heal_stranded_discovery_checkpoint(reason="poll_off")
            body = {**body, "checkpoint_heal": heal}
        except Exception as e:
            body = {**body, "checkpoint_heal": {"ok": False, "error": str(e)}}
        # Clear pause so we don't auto-restore after abort.
        try:
            _write_continuous_poll_discovery_pause(active=False, restore=False)
        except Exception:
            pass
        self._send_json(body, code)

    def _handle_continuous_poll_sources(self, payload=None):
        try:
            body = save_continuous_poll_sources(payload if isinstance(payload, dict) else {})
        except ValueError as e:
            self._send_json({"error": str(e)}, 400)
            return
        except Exception as e:
            self._send_json({"error": str(e)}, 500)
            return
        self._send_json(body)

    def _handle_cron_toggle(self, payload):
        enable = bool(payload.get("enable"))
        try:
            # OpenClaw-free: persist to local scheduler settings; the in-process
            # DiscoveryScheduler re-reads them each tick, so this takes effect
            # without a restart.
            scheduler_mod.write_settings(enabled=enable)
            updated = _find_cron_job()
            self._send_json({"ok": True, "enabled": enable, "job": _cron_job_public(updated)})
        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def _handle_cron_schedule(self, payload):
        """Update job-hunter-daily cron wall-clock time (keeps daily * * *)."""
        payload = payload or {}
        hour = payload.get("hour")
        minute = payload.get("minute")
        time_raw = payload.get("time")
        if time_raw is not None and (hour is None or minute is None):
            try:
                parts = str(time_raw).strip().split(":")
                hour = int(parts[0])
                minute = int(parts[1]) if len(parts) > 1 else 0
            except (ValueError, IndexError):
                self._send_json({"error": "time must be HH:MM"}, 400)
                return
        try:
            hour = int(hour if hour is not None else 9)
            minute = int(minute if minute is not None else 0)
        except (TypeError, ValueError):
            self._send_json({"error": "hour/minute must be integers"}, 400)
            return
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            self._send_json({"error": "hour 0-23, minute 0-59"}, 400)
            return
        expr = f"{minute} {hour} * * *"
        try:
            # OpenClaw-free: persist the new wall-clock time to local scheduler
            # settings (keeps the daily cadence). The scheduler picks it up.
            scheduler_mod.write_settings(hour=hour, minute=minute)
            updated = _find_cron_job()
            self._send_json({
                "ok": True,
                "expr": expr,
                "hour": hour,
                "minute": minute,
                "time": f"{hour:02d}:{minute:02d}",
                "job": _cron_job_public(updated),
            })
        except Exception as e:
            self._send_json({"error": str(e)}, 500)


def _backfill_company_key_loop() -> None:
    """One-shot: stamp missing/stale company_key from display company.

    Does not rewrite the raw company string. Uses a single jobs.json write
    lock (no nested locked_jobs_for_write).
    """
    _wait_jobs_list_boot()
    try:
        changed = 0
        with _lock:
            with locked_jobs_for_write() as data:
                changed = backfill_company_keys(data)
        if changed:
            print(f"company_key backfill: changed={changed}")
    except Exception as e:
        print(f"warn: company_key backfill failed: {e}")


# Continuous low-priority HTTP apply-resolve for unresolved aggregators
# left over from before Discover's since_iso window. Small batches only.
APPLY_RESOLVE_BACKLOG_INTERVAL_S = 180
APPLY_RESOLVE_BACKLOG_LIMIT = 8
APPLY_RESOLVE_BACKLOG_CONCURRENCY = 3
# Public-search recovery for already-pruned Unresolved URL rows (LinkedIn +
# aggregators). Checkpointed; drains until exhausted across cycles.
# Reliable-only pass (sibling + ATS board API) runs first each cycle and
# ignores the search checkpoint so registry growth can still restore rows.
APPLY_RESOLVE_RERESOLVE_LIMIT = 40
APPLY_RESOLVE_RERESOLVE_WORKERS = 4
APPLY_RESOLVE_RELIABLE_LIMIT = 80
APPLY_RESOLVE_RELIABLE_WORKERS = 6
# Ongoing missing-JD fetch after the one-shot v1 marker (small batches).
MISSING_JD_BACKFILL_INTERVAL_S = 300
MISSING_JD_BACKFILL_LIMIT = 5


def _backfill_missing_jds_loop() -> None:
    """Fetch missing/truncated JDs, re-stamp tags, prune if newly disqualifying.

    First run (no marker): full pass via ``backfill_missing_jds.py``.
    After marker: continuous low-priority ``--force --limit N`` batches so
    new incomplete JDs still get filled without hanging the machine.

    Default on — opt out with JOBHUNTER_DISCOVERY_BACKFILL_JD=0.
    Per-job Fetch JD remains available either way.
    """
    if not _discovery_backfill_jd_enabled():
        return
    _wait_jobs_list_boot()
    script = ROOT / "scripts" / "backfill_missing_jds.py"
    if not script.is_file():
        return
    marker = ROOT / "logs" / "missing_jd_backfill_v1.done"
    py = ROOT / ".venv" / "bin" / "python"
    python = str(py if py.is_file() else sys.executable)

    def _run(cmd: list[str], *, timeout_s: int) -> None:
        import subprocess

        proc = subprocess.run(
            cmd,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        if proc.stdout:
            print(proc.stdout[-2000:])
        if proc.returncode != 0:
            print(
                f"warn: missing JD backfill exited {proc.returncode}: "
                f"{(proc.stderr or '')[-500:]}"
            )

    # One-shot full pass when never completed.
    if not marker.exists():
        try:
            print("missing JD backfill: starting background run…")
            _run([python, str(script)], timeout_s=60 * 45)
            print("missing JD backfill: finished")
        except Exception as e:
            print(f"warn: missing JD backfill failed: {e}")

    # Continuous small batches for jobs that arrive after the marker.
    while True:
        time.sleep(MISSING_JD_BACKFILL_INTERVAL_S)
        if is_session_running(DISCOVERY_SESSION_KEY):
            continue
        try:
            _run(
                [python, str(script), "--force", "--limit", str(MISSING_JD_BACKFILL_LIMIT)],
                timeout_s=60 * 10,
            )
        except Exception as e:
            print(f"warn: missing JD backfill batch failed: {e}")


def _apply_resolve_backlog_loop() -> None:
    """Disabled — apply-URL resolution is manual only by default.

    Policy: no background reresolve of open or deleted-unresolved backlog.
    Discover does not auto-resolve (set ``JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1``
    to restore). Use Discover → Resolve, per-job Resolve ATS/URL, or CLI
    ``resolve_apply_urls.py``. Manual ``--reresolve-deleted`` remains available.
    """
    _wait_jobs_list_boot()
    while True:
        time.sleep(APPLY_RESOLVE_BACKLOG_INTERVAL_S)
        # Intentionally idle — see policy comment above.


def _backfill_multi_opening_loop() -> None:
    """One-shot: mark multi_opening on jobs missing the flag (reads jd_full).

    Runs in a daemon thread so list sort works for existing jobs without
    blocking dashboard startup. Skips jobs that already have a boolean flag.
    """
    _wait_jobs_list_boot()
    try:
        from multi_opening import backfill_multi_opening_flags
    except Exception as e:
        print(f"warn: multi_opening import failed: {e}")
        return
    try:
        changed = 0
        true_count = 0
        with _lock:
            with locked_jobs_for_write() as data:
                needs = any(
                    not isinstance(j.get("multi_opening"), bool)
                    for j in (data.get("jobs") or [])
                )
                if not needs:
                    return
                changed, true_count = backfill_multi_opening_flags(
                    data, only_missing=True
                )
        if changed:
            print(
                f"multi_opening backfill: changed={changed} "
                f"true={true_count}"
            )
    except Exception as e:
        print(f"warn: multi_opening backfill failed: {e}")


def _job_desc_for_backfill(job: dict) -> str:
    """Prefer resumes/<id>/jd_full.txt (canonical), then .md, then preview."""
    job_id = str(job.get("id") or "")
    for name in ("jd_full.txt", "jd_full.md"):
        jd_path = RESUMES_DIR / job_id / name
        if jd_path.is_file():
            try:
                full = jd_path.read_text(encoding="utf-8", errors="replace")
                if full.strip():
                    return full
            except OSError:
                pass
    return job.get("job_description") or ""


def _has_jd_full_for_backfill(job: dict) -> bool:
    job_id = str(job.get("id") or "")
    if not job_id:
        return False
    return any(
        (RESUMES_DIR / job_id / name).is_file()
        for name in ("jd_full.txt", "jd_full.md")
    )


# Bump when detection / full-JD backfill logic changes so stamps get
# another pass (including previously wrong tags, not only undetermined).
_YOE_WM_BACKFILL_MARKER = ROOT / "logs" / "yoe_wm_full_jd_backfill_v4.done"
# Tier-2 display fallbacks (min_yoe_fallback / work_mode_fallback) — separate
# marker so an older strict pass is not the only refresh.
_YOE_WM_FALLBACK_MARKER = ROOT / "logs" / "yoe_wm_fallback_v4.done"
# Salary stamps (display only). Marker under logs/.
_SALARY_BACKFILL_MARKER = ROOT / "logs" / "salary_full_jd_backfill_v2.done"
# Clearance / U.S. Person chips (and prune signals that live only in jd_full).
_CLEARANCE_US_PERSON_BACKFILL_MARKER = ROOT / "logs" / "clearance_us_person_backfill_v1.done"


def _backfill_clearance_us_person_loop() -> None:
    """Stamp clearance / us_person from full JD (preview often truncates ITAR/TS)."""
    _wait_jobs_list_boot()
    try:
        from discovery_filters import stamp_clearance_us_person_tags
    except Exception as e:
        print(f"warn: discovery_filters import failed (clearance/us_person): {e}")
        return
    try:
        force = not _CLEARANCE_US_PERSON_BACKFILL_MARKER.exists()
        changed = 0
        with _lock:
            with locked_jobs_for_write() as data:
                jobs = data.get("jobs") or []
                needs = force or any(
                    "clearance" not in j or "us_person" not in j for j in jobs
                )
                if not needs:
                    return
                for job in jobs:
                    missing = "clearance" not in job or "us_person" not in job
                    refresh = force and (
                        missing
                        or job.get("clearance") is None
                        or job.get("us_person") is None
                        or _has_jd_full_for_backfill(job)
                    )
                    if not missing and not refresh:
                        continue
                    tags = stamp_clearance_us_person_tags(
                        title=job.get("title"),
                        company=job.get("company"),
                        location=job.get("location"),
                        description=_job_desc_for_backfill(job),
                        url=job.get("apply_url") or job.get("job_url"),
                    )
                    prev = (job.get("clearance"), job.get("us_person"))
                    job["clearance"] = tags["clearance"]
                    job["us_person"] = tags["us_person"]
                    if missing or prev != (tags["clearance"], tags["us_person"]):
                        changed += 1
        if force:
            try:
                _CLEARANCE_US_PERSON_BACKFILL_MARKER.parent.mkdir(
                    parents=True, exist_ok=True
                )
                _CLEARANCE_US_PERSON_BACKFILL_MARKER.write_text(
                    f"fields_touched={changed}\n", encoding="utf-8"
                )
            except OSError as e:
                print(f"warn: could not write clearance/us_person backfill marker: {e}")
        if changed:
            print(f"clearance/us_person backfill: fields_set={changed}")
    except Exception as e:
        print(f"warn: clearance/us_person backfill failed: {e}")


def _backfill_salary_loop() -> None:
    """Stamp salary_min/max (+ fallbacks) from full JD. Display only — never prune."""
    _wait_jobs_list_boot()
    try:
        from discovery_filters import extract_salary, extract_salary_fallback
    except Exception as e:
        print(f"warn: discovery_filters import failed (salary): {e}")
        return
    try:
        force = not _SALARY_BACKFILL_MARKER.exists()
        changed = 0
        strict_fixed = 0
        fb_fixed = 0
        with _lock:
            with locked_jobs_for_write() as data:
                jobs = data.get("jobs") or []
                needs = force or any(
                    "salary_min" not in j
                    or "salary_max" not in j
                    or "salary_min_fallback" not in j
                    or "salary_max_fallback" not in j
                    for j in jobs
                )
                if not needs:
                    return
                for job in jobs:
                    missing = (
                        "salary_min" not in job
                        or "salary_max" not in job
                        or "salary_min_fallback" not in job
                        or "salary_max_fallback" not in job
                    )
                    undetermined = job.get("salary_min") is None
                    refresh = force and _has_jd_full_for_backfill(job)
                    if not missing and not refresh:
                        continue
                    title = job.get("title") or ""
                    desc = _job_desc_for_backfill(job)
                    sal = extract_salary(title=title, description=desc)
                    sal_fb = (
                        extract_salary_fallback(title=title, description=desc)
                        if sal is None
                        else None
                    )
                    new_min = (sal or {}).get("min")
                    new_max = (sal or {}).get("max")
                    new_fb_min = (sal_fb or {}).get("min")
                    new_fb_max = (sal_fb or {}).get("max")
                    prev = (
                        job.get("salary_min"),
                        job.get("salary_max"),
                        job.get("salary_min_fallback"),
                        job.get("salary_max_fallback"),
                    )
                    job["salary_min"] = new_min
                    job["salary_max"] = new_max
                    job["salary_min_fallback"] = new_fb_min
                    job["salary_max_fallback"] = new_fb_max
                    cur = (new_min, new_max, new_fb_min, new_fb_max)
                    if cur != prev or missing:
                        changed += 1
                        if new_min is not None and prev[0] != new_min:
                            strict_fixed += 1
                        if new_fb_min is not None and prev[2] != new_fb_min:
                            fb_fixed += 1
        if force:
            try:
                _SALARY_BACKFILL_MARKER.parent.mkdir(parents=True, exist_ok=True)
                _SALARY_BACKFILL_MARKER.write_text(
                    f"strict_fixed={strict_fixed} fb_fixed={fb_fixed} "
                    f"fields_touched={changed}\n",
                    encoding="utf-8",
                )
            except OSError as e:
                print(f"warn: could not write salary backfill marker: {e}")
        if changed:
            print(
                f"salary backfill: fields_set={changed} "
                f"strict_fixed={strict_fixed} fb_fixed={fb_fixed}"
            )
    except Exception as e:
        print(f"warn: salary backfill failed: {e}")


def _backfill_yoe_work_mode_loop() -> None:
    """Stamp min_yoe / work_mode (strict) and display fallbacks from full JD.

    v1 only filled missing keys and read jd_full.md (files are .txt), so many
    jobs kept unknown/null from the truncated jobs.json preview. v2 marker
    forces one recompute pass for undetermined fields when jd_full exists.
    Fallback marker stamps min_yoe_fallback / work_mode_fallback for UI ``~``
    labels without changing prune/excessive strict YOE.
    """
    _wait_jobs_list_boot()
    try:
        from discovery_filters import (
            detect_work_mode,
            detect_work_mode_fallback,
            extract_min_required_yoe,
            extract_min_required_yoe_fallback,
        )
    except Exception as e:
        print(f"warn: discovery_filters import failed: {e}")
        return
    try:
        changed = 0
        mode_fixed = 0
        yoe_fixed = 0
        force_undetermined = not _YOE_WM_BACKFILL_MARKER.exists()
        force_fallback = not _YOE_WM_FALLBACK_MARKER.exists()
        fb_yoe_fixed = 0
        fb_mode_fixed = 0
        fb_changed = 0
        with _lock:
            with locked_jobs_for_write() as data:
                jobs = data.get("jobs") or []
                needs_strict = any(
                    "min_yoe" not in j
                    or "work_mode" not in j
                    or (
                        force_undetermined
                        and _has_jd_full_for_backfill(j)
                    )
                    for j in jobs
                )
                needs_fallback = force_fallback or any(
                    "min_yoe_fallback" not in j or "work_mode_fallback" not in j
                    for j in jobs
                )
                if not needs_strict and not force_undetermined and not needs_fallback:
                    return
                for job in jobs:
                    title = job.get("title") or ""
                    location = job.get("location") or ""
                    missing_yoe = "min_yoe" not in job
                    missing_mode = "work_mode" not in job
                    refresh = force_undetermined and _has_jd_full_for_backfill(job)
                    want_strict = missing_yoe or missing_mode or refresh
                    missing_yoe_fb = "min_yoe_fallback" not in job
                    missing_mode_fb = "work_mode_fallback" not in job
                    want_fallback = force_fallback or missing_yoe_fb or missing_mode_fb
                    if not want_strict and not want_fallback:
                        continue
                    desc = _job_desc_for_backfill(job)
                    if want_strict:
                        if missing_mode or refresh:
                            mode = detect_work_mode(
                                title=title, location=location, description=desc
                            )
                            prev = job.get("work_mode")
                            if mode != prev or missing_mode:
                                if mode != prev:
                                    if mode != "unknown":
                                        mode_fixed += 1
                                    changed += 1
                                job["work_mode"] = mode
                        if missing_yoe or refresh:
                            yoe = extract_min_required_yoe(
                                title=title, description=desc
                            )
                            prev_y = job.get("min_yoe")
                            if yoe != prev_y or missing_yoe:
                                if yoe != prev_y:
                                    if yoe is not None:
                                        yoe_fixed += 1
                                    changed += 1
                                job["min_yoe"] = yoe
                    if want_fallback:
                        # Re-read after possible strict stamps in this same pass.
                        strict_yoe = job.get("min_yoe")
                        strict_mode = job.get("work_mode")
                        yoe_fb = None
                        if strict_yoe is None:
                            yoe_fb = extract_min_required_yoe_fallback(
                                title=title, description=desc
                            )
                        prev_yfb = job.get("min_yoe_fallback")
                        if missing_yoe_fb or force_fallback or yoe_fb != prev_yfb:
                            if yoe_fb != prev_yfb:
                                if yoe_fb is not None:
                                    fb_yoe_fixed += 1
                                fb_changed += 1
                            job["min_yoe_fallback"] = yoe_fb
                        mode_fb = None
                        if strict_mode in (None, "unknown"):
                            wm = detect_work_mode_fallback(
                                title=title, location=location, description=desc
                            )
                            if wm != "unknown":
                                mode_fb = wm
                        prev_mfb = job.get("work_mode_fallback")
                        if missing_mode_fb or force_fallback or mode_fb != prev_mfb:
                            if mode_fb != prev_mfb:
                                if mode_fb is not None:
                                    fb_mode_fixed += 1
                                fb_changed += 1
                            job["work_mode_fallback"] = mode_fb
        if force_undetermined:
            try:
                _YOE_WM_BACKFILL_MARKER.parent.mkdir(parents=True, exist_ok=True)
                _YOE_WM_BACKFILL_MARKER.write_text(
                    f"mode_fixed={mode_fixed} yoe_fixed={yoe_fixed} "
                    f"fields_touched={changed}\n",
                    encoding="utf-8",
                )
            except OSError as e:
                print(f"warn: could not write yoe/wm backfill marker: {e}")
        if force_fallback:
            try:
                _YOE_WM_FALLBACK_MARKER.parent.mkdir(parents=True, exist_ok=True)
                _YOE_WM_FALLBACK_MARKER.write_text(
                    f"mode_fb_fixed={fb_mode_fixed} yoe_fb_fixed={fb_yoe_fixed} "
                    f"fields_touched={fb_changed}\n",
                    encoding="utf-8",
                )
            except OSError as e:
                print(f"warn: could not write yoe/wm fallback marker: {e}")
        if changed:
            print(
                f"min_yoe/work_mode backfill: fields_set={changed} "
                f"mode_fixed={mode_fixed} yoe_fixed={yoe_fixed}"
            )
        if fb_changed:
            print(
                f"min_yoe_fallback/work_mode_fallback backfill: "
                f"fields_set={fb_changed} mode_fb_fixed={fb_mode_fixed} "
                f"yoe_fb_fixed={fb_yoe_fixed}"
            )
    except Exception as e:
        print(f"warn: min_yoe/work_mode backfill failed: {e}")


def _normalize_prune_reasons(raw) -> list[str]:
    if raw is None:
        return list(DEFAULT_PRUNE_REASONS)
    if not isinstance(raw, (list, tuple, set)):
        raise ValueError("reasons must be a list")
    requested = set()
    for reason in raw:
        key = str(reason).strip()
        key = _PRUNE_REASON_ALIASES.get(key, key)
        requested.add(key)
    unknown = requested.difference(PRUNE_REASON_CODES) - _LEGACY_PRUNE_REASON_CODES
    if unknown:
        raise ValueError(f"unknown prune reason: {sorted(unknown)[0]}")
    # Drop legacy codes (staffing/contract/c2c) silently; keep known order.
    return [reason for reason in PRUNE_REASON_CODES if reason in requested]


# Keep in sync with dashboard/static/app.js normalizeDeletedReasonCode /
# deletedReasonGroupKey (Deleted queue category Empty button).
_DELETED_REASON_ALIASES = {
    "clearance": "clearance_or_intel",
    "seniority": "management_track",
    "non_us": "non_us_location",
    "manual": "user",
    "apply_resolve_failed": "unresolved_apply_url",
    "dead_apply_url": "closed_posting",
}


def _normalize_deleted_reason_code(code) -> str:
    """Normalize deleted-reason aliases to the UI group primary code."""
    key = str(code or "").strip().lower()
    if not key:
        return ""
    return _DELETED_REASON_ALIASES.get(key, key)


def _is_closed_posting_reason_key(key) -> bool:
    """True for closed_posting umbrella and concrete dead/* / closed/* stamps."""
    k = str(key or "").strip().lower()
    if not k:
        return False
    if k in ("closed_posting", "dead_apply_url", "dead_link"):
        return True
    return bool(re.match(r"^(dead|closed)/", k))


def _job_deleted_reason_codes(job: dict | None) -> list[str]:
    """Normalized deleted_reason / deleted_reasons list (deduped, order kept)."""
    if not job:
        return []
    raw = job.get("deleted_reason", job.get("deleted_reasons"))
    if raw is None or raw == "":
        return []
    if isinstance(raw, (list, tuple)):
        parts = [str(c).strip() for c in raw if str(c).strip()]
    else:
        parts = [
            s.strip()
            for s in re.split(r"[,|;]+", str(raw))
            if s.strip()
        ]
    seen: set[str] = set()
    out: list[str] = []
    for part in parts:
        n = _normalize_deleted_reason_code(part)
        if not n or n in seen:
            continue
        seen.add(n)
        out.append(n)
    return out


def _job_deleted_reason_group_key(job: dict | None) -> str:
    """Deleted sidebar group key — mirrors app.js deletedReasonGroupKey."""
    codes = _job_deleted_reason_codes(job)
    if codes:
        first = codes[0]
        if _is_closed_posting_reason_key(first):
            return "closed_posting"
        return first
    if job and job.get("closed_posting"):
        return "closed_posting"
    return ""


def _job_matches_empty_deleted_reason(job: dict | None, reason) -> bool:
    """True when a deleted job belongs to the Empty-category reason group."""
    if not job or job.get("status") != "deleted":
        return False
    want = _normalize_deleted_reason_code(reason)
    return _job_deleted_reason_group_key(job) == want


def load_prune_settings() -> dict:
    defaults = {
        "interval_s": AUTO_DELETE_SWEEP_INTERVAL_S,
        "reasons": list(DEFAULT_PRUNE_REASONS),
    }
    with _prune_settings_lock:
        try:
            raw = json.loads(PRUNE_SETTINGS_FILE.read_text())
        except (OSError, json.JSONDecodeError, TypeError):
            return defaults
    try:
        interval_s = int(raw.get("interval_s", defaults["interval_s"]))
        if interval_s not in PRUNE_INTERVALS_S:
            interval_s = defaults["interval_s"]
        if "reasons" not in raw or raw.get("reasons") is None:
            reasons = list(DEFAULT_PRUNE_REASONS)
        else:
            # Soft-load: drop legacy/unknown quietly so old staffing settings
            # don't wipe the whole file back to defaults.
            requested = set()
            for reason in raw.get("reasons") or []:
                key = str(reason).strip()
                key = _PRUNE_REASON_ALIASES.get(key, key)
                if key in PRUNE_REASON_CODES:
                    requested.add(key)
            # One-shot: enable new default ``not_relevant`` when the saved file
            # still looks like the previous full default set (not a custom
            # subset). User can uncheck afterward; ``migrated_not_relevant``
            # prevents re-adding.
            _prior_defaults = frozenset(DEFAULT_PRUNE_REASONS) - {"not_relevant"}
            if (
                "not_relevant" in DEFAULT_PRUNE_REASONS
                and "not_relevant" not in requested
                and not raw.get("migrated_not_relevant")
                and _prior_defaults
                and _prior_defaults.issubset(requested)
            ):
                requested.add("not_relevant")
                try:
                    raw["reasons"] = [
                        code for code in PRUNE_REASON_CODES if code in requested
                    ]
                    raw["migrated_not_relevant"] = True
                    PRUNE_SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
                    tmp = PRUNE_SETTINGS_FILE.with_suffix(
                        PRUNE_SETTINGS_FILE.suffix + ".tmp"
                    )
                    tmp.write_text(json.dumps(raw, indent=2) + "\n")
                    tmp.replace(PRUNE_SETTINGS_FILE)
                except OSError:
                    pass
            reasons = [code for code in PRUNE_REASON_CODES if code in requested]
    except (AttributeError, TypeError, ValueError):
        return defaults
    return {"interval_s": interval_s, "reasons": reasons}


def save_prune_settings(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON object")
    try:
        interval_s = int(payload.get("interval_s"))
    except (TypeError, ValueError):
        raise ValueError("interval_s must be one of the supported intervals")
    if interval_s not in PRUNE_INTERVALS_S:
        raise ValueError("interval_s must be one of 0, 300, 900, 3600, 86400")
    reasons = _normalize_prune_reasons(payload.get("reasons"))
    settings = {"interval_s": interval_s, "reasons": reasons}
    with _prune_settings_lock:
        PRUNE_SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = PRUNE_SETTINGS_FILE.with_suffix(PRUNE_SETTINGS_FILE.suffix + ".tmp")
        tmp.write_text(json.dumps(settings, indent=2) + "\n")
        tmp.replace(PRUNE_SETTINGS_FILE)
    _prune_schedule_wakeup.set()
    return settings


def _auto_delete_sweep_once(reasons: set[str] | None = None) -> tuple[int, dict[str, int]]:
    """Move untouched discovered jobs that match prune rules into Deleted.

    Retries a few times on jobs RMW conflicts so Nest daily sweeps do not
    silently no-op while poll/heal writers are active.
    """
    enabled_reasons = set(PRUNE_REASON_CODES if reasons is None else reasons)
    if not enabled_reasons:
        return 0, {}
    last_err: Exception | None = None
    for attempt in range(1, 4):
        try:
            return _auto_delete_sweep_once_unlocked(enabled_reasons)
        except Exception as e:
            last_err = e
            msg = str(e).lower()
            if "rmw conflict" in msg or "concurrent writer" in msg:
                print(
                    f"warn: auto-delete sweep RMW conflict "
                    f"(attempt {attempt}/3); retrying"
                )
                time.sleep(min(2 * attempt, 5))
                continue
            print(f"warn: auto-delete sweep failed: {e}")
            return 0, {}
    print(f"warn: auto-delete sweep failed after retries: {last_err}")
    return 0, {}


def _auto_delete_sweep_once_unlocked(enabled_reasons: set[str]) -> tuple[int, dict[str, int]]:
    """Single Nest sweep attempt (caller handles RMW retries)."""
    try:
        from discovery_filters import (
            auto_delete_reason,
            not_relevant_prune_reason,
            stamp_clearance_us_person_tags,
        )
    except Exception as e:
        print(f"warn: auto_delete_reason import failed: {e}")
        return 0, {}
    should_prune_unresolved = None
    tombstone_unresolved = None
    if "unresolved_apply_url" in enabled_reasons:
        try:
            from resolve_apply_urls import (
                should_prune_unresolved_apply_url,
                tombstone_unresolved_apply_url,
            )

            should_prune_unresolved = should_prune_unresolved_apply_url
            tombstone_unresolved = tombstone_unresolved_apply_url
        except Exception as e:
            print(f"warn: unresolved_apply_url prune import failed: {e}")
    moved = 0
    by_reason: dict[str, int] = {}
    to_block: list[dict] = []
    with _lock:
        with locked_jobs_for_write() as data:
            now_dt = datetime.now(timezone.utc)
            now = now_dt.isoformat()
            regions = enabled_discovery_regions()
            for i, job in enumerate(data.get("jobs") or []):
                # Cooperative abort: Abort mid-prune must not spin forever
                # on a large jobs.json (known stuck-abort failure mode).
                if i % 25 == 0 and _discovery_abort_requested():
                    print(
                        f"auto-delete sweep: abort requested after {i} job(s) "
                        f"— stopping early (moved={moved})"
                    )
                    break
                if job.get("status") != "discovered":
                    continue
                desc = _job_desc_for_backfill(job)
                tags = stamp_clearance_us_person_tags(
                    title=job.get("title"),
                    company=job.get("company"),
                    location=job.get("location"),
                    description=desc,
                    url=job.get("apply_url") or job.get("job_url"),
                    job_type=job.get("job_type"),
                )
                job["clearance"] = tags["clearance"]
                job["us_person"] = tags["us_person"]
                job["staffing_agency"] = tags["staffing_agency"]
                job["c2c"] = tags["c2c"]
                reason = auto_delete_reason(
                    title=job.get("title"),
                    location=job.get("location"),
                    company=job.get("company"),
                    description=desc,
                    url=job.get("apply_url") or job.get("job_url"),
                    job_type=job.get("job_type"),
                    regions=regions,
                )
                if not reason and "not_relevant" in enabled_reasons:
                    reason = not_relevant_prune_reason(
                        title=job.get("title"),
                        description=desc,
                    )
                # Excluded job types (intern/…) always prune via contract;
                # staffing/C2C stay Open with chips above.
                if reason == "contract":
                    pass
                elif reason not in enabled_reasons:
                    reason = None
                if not reason and "stale_listing" in enabled_reasons:
                    # Exact date_posted only (same as isStaleListing).
                    # Never created_at; date_posted_fallback (~) never prunes.
                    posted = job.get("date_posted")
                    try:
                        posted_dt = datetime.fromisoformat(
                            str(posted or "").replace("Z", "+00:00")
                        )
                        if posted_dt.tzinfo is None:
                            posted_dt = posted_dt.replace(tzinfo=timezone.utc)
                        if (now_dt - posted_dt.astimezone(timezone.utc)).total_seconds() > (
                            STALE_LISTING_MAX_AGE_DAYS * 86400
                        ):
                            reason = "stale_listing"
                    except (TypeError, ValueError):
                        pass
                if (
                    not reason
                    and tombstone_unresolved is not None
                    and should_prune_unresolved is not None
                    and should_prune_unresolved(job)
                ):
                    # Sets deleted_reason / chip / status_detail (sanitized).
                    tombstone_unresolved(job)
                    reason = "unresolved_apply_url"
                if not reason:
                    continue
                if reason != "unresolved_apply_url":
                    job["status"] = "deleted"
                    job["deleted_at"] = now
                    job["deleted_reason"] = reason
                    job["updated_at"] = now
                moved += 1
                by_reason[str(reason or "unknown")] = (
                    by_reason.get(str(reason or "unknown"), 0) + 1
                )
                # Snapshot for tombstones AFTER releasing _lock + jobs EX
                # flock — block_deleted_job takes its own blocked_urls flock
                # and must not run while we hold the jobs write lock.
                to_block.append({
                    "id": job.get("id"),
                    "apply_url": job.get("apply_url"),
                    "job_url": job.get("job_url"),
                    "alternate_urls": list(job.get("alternate_urls") or []),
                })
    for snap in to_block:
        try:
            block_deleted_job(snap, keep_tombstone=True)
        except TypeError:
            try:
                block_deleted_job(snap)
            except Exception as e:
                print(f"warn: block on auto-delete {snap.get('id')}: {e}")
        except Exception as e:
            print(f"warn: block on auto-delete {snap.get('id')}: {e}")
    if moved:
        print(
            f"auto-delete sweep: moved={moved} "
            f"by_reason={by_reason or {}}"
        )
    return moved, by_reason


def _backfill_auto_delete_loop() -> None:
    """Background Nest prune on ``prune_settings.json`` interval.

    When ``interval_s`` > 0 (e.g. daily 86400), runs Nest reasons from settings
    without requiring a Prune button click. ``interval_s`` 0 parks until
    settings change wakes the loop. Manual Prune still runs closed_posting HTTP
    sweep; this auto path uses ``_run_prune_once(..., manual=False)``.

    Runs one sweep soon after boot (so restart clears debt), then sleeps the
    configured interval between subsequent sweeps.
    """
    _wait_jobs_list_boot()
    print("nest auto-prune: loop started (interval from prune_settings.json)")
    first_pass = True
    while True:
        _prune_schedule_wakeup.clear()
        settings = load_prune_settings()
        interval_s = int(settings.get("interval_s") or 0)
        if interval_s <= 0:
            print("nest auto-prune: idle (interval_s=0); waiting for settings")
            first_pass = True
            _prune_schedule_wakeup.wait()
            continue
        if first_pass:
            # Brief settle so list boot / stranded startup heal can finish.
            _prune_schedule_wakeup.wait(15)
            first_pass = False
        else:
            print(f"nest auto-prune: sleeping {interval_s}s then sweeping")
            changed = _prune_schedule_wakeup.wait(interval_s)
            if changed:
                # Settings changed — re-read interval next iteration.
                continue
        try:
            # Heal stranded listings before Nest sweep so day-roll orphans
            # are ingested, then Nest-pruned in the same maintenance window.
            try:
                _run_coverage_self_heal_once(reason="nest_interval")
            except Exception as e:
                print(f"warn: nest-interval coverage heal failed: {e}")
            summary = _run_prune_once(settings, manual=False)
            print(
                f"nest auto-prune: moved={summary.get('moved')} "
                f"by_reason={summary.get('by_reason') or {}}"
            )
        except Exception as e:
            print(f"warn: nest auto-prune sweep failed: {e}")


def _run_closed_posting_liveness_once(
    *,
    limit: int | None = None,
    manual: bool = False,
) -> tuple[int, dict | None]:
    """HTTP-check oldest Open ATS/company URLs; prune clear 404/closed only.

    Mixed ATS + company careers (skips pure LinkedIn/aggregators). Soft failures
    never prune. Concrete deleted_reason: dead/404, closed/lever, closed/greenhouse, …
    """
    try:
        from link_liveness import sweep_closed_postings
    except Exception as e:
        print(f"warn: link_liveness import failed: {e}")
        return 0, None
    batch_limit = CLOSED_POSTING_PRUNE_LIMIT if limit is None else limit
    skip_recent_s = None if manual else 6 * 3600
    try:
        merged: dict = {
            "considered": 0,
            "checked": 0,
            "dead": 0,
            "alive": 0,
            "soft_fail": 0,
            "pruned": 0,
            "pruned_by_reason": {},
            "pruned_by_host": {},
            "checked_by_host": {},
        }
        max_passes = 500 if manual else CLOSED_POSTING_PRUNE_BATCHES
        for _ in range(max(1, int(max_passes))):
            summary = sweep_closed_postings(
                write=True,
                limit=batch_limit,
                batches=1,
                concurrency=CLOSED_POSTING_PRUNE_CONCURRENCY,
                timeout_s=CLOSED_POSTING_PRUNE_TIMEOUT_S,
                skip_recently_checked_s=skip_recent_s,
            )
            for key in (
                "considered",
                "checked",
                "dead",
                "alive",
                "soft_fail",
                "pruned",
            ):
                merged[key] = int(merged.get(key) or 0) + int(summary.get(key) or 0)
            for counter_key in (
                "pruned_by_reason",
                "pruned_by_host",
                "checked_by_host",
            ):
                bucket = merged[counter_key]
                for k, v in (summary.get(counter_key) or {}).items():
                    bucket[str(k)] = int(bucket.get(str(k), 0)) + int(v or 0)
            if not manual:
                break
            checked = int(summary.get("checked") or 0)
            if checked == 0 or checked < batch_limit:
                break
        pruned = int(merged.get("pruned") or 0)
        checked = int(merged.get("checked") or 0)
        if checked:
            print(
                f"closed_posting liveness: manual={manual} checked={checked} "
                f"dead={merged.get('dead')} soft_fail={merged.get('soft_fail')} "
                f"pruned={pruned} reasons={sorted((merged.get('pruned_by_reason') or {}).keys())} "
                f"by_reason={merged.get('pruned_by_reason') or {}} "
                f"by_host={merged.get('pruned_by_host') or {}}"
            )
        if pruned:
            _invalidate_jobs_list_cache()
        return pruned, merged if checked else None
    except Exception as e:
        print(f"warn: closed_posting liveness failed: {e}")
        return 0, None


def _run_prune_once(settings: dict, *, manual: bool = False) -> dict:
    """Run one prune pass with the persisted rule selection.

    ``manual=True`` (Prune button): full closed_posting HTTP sweep (all ATS).
    Returns moved count plus per-reason breakdown for UI feedback.
    """
    reasons = set(settings.get("reasons") or [])
    local_reasons = reasons - {"closed_posting"}
    by_reason: dict[str, int] = {}
    moved = 0
    closed_posting: dict | None = None
    if local_reasons:
        local_moved, local_by = _auto_delete_sweep_once(local_reasons)
        moved += local_moved
        by_reason.update(local_by)
    if "closed_posting" in reasons:
        closed_moved, closed_posting = _run_closed_posting_liveness_once(
            manual=manual
        )
        moved += closed_moved
        for k, v in (closed_posting or {}).get("pruned_by_reason", {}).items():
            by_reason[str(k)] = int(by_reason.get(str(k), 0)) + int(v or 0)
    return {
        "moved": moved,
        "by_reason": by_reason,
        "closed_posting": closed_posting,
    }


def _run_scheduled_prune_once(settings: dict) -> int:
    """Backward-compatible wrapper — returns moved count only."""
    return int(_run_prune_once(settings, manual=False).get("moved") or 0)


def _install_lifecycle_signal_handlers() -> None:
    """SIGTERM/SIGINT → same teardown as /api/shutdown (tracked child trees).

    launch_dashboard.sh may kill this process when the Desktop applet gets
    Cmd+Q; without handlers, start_new_session children (fills/discovery)
    would be orphaned.
    """

    def _on_signal(signum: int, _frame) -> None:
        try:
            name = signal.Signals(signum).name
        except (ValueError, AttributeError):
            name = str(signum)
        # Run teardown off the signal handler so killpg/wait are safer.
        threading.Thread(
            target=shutdown_dashboard_stack,
            args=(f"signal {name}",),
            daemon=True,
            name="dashboard-signal-shutdown",
        ).start()

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _on_signal)
        except (ValueError, OSError) as e:
            print(f"warn: could not install handler for {sig}: {e}")


def _stamp_jd_incomplete_into_jobs() -> int:
    """Persist jd_incomplete onto jobs.json so list skips per-row jd_full I/O.

    Stamps missing bools and re-checks rows already marked incomplete (full
    JD may have landed later without refreshing the stamp). JD reads happen
    *outside* the jobs exclusive lock so cold /api/jobs is not blocked.
    """
    with _lock:
        data = read_jobs()
        need = [
            dict(job)
            for job in (data.get("jobs") or [])
            if job.get("id")
            and (
                not isinstance(job.get("jd_incomplete"), bool)
                or job.get("jd_incomplete") is True
            )
        ]
    if not need:
        return 0

    stamps: dict[str, bool] = {}
    for job in need:
        jid = str(job.get("id") or "").strip()
        if not jid:
            continue
        raw, _src = load_raw_job_description(job)
        stamps[jid] = looks_truncated_jd(raw)

    if not stamps:
        return 0

    changed = 0
    with _lock:
        with locked_jobs_for_write() as data:
            for job in data.get("jobs") or []:
                jid = str(job.get("id") or "").strip()
                if jid not in stamps:
                    continue
                new_val = stamps[jid]
                if job.get("jd_incomplete") is new_val:
                    continue
                job["jd_incomplete"] = new_val
                changed += 1
    if changed:
        _invalidate_jobs_list_cache()
    return changed


def _startup_reconcile_async() -> None:
    """Orphan + triage migrate after listen — never block first HTML/API."""
    try:
        orphaned = _force_stuck_orphaned_in_progress(ignore_age=True)
        if orphaned:
            print(
                f"reconcile startup: force-stuck {len(orphaned)} orphaned "
                f"in-progress job(s): {', '.join(orphaned[:8])}"
                + ("…" if len(orphaned) > 8 else "")
            )
    except Exception as e:
        print(f"warn: startup orphan reconcile failed: {e}")
    try:
        triage = migrate_triage_holding_pen_once()
        if triage.get("skipped_to_deleted") or triage.get("cancelled_to_open"):
            print(
                "triage migrate: "
                f"{triage.get('skipped_to_deleted', 0)} skipped_* → deleted, "
                f"{triage.get('cancelled_to_open', 0)} cancelled → open"
            )
    except Exception as e:
        print(f"warn: triage holding-pen migration failed: {e}")
    # Do NOT call sweep_unresolved_apply_urls on startup. Unresolved apply URLs
    # stay in Open with a chip; soft-delete only via opt-in Prune checkbox.
    # No startup HTTP closed-posting prune — rule-based only in completion pipeline.


def _wait_jobs_list_boot(timeout: float = 120.0) -> None:
    """Heavy JD backfills wait so cold /api/jobs wins the disk/GIL first."""
    if not _jobs_list_boot_ready.wait(timeout=timeout):
        print("warn: jobs list boot ready timed out; continuing backfill")


def _prewarm_jobs_list_cache() -> None:
    """Stamp incompleteness then build /api/jobs so first paint stays fast."""
    try:
        try:
            n = _stamp_jd_incomplete_into_jobs()
            if n:
                print(f"jd_incomplete stamp: changed={n}")
        except Exception as e:
            print(f"warn: jd_incomplete stamp failed: {e}")
        try:
            t0 = time.perf_counter()
            body, _etag = _cached_jobs_list_response(
                limit=_JOBS_LIST_DEFAULT_PAGE_SIZE, offset=0
            )
            print(
                f"jobs list prewarm: {len(body)} bytes in "
                f"{time.perf_counter() - t0:.2f}s (page 0)"
            )
        except Exception as e:
            print(f"warn: jobs list prewarm failed: {e}")
    finally:
        _jobs_list_boot_ready.set()


def main():
    global _http_server
    _apply_dashboard_env_defaults()
    # Do NOT start OpenClaw/PartyRock CDP or Chrome-for-Testing here —
    # only dashboard UI Chrome is opened by launch_dashboard.sh. PartyRock
    # CDP starts on demand via _ensure_openclaw_managed_browser() when a
    # Start/tailor path needs it; CfT is launched by Playwright fill.
    _install_lifecycle_signal_handlers()
    # Listen ASAP. Orphan reconcile / triage / list prewarm run as daemons
    # so Refresh and cold open are not blocked on jobs.json sweeps.
    threading.Thread(
        target=_startup_reconcile_async,
        daemon=True,
        name="startup-reconcile",
    ).start()
    if _discovery_auto_resume_enabled():
        threading.Thread(
            target=_startup_discovery_recovery,
            daemon=True,
            name="discovery-startup-recovery",
        ).start()
    else:
        print(
            "discovery auto-resume: disabled "
            "(unset JOBHUNTER_DISCOVERY_AUTO_RESUME or set =1 to re-enable)"
        )
        # Still heal stranded catch-up / incomplete merge + pause reconcile.
        threading.Thread(
            target=_startup_discovery_recovery,
            daemon=True,
            name="discovery-startup-heal",
        ).start()
    if _discovery_auto_maintenance_enabled():
        threading.Thread(
            target=_discovery_maintenance_loop,
            daemon=True,
            name="discovery-maintenance",
        ).start()
    else:
        print(
            "discovery auto-maintenance: disabled "
            "(set JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE=0 to disable)"
        )
    threading.Thread(target=reconcile_loop, daemon=True).start()
    threading.Thread(target=notify_stuck_jobs_loop, daemon=True).start()
    # OpenClaw-free daily coverage scheduler (replaces `openclaw cron`).
    # Merge on → POST /api/continuous-poll/start (catch-up+poll); never raw Discover.
    # Merge off → legacy POST /api/discover.
    try:
        _bind_host_env = (os.environ.get("JOBHUNTER_DASHBOARD_HOST") or "127.0.0.1").strip()
        _sched_host = "127.0.0.1" if _bind_host_env in ("", "0.0.0.0") else _bind_host_env
        try:
            _sched_port = int((os.environ.get("JOBHUNTER_DASHBOARD_PORT") or "8787").strip())
        except ValueError:
            _sched_port = 8787
        scheduler_mod.DiscoveryScheduler(host=_sched_host, port=_sched_port).start()
    except Exception as e:
        print(f"warn: could not start discovery scheduler: {e}")
    threading.Thread(target=_ui_watchdog_loop, daemon=True, name="ui-lifecycle-watchdog").start()
    threading.Thread(
        target=_backfill_company_key_loop,
        daemon=True,
        name="company-key-backfill",
    ).start()
    if (os.environ.get("JOBHUNTER_SEPARATE_WORKER") or "").strip() in (
        "1",
        "true",
        "yes",
    ):
        print("missing JD backfill: owned by jobhunter worker (not web)")
    else:
        threading.Thread(
            target=_backfill_missing_jds_loop,
            daemon=True,
            name="missing-jd-backfill",
        ).start()
    threading.Thread(
        target=_backfill_multi_opening_loop,
        daemon=True,
        name="multi-opening-backfill",
    ).start()
    threading.Thread(
        target=_backfill_yoe_work_mode_loop,
        daemon=True,
        name="yoe-work-mode-backfill",
    ).start()
    threading.Thread(
        target=_backfill_salary_loop,
        daemon=True,
        name="salary-backfill",
    ).start()
    threading.Thread(
        target=_backfill_clearance_us_person_loop,
        daemon=True,
        name="clearance-us-person-backfill",
    ).start()
    # Nest auto-prune: honors logs/prune_settings.json interval_s (>0 → schedule).
    # Was defined but never started — Open Nest debt piled up for weeks.
    threading.Thread(
        target=_backfill_auto_delete_loop,
        daemon=True,
        name="nest-auto-prune",
    ).start()
    # Auto prune on startup/completion pipeline; manual Prune still runs full HTTP sweep.
    # apply-resolve backlog thread removed — resolution runs in completion pipeline.
    # PID file for launch_dashboard.sh wait/cleanup (best-effort).
    # Companion files (also under logs/): dashboard_launcher.pid,
    # dashboard_chrome.pid — see launch_dashboard.sh header.
    try:
        pid_path = ROOT / "logs" / "dashboard_server.pid"
        pid_path.parent.mkdir(parents=True, exist_ok=True)
        pid_path.write_text(str(os.getpid()))
    except OSError as e:
        print(f"warn: could not write dashboard pid file: {e}")
    try:
        from jobhunter import roles as _jh_roles

        os.environ.setdefault("JOBHUNTER_ROLE", "web")
        _jh_roles.write_heartbeat("web")
    except Exception as e:
        print(f"warn: could not write web role heartbeat: {e}")
    # Host/port default to loopback:8787 (unchanged macOS behavior). Containers
    # set JOBHUNTER_DASHBOARD_HOST=0.0.0.0 so the port is reachable from the host.
    # Sticky port: never hop to :8788+ from this process — launcher must pass
    # JOBHUNTER_DASHBOARD_PORT=8787 (or explicit override).
    _bind_host = (os.environ.get("JOBHUNTER_DASHBOARD_HOST") or "127.0.0.1").strip()
    _assert_bind_allowed(_bind_host)
    try:
        _bind_port = int((os.environ.get("JOBHUNTER_DASHBOARD_PORT") or "8787").strip())
    except ValueError:
        _bind_port = 8787
    server = DashboardHTTPServer((_bind_host, _bind_port), Handler)
    _http_server = server
    _remember_bound_port(_bind_port)
    print(
        f"job-hunter dashboard: http://{_bind_host}:{_bind_port} "
        f"(build={DASHBOARD_BUILD_ID})"
    )
    if ui_lifecycle_enabled():
        print(
            "UI lifecycle on: heartbeats track connected tabs; quit only via "
            "explicit POST /api/shutdown (header × / last window close / "
            "Cmd+Q) or POST /api/restart (Refresh). Idle heartbeat stall "
            "does not shut down the stack."
        )
    threading.Thread(
        target=_prewarm_jobs_list_cache,
        daemon=True,
        name="jobs-list-prewarm",
    ).start()
    try:
        server.serve_forever()
    finally:
        # Belt-and-suspenders: never leave Discover forever-running on disk.
        try:
            _persist_discovery_interrupted_on_exit(
                _shutdown_reason or "serve_forever returned"
            )
        except Exception as e:
            print(f"warn: discovery exit flush: {e}")
        # Belt-and-suspenders: kill any children still registered if shutdown
        # raced or HTTP stopped without going through shutdown_dashboard_stack.
        # CHR3-001/002: Refresh + hold must keep fill procs and fill CfT.
        preserve_fill = bool(_preserve_fill_cft_on_exit)
        if _restart_requested and not preserve_fill:
            try:
                preserve_fill = _fill_hold_browser_active()
            except Exception:
                preserve_fill = True
        try:
            _kill_all_tracked_child_procs(preserve_fill_procs=preserve_fill)
        except Exception as e:
            print(f"warn: final child cleanup: {e}")
        try:
            # Final quit path: always stop PartyRock CDP too (restart already
            # ran shutdown_dashboard_stack with stop_openclaw_browser=False).
            if not _restart_requested:
                _kill_jh_associated_browsers(
                    stop_openclaw_browser=True, preserve_fill_cft=False
                )
            else:
                _kill_jh_associated_browsers(
                    stop_openclaw_browser=False, preserve_fill_cft=preserve_fill
                )
        except Exception as e:
            print(f"warn: final JH browser cleanup: {e}")
        try:
            server.server_close()
        except Exception:
            pass
        try:
            (ROOT / "logs" / "dashboard_server.pid").unlink(missing_ok=True)
        except TypeError:
            # py<3.8 compat — not expected here, but keep cleanup best-effort
            p = ROOT / "logs" / "dashboard_server.pid"
            if p.exists():
                p.unlink()
        except OSError:
            pass
        print(f"dashboard stopped ({_shutdown_reason or 'serve_forever returned'})")


if __name__ == "__main__":
    main()
