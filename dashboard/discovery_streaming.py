"""Streaming discovery: per-source flush + per-job completion routing.

Tracks honest ``pipeline_counts`` / ``recent_routes`` for the dashboard
architecture diagram (discovery-pipeline.js Live mode).

Default per-job path: optional ``backfill_jd`` → tag → prune →
optional ``linkedin_enrich`` / ``adzuna_enrich`` → open. Apply-URL resolve
is skipped unless ``resolve_enabled`` / ``JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1``.
New LinkedIn / Adzuna rows stamped ``*_auto_enrich_pending`` run Resolve &
Fetch once after prune (not earlier).

Opt out of streaming flush/workers with ``JOBHUNTER_DISCOVERY_STREAMING=0``.
Worker count: ``JOBHUNTER_DISCOVERY_COMPLETION_WORKERS`` (default 4).
"""
from __future__ import annotations

import os
import queue
import re
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]


def _now_iso() -> str:
    import datetime as _dt
    return _dt.datetime.now(_dt.timezone.utc).isoformat()

# Architecture node ids (match discovery-pipeline.js NODES).
PIPELINE_MODULES: tuple[str, ...] = (
    "scout",
    "feeds",
    "ats",
    "pre_ats",
    "ats_pool",
    "merge",
    "dedup_jobs",
    "backfill_jd",
    "resolve",
    "tag",
    "prune",
    "linkedin_enrich",
    "adzuna_enrich",
    "open",
    "dropped",
)

_LANE_FOR_SOURCE: dict[str, str] = {
    "indeed": "scout",
    "linkedin": "scout",
    "builtin": "feeds",
    "expresskaam": "feeds",
    "remoteok": "feeds",
    "remotive": "feeds",
    "himalayas": "feeds",
    "jobicy": "feeds",
    "rss_feeds": "feeds",
    "adzuna_us": "feeds",
    "adzuna": "feeds",
}
_ATS_IDS = frozenset({
    "greenhouse", "lever", "ashby", "workday", "smartrecruiters",
    "icims", "jobvite", "bamboohr", "rippling", "workable",
    "recruitee", "personio", "breezy", "teamtailor", "jazzhr", "pinpoint",
})

_ADDED_ID_RE = re.compile(r"\badded_id:\s*(\S+)")
_MIN_JD_CHARS = 420


def streaming_enabled() -> bool:
    v = (os.environ.get("JOBHUNTER_DISCOVERY_STREAMING") or "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def completion_workers_from_env() -> int:
    raw = (os.environ.get("JOBHUNTER_DISCOVERY_COMPLETION_WORKERS") or "4").strip()
    try:
        n = int(raw)
    except ValueError:
        n = 4
    return max(1, min(16, n))


def lane_for_source(source_id: str) -> str:
    if source_id in _LANE_FOR_SOURCE:
        return _LANE_FOR_SOURCE[source_id]
    if source_id in _ATS_IDS:
        return "ats"
    return "feeds"


def default_module_row() -> dict[str, int]:
    return {"in": 0, "fwd": 0, "drop": 0, "waiting": 0, "completed": 0}


def default_pipeline_counts() -> dict[str, dict]:
    return {m: default_module_row() for m in PIPELINE_MODULES}


def _job_desc_text(job: dict) -> str:
    job_id = str(job.get("id") or "")
    for name in ("jd_full.txt", "jd_full.md"):
        path = ROOT / "resumes" / job_id / name
        if path.is_file():
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
                if text.strip():
                    return text
            except OSError:
                pass
    return job.get("job_description") or ""


def parse_added_job_ids_from_log(text: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for m in _ADDED_ID_RE.finditer(text or ""):
        jid = m.group(1).strip()
        if jid and jid not in seen:
            seen.add(jid)
            out.append(jid)
    return out


def _job_needs_resolve(job: dict, source_id: str) -> bool:
    status = str(job.get("apply_resolve_status") or "").lower()
    if status in ("ok", "no_external", "skipped", "easy_apply"):
        return False
    try:
        from apply_urls import is_aggregator_url, is_known_ats_url
    except ImportError:
        return True
    apply = str(job.get("apply_url") or job.get("job_url") or "")
    if apply and is_known_ats_url(apply) and not is_aggregator_url(apply):
        return False
    if source_id in _ATS_IDS and apply and not is_aggregator_url(apply):
        return False
    return bool(apply)


def _job_needs_backfill(job: dict, source_id: str, *, backfill_enabled: bool) -> bool:
    if not backfill_enabled:
        return False
    job_id = str(job.get("id") or "")
    if not job_id:
        return False
    resumes = ROOT / "resumes" / job_id
    if any((resumes / name).is_file() for name in ("jd_full.txt", "jd_full.md")):
        return False
    desc = job.get("job_description") or ""
    if len(desc.strip()) >= _MIN_JD_CHARS and not job.get("jd_incomplete"):
        return False
    if source_id in _ATS_IDS:
        return False
    return True


def job_completion_steps(
    job: dict,
    source_id: str,
    *,
    backfill_enabled: bool,
    resolve_enabled: bool = False,
) -> list[str]:
    """Ordered completion modules this job will visit (skips omitted).

    LinkedIn / Adzuna auto-enrich (Resolve & Fetch) is last before ``open``,
    after prune, and only when ``*_auto_enrich_pending`` is set at write.
    Early backfill/resolve are skipped for those pending rows so we do not
    hammer jobs that prune would drop anyway.
    """
    steps: list[str] = []
    li_pending = False
    az_pending = False
    try:
        from linkedin_auto_enrich import should_auto_enrich_linkedin_job

        li_pending = should_auto_enrich_linkedin_job(job)
    except ImportError:
        li_pending = False
    try:
        from adzuna_auto_enrich import should_auto_enrich_adzuna_job

        az_pending = should_auto_enrich_adzuna_job(job)
    except ImportError:
        az_pending = False
    defer_early = li_pending or az_pending
    if (
        not defer_early
        and _job_needs_backfill(job, source_id, backfill_enabled=backfill_enabled)
    ):
        steps.append("backfill_jd")
    if (
        not defer_early
        and resolve_enabled
        and _job_needs_resolve(job, source_id)
    ):
        steps.append("resolve")
    steps.extend(["tag", "prune"])
    if li_pending:
        steps.append("linkedin_enrich")
    if az_pending:
        steps.append("adzuna_enrich")
    steps.append("open")
    return steps


@dataclass
class DiscoveryCompletionPool:
    """Per-job completion queue with honest pipeline counters."""

    workers: int = 4
    abort_check: Callable[[], bool] = field(default=lambda: False)
    backfill_enabled: bool = True
    resolve_enabled: bool = False
    serial_completion: bool = False
    on_counts_changed: Callable[[], None] | None = None

    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)
    _q: queue.Queue[tuple[str, str] | None] = field(
        default_factory=queue.Queue, init=False,
    )
    _counts: dict[str, dict] = field(default_factory=default_pipeline_counts, init=False)
    _by_source: dict[str, dict[str, dict]] = field(default_factory=dict, init=False)
    _recent_routes: deque = field(default_factory=lambda: deque(maxlen=80), init=False)
    _executor: ThreadPoolExecutor | None = field(default=None, init=False)
    _started: bool = field(default=False, init=False)
    _pending: int = field(default=0, init=False)
    _inflight: int = field(default=0, init=False)
    _workers_alive: int = field(default=0, init=False)

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._counts = default_pipeline_counts()
            self._by_source = {}
            self._recent_routes.clear()
            self._pending = 0
            self._inflight = 0
            self._started = True
            self._executor = ThreadPoolExecutor(
                max_workers=self.workers,
                thread_name_prefix="disc-complete",
            )
            for _ in range(self.workers):
                self._executor.submit(self._worker_loop)

    def stop_and_drain(self, *, timeout_s: float = 600.0) -> None:
        deadline = time.monotonic() + timeout_s
        with self._lock:
            if not self._started:
                return
        while time.monotonic() < deadline:
            with self._lock:
                if self._pending <= 0 and self._inflight <= 0 and self._q.empty():
                    break
            time.sleep(0.05)
        for _ in range(self.workers):
            self._q.put(None)
        if self._executor is not None:
            try:
                self._executor.shutdown(wait=True, cancel_futures=True)
            except TypeError:
                self._executor.shutdown(wait=True)
            self._executor = None
        with self._lock:
            self._started = False
            self._executor = None

    def record_listings(
        self, source_id: str, count: int, *, merged: bool = False,
    ) -> None:
        if count <= 0:
            return
        lane = lane_for_source(source_id)
        entry = "scout" if lane == "scout" else "feeds" if lane == "feeds" else "ats"
        pool = "pre_ats" if lane != "ats" else "ats_pool"
        self._bump(entry, "in", source_id, count)
        self._bump(entry, "fwd", source_id, count)
        self._bump(pool, "in", source_id, count)
        self._bump(pool, "fwd", source_id, count)
        if merged:
            self._bump("merge", "in", source_id, count)
            self._bump("merge", "fwd", source_id, count)
            self._bump("dedup_jobs", "in", source_id, count)

    def enqueue(self, job_id: str, source_id: str) -> None:
        with self._lock:
            if not self._started:
                return
            self._pending += 1
        # _bump acquires self._lock — never call it while holding the lock.
        self._bump("dedup_jobs", "fwd", source_id, 1)
        self._q.put((job_id, source_id))
        self._notify()

    def snapshot(self) -> dict:
        with self._lock:
            counts = {
                mod: dict(row) for mod, row in self._counts.items()
            }
            for mod, rows in self._by_source.items():
                if mod not in counts:
                    counts[mod] = default_module_row()
                counts[mod]["by_source"] = {
                    sid: dict(r) for sid, r in rows.items()
                }
            routes = list(self._recent_routes)
            pending = self._pending
            inflight = self._inflight
        return {
            "pipeline_counts": counts,
            "recent_routes": routes,
            "completion_pending": pending,
            "completion_inflight": inflight,
        }

    def _notify(self) -> None:
        cb = self.on_counts_changed
        if cb:
            try:
                cb()
            except Exception:
                pass

    def _bump(
        self,
        module: str,
        field: str,
        source_id: str | None,
        delta: int,
    ) -> None:
        if delta == 0:
            return
        with self._lock:
            row = self._counts.setdefault(module, default_module_row())
            row[field] = max(0, int(row.get(field) or 0) + delta)
            if source_id:
                mod_src = self._by_source.setdefault(module, {})
                srow = mod_src.setdefault(source_id, default_module_row())
                srow[field] = max(0, int(srow.get(field) or 0) + delta)
        self._notify()

    def _route(
        self,
        job_id: str,
        source_id: str,
        module: str,
        *,
        action: str = "enter",
    ) -> None:
        with self._lock:
            self._recent_routes.append({
                "job_id": job_id,
                "source_id": source_id,
                "module": module,
                "action": action,
                "ts": time.time(),
            })

    def _worker_loop(self) -> None:
        while True:
            item = self._q.get()
            try:
                if item is None:
                    return
                job_id, source_id = item
                with self._lock:
                    self._pending = max(0, self._pending - 1)
                    self._inflight += 1
                try:
                    self._complete_one(job_id, source_id)
                finally:
                    with self._lock:
                        self._inflight = max(0, self._inflight - 1)
            finally:
                self._q.task_done()

    def _complete_one(self, job_id: str, source_id: str) -> None:
        if self.abort_check():
            return
        job = self._load_job(job_id)
        if not job or job.get("status") != "discovered":
            return
        steps = job_completion_steps(
            job,
            source_id,
            backfill_enabled=self.backfill_enabled,
            resolve_enabled=self.resolve_enabled,
        )
        prev = "dedup_jobs"
        for step in steps:
            if self.abort_check():
                return
            self._route(job_id, source_id, step, action="enter")
            self._bump(step, "waiting", source_id, 1)
            self._bump(step, "in", source_id, 1)
            ok, dropped = self._run_step(job_id, job, step, source_id)
            self._bump(step, "waiting", source_id, -1)
            if dropped:
                self._bump(step, "drop", source_id, 1)
                self._bump("dropped", "in", source_id, 1)
                self._bump(prev, "drop", source_id, 1)
                self._route(job_id, source_id, "dropped", action="exit")
                return
            self._bump(step, "completed", source_id, 1)
            self._bump(step, "fwd", source_id, 1)
            if prev != step:
                self._bump(prev, "fwd", source_id, 1)
            prev = step
            job = self._load_job(job_id) or job
        self._route(job_id, source_id, "open", action="exit")

    def _load_job(self, job_id: str) -> dict | None:
        try:
            from jobs_lock import locked_jobs_for_read
        except ImportError:
            return None
        with locked_jobs_for_read() as data:
            for j in data.get("jobs") or []:
                if j.get("id") == job_id:
                    return dict(j)
        return None

    def _run_step(
        self,
        job_id: str,
        job: dict,
        step: str,
        source_id: str,
    ) -> tuple[bool, bool]:
        """Return (ok, dropped)."""
        if step == "backfill_jd":
            return self._step_backfill(job_id, job), False
        if step == "resolve":
            return self._step_resolve(job_id), False
        if step == "tag":
            return self._step_tag(job_id), False
        if step == "prune":
            return True, self._step_prune(job_id)
        if step == "linkedin_enrich":
            ok, dropped = self._step_linkedin_enrich(job_id)
            return ok, dropped
        if step == "adzuna_enrich":
            ok, dropped = self._step_adzuna_enrich(job_id)
            return ok, dropped
        if step == "open":
            self._bump("open", "in", source_id, 1)
            self._bump("open", "completed", source_id, 1)
            return True, False
        return True, False

    def _step_linkedin_enrich(self, job_id: str) -> tuple[bool, bool]:
        """Last-stage Resolve & Fetch. Returns (ok, dropped)."""
        try:
            from linkedin_auto_enrich import (
                enrich_linkedin_job_once,
                should_auto_enrich_linkedin_job,
            )
        except ImportError as exc:
            print(f"warn: streaming linkedin_enrich import: {exc}")
            return True, False
        job = self._load_job(job_id)
        if not job or not should_auto_enrich_linkedin_job(job):
            return True, False
        try:
            out = enrich_linkedin_job_once(job_id)
        except Exception as exc:
            print(f"warn: streaming linkedin_enrich {job_id}: {exc}")
            return False, False
        if out.get("pruned") or out.get("deleted_reason") == "easy_apply":
            cb = getattr(self, "_prune_reason_cb", None)
            if cb:
                try:
                    cb("easy_apply")
                except Exception:
                    pass
            return True, True
        if out.get("captcha") or out.get("reason") == "blocked_captcha":
            print(f"warn: streaming linkedin_enrich CAPTCHA for {job_id} — stopped")
            return True, False
        return (not out.get("error")), False

    def _step_adzuna_enrich(self, job_id: str) -> tuple[bool, bool]:
        """Last-stage Adzuna Resolve & Fetch. Returns (ok, dropped)."""
        try:
            from adzuna_auto_enrich import (
                enrich_adzuna_job_once,
                should_auto_enrich_adzuna_job,
            )
        except ImportError as exc:
            print(f"warn: streaming adzuna_enrich import: {exc}")
            return True, False
        job = self._load_job(job_id)
        if not job or not should_auto_enrich_adzuna_job(job):
            return True, False
        try:
            out = enrich_adzuna_job_once(job_id)
        except Exception as exc:
            print(f"warn: streaming adzuna_enrich {job_id}: {exc}")
            return False, False
        if out.get("pruned") or out.get("deleted_reason") == "easy_apply":
            cb = getattr(self, "_prune_reason_cb", None)
            if cb:
                try:
                    cb("easy_apply")
                except Exception:
                    pass
            return True, True
        if out.get("captcha") or out.get("reason") == "blocked_captcha":
            print(f"warn: streaming adzuna_enrich CAPTCHA for {job_id} — stopped")
            return True, False
        return (not out.get("error")), False

    def _step_backfill(self, job_id: str, job: dict) -> bool:
        try:
            import backfill_missing_jds as bmj
            from jobs_lock import locked_job_for_write
        except ImportError:
            return True
        result = bmj.fetch_jd_for_job_record(job)
        if not result.get("ok") or result.get("skipped"):
            return True
        text = result.get("text")
        if not text:
            return True
        try:
            bmj.write_full_description(job_id, text)
            # Single-row RMW — do not hydrate the full 5.7k-job store per job.
            with locked_job_for_write(job_id) as row:
                if row is None:
                    return True
                bmj.apply_jd_fields(row, text)
        except Exception as exc:
            print(f"warn: streaming backfill {job_id}: {exc}")
            return False
        return True

    def _step_resolve(self, job_id: str) -> bool:
        if not self.resolve_enabled:
            return True
        try:
            import resolve_apply_urls as rau
        except ImportError:
            return True
        if self.serial_completion and self.backfill_enabled:
            pass
        try:
            out = rau.resolve_job_id(job_id, write=True, linkedin_session=False)
            if out.get("captcha"):
                print(f"warn: streaming resolve CAPTCHA for {job_id} — skipped")
            return not out.get("error")
        except Exception as exc:
            print(f"warn: streaming resolve {job_id}: {exc}")
            return False

    def _step_tag(self, job_id: str) -> bool:
        try:
            from jobs_lock import locked_job_for_write
            from discovery_filters import (
                detect_work_mode,
                detect_work_mode_fallback,
                extract_min_required_yoe,
                extract_min_required_yoe_fallback,
                extract_salary,
                extract_salary_fallback,
                stamp_clearance_us_person_tags,
            )
        except ImportError as exc:
            print(f"warn: streaming tag imports: {exc}")
            return True
        try:
            with locked_job_for_write(job_id) as job:
                if not job or job.get("status") != "discovered":
                    return True
                desc = _job_desc_text(job)
                title = job.get("title") or ""
                location = job.get("location") or ""
                changed = False
                if desc:
                    if "work_mode" not in job or job.get("work_mode") == "unknown":
                        mode = detect_work_mode(
                            title=title, location=location, description=desc,
                        )
                        if mode != job.get("work_mode"):
                            job["work_mode"] = mode
                            changed = True
                    if "min_yoe" not in job or job.get("min_yoe") is None:
                        yoe = extract_min_required_yoe(title=title, description=desc)
                        if yoe != job.get("min_yoe"):
                            job["min_yoe"] = yoe
                            changed = True
                    if job.get("min_yoe") is None and "min_yoe_fallback" not in job:
                        yoe_fb = extract_min_required_yoe_fallback(
                            title=title, description=desc,
                        )
                        if yoe_fb != job.get("min_yoe_fallback"):
                            job["min_yoe_fallback"] = yoe_fb
                            changed = True
                    if job.get("work_mode") == "unknown" and "work_mode_fallback" not in job:
                        wm_fb = detect_work_mode_fallback(
                            title=title, location=location, description=desc,
                        )
                        if wm_fb != job.get("work_mode_fallback"):
                            job["work_mode_fallback"] = wm_fb
                            changed = True
                    tags = stamp_clearance_us_person_tags(
                        title=title,
                        company=job.get("company"),
                        location=location,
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
                        changed = True
                    if "salary" not in job:
                        sal = extract_salary(description=desc)
                        if sal:
                            job["salary"] = sal
                            changed = True
                    if "salary_fallback" not in job and not job.get("salary"):
                        sal_fb = extract_salary_fallback(description=desc)
                        if sal_fb:
                            job["salary_fallback"] = sal_fb
                            changed = True
                if changed:
                    job["updated_at"] = _now_iso()
            return True
        except Exception as exc:
            print(f"warn: streaming tag {job_id}: {exc}")
            return False
        return True

    def _step_prune(self, job_id: str) -> bool:
        """Return True when job was pruned (dropped)."""
        import datetime as _dt
        try:
            from jobs_lock import locked_job_for_write
            from discovery_filters import (
                auto_delete_reason,
                stamp_clearance_us_person_tags,
            )
            from discovery_complete import POST_INGEST_EVENT_PRUNE_REASONS
        except ImportError as exc:
            print(f"warn: streaming prune imports: {exc}")
            return False
        try:
            from blocked_urls import block_deleted_job  # noqa: WPS433
        except ImportError:
            block_deleted_job = None
        enabled = set(POST_INGEST_EVENT_PRUNE_REASONS)
        now = _dt.datetime.now(_dt.timezone.utc).isoformat()
        regions = ["us"]
        try:
            from dashboard.server import enabled_discovery_regions  # noqa: WPS433
            regions = enabled_discovery_regions()
        except ImportError:
            pass
        to_block: dict | None = None
        reason_out: str | None = None
        with locked_job_for_write(job_id) as job:
            if not job or job.get("status") != "discovered":
                return False
            desc = _job_desc_text(job)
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
                date_posted=job.get("date_posted"),
                date_posted_fallback=job.get("date_posted_fallback"),
                job_url=job.get("job_url"),
                site=job.get("site") or job.get("source"),
                source=job.get("source"),
                source_names=job.get("source_names"),
            )
            if reason == "contract":
                pass
            elif reason not in enabled:
                reason = None
            if not reason:
                return False
            # stale_listing is daily midnight ET — not per-job streaming.
            if reason != "unresolved_apply_url":
                job["status"] = "deleted"
                job["deleted_at"] = now
                job["deleted_reason"] = reason
                job["updated_at"] = now
            reason_out = reason
            to_block = {
                "id": job.get("id"),
                "apply_url": job.get("apply_url"),
                "job_url": job.get("job_url"),
                "alternate_urls": list(job.get("alternate_urls") or []),
            }
        if to_block and block_deleted_job is not None:
            try:
                block_deleted_job(to_block, keep_tombstone=True)
            except TypeError:
                try:
                    block_deleted_job(to_block)
                except Exception:
                    pass
            except Exception:
                pass
        if reason_out:
            self._record_prune_reason(reason_out)
        return bool(reason_out)

    def _record_prune_reason(self, reason: str) -> None:
        cb = getattr(self, "_prune_reason_cb", None)
        if cb:
            try:
                cb(reason)
            except Exception:
                pass


# Module-level pool for the active Discover run (server owns lifecycle).
_active_pool: DiscoveryCompletionPool | None = None
_pool_lock = threading.Lock()


def get_active_pool() -> DiscoveryCompletionPool | None:
    with _pool_lock:
        return _active_pool


def start_completion_pool(**kwargs) -> DiscoveryCompletionPool:
    global _active_pool
    with _pool_lock:
        old_pool = _active_pool
        _active_pool = None
    # Do not hold _pool_lock while stopping workers. A worker callback may
    # inspect the active pool, and waiting here would deadlock replacement.
    if old_pool is not None:
        try:
            old_pool.stop_and_drain(timeout_s=2.0)
        except Exception:
            pass
    pool = DiscoveryCompletionPool(**kwargs)
    pool.start()
    with _pool_lock:
        _active_pool = pool
    return pool


def stop_completion_pool(*, timeout_s: float = 600.0) -> None:
    global _active_pool
    with _pool_lock:
        pool = _active_pool
        _active_pool = None
    if pool is not None:
        pool.stop_and_drain(timeout_s=timeout_s)
