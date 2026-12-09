"""Discovery pipeline (non-HTTP). Adopted into server.py at import.

Owns scrape/checkpoint/completion/heal. HTTP stays in http_discovery.py.
No fcntl. No real applicant PII.
"""
from __future__ import annotations

# Evaluated at def-time for _run_subprocess_step default; same value as server.
DISCOVERY_SESSION_KEY = "agent:job-hunter:discovery"


def _maintenance_priority_helpers():
    try:
        from maintenance_priority import maintenance_slot, nice_prefix
        return maintenance_slot, nice_prefix
    except ImportError:
        from contextlib import contextmanager

        @contextmanager
        def maintenance_slot(_name: str = ""):
            yield

        def nice_prefix(argv: list[str]) -> list[str]:
            return list(argv)

        return maintenance_slot, nice_prefix

def _discovery_backfill_jd_enabled() -> bool:
    """Server wrapper — default on; opt out via JOBHUNTER_DISCOVERY_BACKFILL_JD=0."""
    return discovery_backfill_jd_enabled()


def _discovery_auto_resolve_enabled() -> bool:
    """Server wrapper — default off; opt in via JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1."""
    return discovery_auto_resolve_enabled()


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
        interval = max(0, int(raw))
    except ValueError:
        interval = 1800
    if interval <= 0:
        return 0
    # Single completion owner: when continuous poll is actually running,
    # stretch overlapping Discover auto-maintenance to 2–4h (default 3h).
    poll_alive = False
    try:
        from jobhunter import roles as _jh_roles

        poll_alive = bool((_jh_roles.snapshot().get("poll") or {}).get("alive"))
    except Exception:
        poll_alive = False
    if not poll_alive:
        env_poll = (os.environ.get("JOBHUNTER_CONTINUOUS_POLL") or "").strip().lower()
        poll_alive = env_poll in ("1", "true", "yes", "on")
    if poll_alive:
        return max(interval, 3 * 3600)
    return interval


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
        # Unpinned Built In stays on Past month, including catch-up (the
        # catch-up blanket is the 1–10 adaptive cap and would drop a 21-day
        # repost). A user pin or a user blanket is kept. The hourly poll
        # always searches 30 days.
        user_blanket = blanket is not None and _catchup_lookback_override_days is None
        if sid == "builtin" and sid not in pinned and not user_blanket:
            chosen = max(int(chosen), 30)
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
        sources = [dict(s) for s in (_discovery_state.get("sources") or [])]
        if not sources:
            enabled_now = _discovery_state.get("enabled_sources")
            enabled_set = (
                set(enabled_now)
                if isinstance(enabled_now, (list, set, tuple))
                else set(DISCOVERY_SOURCE_IDS)
            )
            sources = _empty_discovery_sources(enabled_set)
        state["sources"] = sources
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


def _kill_all_discovery_procs() -> None:
    """Kill every registered discovery subprocess process group."""
    with _discovery_lock:
        procs = list(_discovery_procs_by_key.values())
    for proc in procs:
        _kill_process_tree(proc)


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


def _run_subprocess_step(cmd: list[str], log_name: str, timeout_s: int,
                          track_key: str = DISCOVERY_SESSION_KEY,
                          *, allow_abort: bool = False,
                          protect_from_abort: bool = False,
                          log_parse_mode: str | None = None,
                          activity_job_id: str | None = None,
                          cwd: str | Path | None = None) -> tuple[int, Path]:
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
    buffer (same feed Fast fill uses).
    cwd: working directory (default ROOT). Tectonic writes the PDF to cwd,
    so resume compiles must pass the job folder, not the repo root."""
    global _discovery_protect_proc
    ROOT.joinpath("logs").mkdir(exist_ok=True)
    log_path = ROOT / "logs" / log_name
    log_file = open(log_path, "w", encoding="utf-8", errors="replace")
    step_start = time.monotonic()
    workdir = str(cwd) if cwd is not None else str(ROOT)
    # New session = own process group so abort can kill children (JobSpy, etc.).
    # Windows: CREATE_NO_WINDOW so scout/scrape/write children do not flash consoles.
    try:
        extra = {"start_new_session": True}
        try:
            from jobhunter.platform.spawn import hidden_child_kwargs

            extra = hidden_child_kwargs()
        except Exception:
            pass
        proc = subprocess.Popen(
            cmd,
            cwd=workdir,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            **extra,
        )
    except OSError as e:
        try:
            exe = cmd[0] if cmd else "command"
            log_file.write(f"error: could not start {exe}: {e}\n")
        except OSError:
            pass
        log_file.close()
        _log_timing(log_name.removesuffix(".log"), time.monotonic() - step_start, "exit=127")
        return 127, log_path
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
    if source_id in US_FEED_SOURCE_IDS:
        return LISTINGS_DIR / f"{today}-{source_id}.json"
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
    country: str = "United States",
) -> list[str]:
    days = normalize_source_days(days)
    cmd = [
        PYTHON_BIN,
        "-u",
        str(EXPRESSKAAM_SCRIPT),
        "--out",
        str(listing),
        "--country",
        country,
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
    maintenance_slot, nice_prefix = _maintenance_priority_helpers()
    dedup_cmd = nice_prefix(
        [PYTHON_BIN, "-u", str(ROOT / "scripts" / "dedup_listings.py"),
         str(listing_path), "--out", str(qualified_file)],
    )
    with maintenance_slot("discover-dedup"):
        dedup_exit, dedup_log = _run_subprocess_step(
            dedup_cmd,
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
    maintenance_slot, nice_prefix = _maintenance_priority_helpers()
    cmd = nice_prefix([
        PYTHON_BIN, "-u", str(ROOT / "scripts" / "write_discovered_jobs.py"),
        *[str(p) for p in nonempty],
        "--skip-companies", str(skip_file),
    ])
    with maintenance_slot("discover-write"):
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
        maintenance_slot, nice_prefix = _maintenance_priority_helpers()
        backfill_cmd = nice_prefix(
            [
                PYTHON_BIN, "-u", str(script),
                "--force", "--limit", str(batch_limit),
            ],
        )
        with maintenance_slot("discover-backfill"):
            exit_code, _log = _run_subprocess_step(
                backfill_cmd,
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
                    job.get("visa_sponsorship"),
                )
                new = (
                    tags["clearance"],
                    tags["us_person"],
                    tags["staffing_agency"],
                    tags["c2c"],
                    tags.get("visa_sponsorship"),
                )
                if prev != new:
                    job["clearance"] = tags["clearance"]
                    job["us_person"] = tags["us_person"]
                    job["staffing_agency"] = tags["staffing_agency"]
                    job["c2c"] = tags["c2c"]
                    job["visa_sponsorship"] = tags.get("visa_sponsorship")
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


def _run_completion_linkedin_enrich() -> bool:
    """Last-stage Resolve & Fetch for pending new LinkedIn jobs only.

    Selects rows with ``linkedin_auto_enrich_pending`` — never bulk-backfills
    existing Open LinkedIn. Easy Apply → soft-delete via run_enrich.
    """
    if _discovery_abort_requested():
        return False
    _set_discovery_phase("linkedin_enrich")
    try:
        from linkedin_auto_enrich import (
            enrich_linkedin_job_once,
            linkedin_auto_enrich_enabled,
            should_auto_enrich_linkedin_job,
        )
        from jobs_lock import locked_jobs_for_read
    except Exception as e:
        print(f"warn: completion linkedin_enrich import failed: {e}")
        return not _discovery_abort_requested()
    if not linkedin_auto_enrich_enabled():
        print("completion: skip linkedin_enrich (JOBHUNTER_LINKEDIN_AUTO_ENRICH=0)")
        return not _discovery_abort_requested()
    candidates: list[str] = []
    with locked_jobs_for_read() as data:
        for job in data.get("jobs") or []:
            if should_auto_enrich_linkedin_job(job):
                jid = str(job.get("id") or "")
                if jid:
                    candidates.append(jid)
    attempted = pruned = ok_n = 0
    for jid in candidates:
        if _discovery_abort_requested():
            return False
        attempted += 1
        try:
            out = enrich_linkedin_job_once(jid)
        except Exception as e:
            print(f"warn: completion linkedin_enrich {jid}: {e}")
            continue
        if out.get("pruned") or out.get("deleted_reason") == "easy_apply":
            pruned += 1
        elif out.get("ok") and not out.get("skipped"):
            ok_n += 1
    if attempted:
        print(
            f"completion linkedin_enrich: attempted={attempted} "
            f"enriched={ok_n} pruned_easy_apply={pruned}"
        )
    return not _discovery_abort_requested()


def _run_completion_adzuna_enrich() -> bool:
    """Last-stage Resolve & Fetch for pending new Adzuna jobs only.

    Selects rows with ``adzuna_auto_enrich_pending`` — never bulk-backfills
    existing Open Adzuna. Easy Apply badge → soft-delete via run_enrich.
    """
    if _discovery_abort_requested():
        return False
    _set_discovery_phase("adzuna_enrich")
    try:
        from adzuna_auto_enrich import (
            enrich_adzuna_job_once,
            adzuna_auto_enrich_enabled,
            should_auto_enrich_adzuna_job,
        )
        from jobs_lock import locked_jobs_for_read
    except Exception as e:
        print(f"warn: completion adzuna_enrich import failed: {e}")
        return not _discovery_abort_requested()
    if not adzuna_auto_enrich_enabled():
        print("completion: skip adzuna_enrich (JOBHUNTER_ADZUNA_AUTO_ENRICH=0)")
        return not _discovery_abort_requested()
    candidates: list[str] = []
    with locked_jobs_for_read() as data:
        for job in data.get("jobs") or []:
            if should_auto_enrich_adzuna_job(job):
                jid = str(job.get("id") or "")
                if jid:
                    candidates.append(jid)
    attempted = pruned = ok_n = 0
    for jid in candidates:
        if _discovery_abort_requested():
            return False
        attempted += 1
        try:
            out = enrich_adzuna_job_once(jid)
        except Exception as e:
            print(f"warn: completion adzuna_enrich {jid}: {e}")
            continue
        if out.get("pruned") or out.get("deleted_reason") == "easy_apply":
            pruned += 1
        elif out.get("ok") and not out.get("skipped"):
            ok_n += 1
    if attempted:
        print(
            f"completion adzuna_enrich: attempted={attempted} "
            f"enriched={ok_n} pruned_easy_apply={pruned}"
        )
    return not _discovery_abort_requested()


def _run_completion_prune() -> bool:
    """Post-ingest event prune after JD/tag — no title/location/stale rescan.

    Title/location always-on already applied at write; stale is the daily ET
    sweep. Returns False when abort was requested so the completion pipeline
    does not mark prune done.
    """
    if _discovery_abort_requested():
        return False
    _set_discovery_phase("prune")
    moved, by_reason = _auto_delete_sweep_once(
        set(POST_ENRICH_PRUNE_REASONS),
        force_always_on=False,
    )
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
    """Idempotent post-scrape pipeline: merge → dedup → backfill → [resolve?] → tag → prune → linkedin_enrich → adzuna_enrich.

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
                    "(soft — continuing Discover completion; phase not marked done)"
                )
                completion = _checkpoint_completion()
                continue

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

        elif phase == "linkedin_enrich":
            if not _run_completion_linkedin_enrich():
                if _discovery_abort_requested():
                    _flush_discovery_checkpoint("incomplete")
                    return False
                print("warn: completion linkedin_enrich failed (soft — continuing)")

        elif phase == "adzuna_enrich":
            if not _run_completion_adzuna_enrich():
                if _discovery_abort_requested():
                    _flush_discovery_checkpoint("incomplete")
                    return False
                print("warn: completion adzuna_enrich failed (soft — continuing)")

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
    try:
        _drop_jobs_snapshot()
    except Exception:
        pass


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
    _wait_jobs_list_boot()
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
    try:
        _drop_jobs_snapshot()
    except Exception:
        pass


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
            # Poll (or a prior Discover) already left a clean nonempty listing
            # for today — skip the multi-minute Built In re-crawl; merge path
            # still picks it up via resume_completed.
            if _listing_file_nonempty(listing):
                skip_ids.add("builtin")
                n = _listing_total_count(listing)
                _set_source_fields(
                    "builtin",
                    status="completed",
                    count=n,
                    detail=(
                        f"{n} listings (skipped — clean listing on disk)"
                        if n
                        else "Skipped — clean listing on disk"
                    ),
                )
            else:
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
                elif sid == "expresskaam_in":
                    cmd = _expresskaam_scrape_cmd(
                        listing,
                        skip_urls_file=skip_urls_file,
                        days=recency["source_days"].get("expresskaam_in", 7),
                        country="India",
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
                        "linkedin_enrich", "adzuna_enrich",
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
                    for phase in (
                        "backfill_jd",
                        "resolve",
                        "tag",
                        "prune",
                        "linkedin_enrich",
                        "adzuna_enrich",
                    ):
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


def _discovery_running_blocks_poll() -> bool:
    """True while Discover (or any discovery session) owns the pipeline."""
    with _discovery_lock:
        return bool(_discovery_state.get("running"))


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
        reasons = soft_nest_prune_reasons(_nest_prune_reasons_from_settings())
        # Prefer Nest soft set when settings empty; still respect unresolved opt-in.
        if not reasons:
            reasons = set(POST_INGEST_EVENT_PRUNE_REASONS)
        summary = _run_prune_once(
            {"reasons": sorted(reasons)},
            manual=False,
            force_always_on=False,
            strip_ingest_static=True,
        )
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


def _release_stamp_heap() -> None:
    """Return a full-store hydrate to the OS after a stamp pass."""
    try:
        import gc

        gc.collect()
        import ctypes

        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        return


def _drop_stamp_snapshot() -> None:
    fn = globals().get("_drop_jobs_snapshot")
    if not callable(fn):
        try:
            from jobs_store import _drop_jobs_snapshot as fn
        except Exception:
            return
    try:
        fn(collect=True)
    except Exception:
        pass
    _release_stamp_heap()


def _stamp_use_jobs_db() -> bool:
    try:
        import jobs_lock

        return bool(jobs_lock.use_jobs_db())
    except Exception:
        return False


def _stamp_sql_probe_row_exists(sql: str) -> bool:
    """True when readonly SQL finds a row (work may be needed). Errors → assume work."""
    if not _stamp_use_jobs_db():
        return True
    try:
        import jobs_db

        with jobs_db.connect_readonly() as conn:
            return conn.execute(sql).fetchone() is not None
    except Exception:
        return True


def _stamp_probe_company_key_needs_work() -> bool:
    """False only when no job has a display company (stale keys need full Python pass)."""
    if not _stamp_use_jobs_db():
        return True
    try:
        import jobs_db

        with jobs_db.connect_readonly() as conn:
            row = conn.execute(
                "SELECT 1 FROM jobs WHERE "
                "length(trim(coalesce(json_extract(payload_json, '$.company'), ''))) > 0 "
                "LIMIT 1"
            ).fetchone()
            return row is not None
    except Exception:
        return True


def _stamp_probe_multi_opening_needs_work() -> bool:
    return _stamp_sql_probe_row_exists(
        "SELECT 1 FROM jobs WHERE "
        "json_type(payload_json, '$.multi_opening') IS NULL "
        "OR json_type(payload_json, '$.multi_opening') NOT IN ('true', 'false') "
        "LIMIT 1"
    )


def _stamp_probe_clearance_us_person_needs_work(*, force: bool) -> bool:
    if force:
        return True
    return _stamp_sql_probe_row_exists(
        "SELECT 1 FROM jobs WHERE "
        "json_type(payload_json, '$.clearance') IS NULL "
        "OR json_type(payload_json, '$.us_person') IS NULL "
        "LIMIT 1"
    )


def _stamp_probe_yoe_needs_work(
    *, force_undetermined: bool, force_fallback: bool
) -> bool:
    """False when every row already has YOE / work-mode stamps.

    A forced marker pass still walks the store. The steady case (markers
    present, keys populated) must not hydrate every payload.
    """
    if force_undetermined or force_fallback:
        return True
    return _stamp_sql_probe_row_exists(
        "SELECT 1 FROM jobs WHERE "
        "json_type(payload_json, '$.min_yoe') IS NULL "
        "OR json_type(payload_json, '$.work_mode') IS NULL "
        "OR json_type(payload_json, '$.min_yoe_fallback') IS NULL "
        "OR json_type(payload_json, '$.work_mode_fallback') IS NULL "
        "LIMIT 1"
    )


def _stamp_probe_salary_needs_work(*, force: bool) -> bool:
    if force:
        return True
    return _stamp_sql_probe_row_exists(
        "SELECT 1 FROM jobs WHERE "
        "json_type(payload_json, '$.salary_min') IS NULL "
        "OR json_type(payload_json, '$.salary_max') IS NULL "
        "OR json_type(payload_json, '$.salary_min_fallback') IS NULL "
        "OR json_type(payload_json, '$.salary_max_fallback') IS NULL "
        "LIMIT 1"
    )


def _backfill_company_key_sqlite() -> int:
    """Stamp company_key from the company column. Does not load payloads."""
    import jobs_db
    from text_normalize import normalize_company

    with jobs_db.connect_readonly() as conn:
        rows = conn.execute(
            "SELECT id, company, company_key FROM jobs "
            "WHERE length(trim(coalesce(company, ''))) > 0"
        ).fetchall()
    pending: list[str] = []
    desired_by_id: dict[str, str] = {}
    for row in rows:
        jid = str(row[0] or "").strip()
        desired = normalize_company(row[1])
        if not jid or not desired or row[2] == desired:
            continue
        pending.append(jid)
        desired_by_id[jid] = desired
    changed = 0
    for start in range(0, len(pending), 40):
        chunk = jobs_db.get_jobs_by_ids(
            pending[start : start + 40], readonly=False, fast=False
        )
        dirty = []
        for job in chunk:
            jid = str(job.get("id") or "")
            desired = desired_by_id.get(jid)
            if not desired or job.get("company_key") == desired:
                continue
            job["company_key"] = desired
            dirty.append(job)
            changed += 1
        if dirty:
            jobs_db.upsert_jobs_batch(dirty)
    return changed


def _backfill_company_key_loop() -> None:
    """One-shot: stamp missing/stale company_key from display company.

    Does not rewrite the raw company string. SQLite updates only rows whose
    key actually changes — no full-store hydrate.
    """
    _wait_jobs_list_boot()
    try:
        if _stamp_use_jobs_db():
            changed = _backfill_company_key_sqlite()
        else:
            if not _stamp_probe_company_key_needs_work():
                return
            changed = 0
            with _lock:
                with locked_jobs_for_write() as data:
                    changed = backfill_company_keys(data)
        if changed:
            print(f"company_key backfill: changed={changed}")
    except Exception as e:
        print(f"warn: company_key backfill failed: {e}")
    finally:
        _drop_stamp_snapshot()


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

        from jobhunter.platform.spawn import release_captured_output_heap

        proc = None
        try:
            maintenance_slot, nice_prefix = _maintenance_priority_helpers()
            with maintenance_slot("web-backfill"):
                proc = subprocess.run(
                    nice_prefix(cmd),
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
        finally:
            proc = None
            release_captured_output_heap()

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
        if not _stamp_probe_multi_opening_needs_work():
            return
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
    finally:
        _drop_stamp_snapshot()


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
        if not _stamp_probe_clearance_us_person_needs_work(force=force):
            return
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
                    prev = (
                        job.get("clearance"),
                        job.get("us_person"),
                        job.get("visa_sponsorship"),
                    )
                    job["clearance"] = tags["clearance"]
                    job["us_person"] = tags["us_person"]
                    job["visa_sponsorship"] = tags.get("visa_sponsorship")
                    if missing or prev != (
                        tags["clearance"],
                        tags["us_person"],
                        tags.get("visa_sponsorship"),
                    ):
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
    finally:
        _drop_stamp_snapshot()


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
        if not _stamp_probe_salary_needs_work(force=force):
            return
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
    finally:
        _drop_stamp_snapshot()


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
        if _stamp_use_jobs_db() and not _stamp_probe_yoe_needs_work(
            force_undetermined=force_undetermined,
            force_fallback=force_fallback,
        ):
            return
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
                    or (
                        _has_jd_full_for_backfill(j)
                        and int(j.get("tag_stamp_jd_len") or 0)
                        < max(len(str(j.get("job_description") or "")), 1)
                        and (
                            j.get("work_mode") in (None, "unknown")
                            or (
                                j.get("min_yoe") is None
                                and "min_yoe" in j
                            )
                        )
                    )
                    for j in jobs
                )
                needs_fallback = force_fallback or any(
                    "min_yoe_fallback" not in j
                    or "work_mode_fallback" not in j
                    or (
                        _has_jd_full_for_backfill(j)
                        and j.get("work_mode") in (None, "unknown")
                        and j.get("work_mode_fallback") in (None, "unknown", "")
                    )
                    for j in jobs
                )
                if not needs_strict and not force_undetermined and not needs_fallback:
                    return
                for job in jobs:
                    title = job.get("title") or ""
                    location = job.get("location") or ""
                    missing_yoe = "min_yoe" not in job
                    missing_mode = "work_mode" not in job
                    has_full = _has_jd_full_for_backfill(job)
                    # After marker: still upgrade unknown/null when jd_full is
                    # richer than the truncated jobs.json preview (e.g. #LI-Remote).
                    preview_len = len(str(job.get("job_description") or ""))
                    stamped_len = int(job.get("tag_stamp_jd_len") or 0)
                    refresh = bool(
                        has_full
                        and (
                            force_undetermined
                            or (
                                job.get("work_mode") in (None, "unknown")
                                and stamped_len < max(preview_len, 1)
                            )
                            or (
                                job.get("min_yoe") is None
                                and "min_yoe" in job
                                and stamped_len < max(preview_len, 1)
                            )
                        )
                    )
                    want_strict = missing_yoe or missing_mode or refresh
                    missing_yoe_fb = "min_yoe_fallback" not in job
                    missing_mode_fb = "work_mode_fallback" not in job
                    # Also refresh fallback when stored as the string "unknown".
                    want_fallback = (
                        force_fallback
                        or missing_yoe_fb
                        or missing_mode_fb
                        or (
                            has_full
                            and job.get("work_mode") in (None, "unknown")
                            and job.get("work_mode_fallback") in (None, "unknown", "")
                        )
                    )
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
                        if desc.strip():
                            job["tag_stamp_jd_len"] = len(desc)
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
    finally:
        _drop_stamp_snapshot()


def _backfill_auto_delete_loop() -> None:
    """Background soft Nest schedule + dedicated daily stale (midnight ET).

    Soft Nest (``interval_s`` > 0): optional checkbox reasons from
    ``prune_settings.json`` (closed_posting HTTP, not_relevant, …) without
    redundant title/location or stale Open rescans. ``interval_s`` 0 parks
    soft Nest until settings change.

    ``stale_listing`` runs once per America/New_York calendar day near
    midnight (plus a one-shot boot catchup). Title/location always-on apply
    at ingest; JD-dependent reasons run on JD/tag events. Manual Prune still
    runs the full locked always-on set + closed_posting HTTP.
    """
    _wait_jobs_list_boot()
    print(
        "nest auto-prune: loop started "
        "(soft Nest + daily stale America/New_York)"
    )
    first_pass = True
    last_stale_et_day: str | None = None
    last_soft_mono = 0.0
    while True:
        _prune_schedule_wakeup.clear()
        settings = load_prune_settings()
        interval_s = int(settings.get("interval_s") or 0)
        if first_pass:
            # Brief settle so list boot / stranded startup heal can finish.
            _prune_schedule_wakeup.wait(15)
            first_pass = False
            try:
                summary = _run_daily_stale_prune_once()
                last_stale_et_day = et_today_iso()
                print(
                    f"nest auto-prune: boot stale catchup "
                    f"moved={summary.get('moved')} "
                    f"by_reason={summary.get('by_reason') or {}}"
                )
            except Exception as e:
                print(f"warn: nest boot stale catchup failed: {e}")
                last_stale_et_day = et_today_iso()
            if interval_s > 0:
                try:
                    try:
                        _run_coverage_self_heal_once(reason="nest_interval")
                    except Exception as e:
                        print(f"warn: nest-interval coverage heal failed: {e}")
                    summary = _run_prune_once(
                        settings,
                        manual=False,
                        force_always_on=False,
                        strip_ingest_static=True,
                    )
                    last_soft_mono = time.monotonic()
                    print(
                        f"nest auto-prune: soft Nest moved={summary.get('moved')} "
                        f"by_reason={summary.get('by_reason') or {}}"
                    )
                except Exception as e:
                    print(f"warn: nest soft prune failed: {e}")
            continue

        # Sleep until the nearer of: settings wakeup, soft Nest due, next
        # midnight ET. Cap chunks so long waits re-evaluate settings.
        sleep_s = float(seconds_until_next_midnight_et())
        if interval_s > 0:
            due_in = max(0.0, float(interval_s) - (time.monotonic() - last_soft_mono))
            sleep_s = min(sleep_s, due_in)
        sleep_s = max(1.0, min(sleep_s, 3600.0))
        label = (
            f"sleeping {int(sleep_s)}s "
            f"(soft_interval={interval_s or 'off'}, next_midnight_et)"
        )
        print(f"nest auto-prune: {label}")
        changed = _prune_schedule_wakeup.wait(sleep_s)
        if changed:
            continue

        today = et_today_iso()
        if last_stale_et_day != today:
            try:
                summary = _run_daily_stale_prune_once()
                last_stale_et_day = today
                print(
                    f"nest auto-prune: daily stale ({STALE_PRUNE_TZ}) "
                    f"moved={summary.get('moved')} "
                    f"by_reason={summary.get('by_reason') or {}}"
                )
            except Exception as e:
                print(f"warn: nest daily stale failed: {e}")
                last_stale_et_day = today

        if interval_s > 0 and (time.monotonic() - last_soft_mono) >= max(
            1.0, float(interval_s) - 1.0
        ):
            try:
                try:
                    _run_coverage_self_heal_once(reason="nest_interval")
                except Exception as e:
                    print(f"warn: nest-interval coverage heal failed: {e}")
                summary = _run_prune_once(
                    settings,
                    manual=False,
                    force_always_on=False,
                    strip_ingest_static=True,
                )
                last_soft_mono = time.monotonic()
                print(
                    f"nest auto-prune: soft Nest moved={summary.get('moved')} "
                    f"by_reason={summary.get('by_reason') or {}}"
                )
            except Exception as e:
                print(f"warn: nest soft prune failed: {e}")
                last_soft_mono = time.monotonic()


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
    try:
        _drop_jobs_snapshot()
    except Exception:
        pass
    return changed

