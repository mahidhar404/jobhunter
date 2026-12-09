"""Fill / tailor / resume pipeline (non-HTTP). Adopted into server.py.

Owns dummy fill, PartyRock tailor, Chrome-for-Testing hold, remote worker.
HTTP start/cancel stay in http_jobs.py. No fcntl. Dummy PII only for fills.
"""
from __future__ import annotations

import os
import threading
import time

# Must live on this module: Windows may call fill_engine helpers before/without
# server adopt, and adopted LOAD_GLOBAL still needs the name if server omitted it.
_openclaw_browser_start_lock = threading.Lock()

# Fill-hold verdict + shared process snapshot. Stamp TTL *after* the scan so a
# 4–30s Windows CIM cannot expire the memo before waiters read it.
# PartyRock / ChromePartyRock / dashboard UI are never a fill hold.
_FILL_HOLD_MEMO_S = 15.0
_FILL_SCRIPT_PATTERNS = (
    "fast_fill.py",
    "run_fill_visible.sh",
    "hybrid_fill.py",
    "real_job_test.py",
)
_fill_hold_state: dict = {"verdict": False, "at": None}
_fill_hold_cache_lock = threading.RLock()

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


def _refresh_tectonic_job_log(
    job_id: str,
    resume_tex: Path,
    *,
    ok: bool,
    compile_exit: int = 0,
    note: str = "",
    captured_output: str = "",
) -> Path:
    """Overwrite ``logs/tectonic_{job_id}.log`` after a successful PDF handoff.

    First-pass failures (e.g. Missing $ inserted) stay in the log when a later
    sanitize/recompile fixes ``resume.tex`` without re-running ``_run_subprocess_step``,
    which makes log-vs-PDF checks false-alarm. On OK we stamp a machine-readable
    status line and optionally refresh output from a quick tectonic run.
    """
    log_path = ROOT / "logs" / f"tectonic_{job_id}.log"  # noqa: F821
    log_path.parent.mkdir(parents=True, exist_ok=True)
    header = [
        f"job-hunter-tectonic-status: {'OK' if ok else 'FAILED'}",
        f"exit_code: {compile_exit}",
        f"updated_at: {now_iso()}",  # noqa: F821
    ]
    if note:
        header.append(f"note: {note}")
    tex = Path(resume_tex)
    body = (captured_output or "").strip()
    if ok and tex.is_file():
        try:
            run_kw: dict = {
                "capture_output": True,
                "text": True,
                "encoding": "utf-8",
                "errors": "replace",
                "timeout": 120,
                "cwd": str(tex.parent),
            }
            try:
                from jobhunter.platform.spawn import hidden_child_kwargs

                run_kw.update(hidden_child_kwargs())
            except Exception:
                pass
            proc = subprocess.run(  # noqa: F821
                [TECTONIC_BIN, "-o", str(tex.parent), str(tex)],  # noqa: F821
                **run_kw,
            )
            fresh = ((proc.stdout or "") + (proc.stderr or "")).strip()
            if fresh:
                body = fresh
            pdf_path = tex.with_suffix(".pdf")
            if proc.returncode != 0:
                if pdf_path.is_file() and ok:
                    header.append(f"refresh_exit: {proc.returncode}")
                else:
                    header[0] = "job-hunter-tectonic-status: FAILED"
                    header[1] = f"exit_code: {proc.returncode}"
        except Exception as exc:
            body = (body + f"\nwarn: tectonic log refresh skipped: {exc}").strip()
    parts = header + ["--- tectonic output ---"]
    if body:
        parts.append(body[-12000:])
    log_path.write_text("\n".join(parts).rstrip() + "\n", encoding="utf-8")
    return log_path


def _persist_compiled_resume_after_tectonic(
    job_id: str,
    *,
    resume_pdf: Path,
    compile_ok: bool,
    compile_exit: int = 0,
    compile_log: Path | str | None = None,
    resume_only: bool = False,
) -> None:
    """Post-tectonic single-row handoff (SQLite ``locked_job_for_write`` via ``_patch_job``).

    Must **not** take a full-store ``locked_jobs_for_write`` under ``_lock`` —
    that wedges :8787 under discovery load and leaves a no-``_running_procs``
    gap where orphan reconcile false-stucks after successful PartyRock+tectonic
    (Wayve 2026-09-17: PDF on disk, status orphan-stuck before fit/resume_ready).
    """
    log_name = Path(compile_log).name if compile_log else "tectonic.log"
    # Stale check outside ``_lock`` — ``_patch_job`` acquires it itself.
    if _fill_run_stale(job_id):
        return
    if _job_fill_aborted(job_id):
        return
    if compile_ok and resume_pdf.exists():
        resume_tex = resume_pdf.with_suffix(".tex")
        note = ""
        if compile_exit != 0:
            note = "PDF on disk after fix; log refreshed"
        try:
            _refresh_tectonic_job_log(
                job_id,
                resume_tex,
                ok=True,
                compile_exit=0,
                note=note,
            )
        except Exception as exc:
            print(f"warn: tectonic log refresh for {job_id}: {exc}")
        try:
            rel = str(resume_pdf.relative_to(ROOT))
        except ValueError:
            rel = str(resume_pdf)
        fields: dict = {
            "resume_path": rel,
            "question": None,
        }
        if resume_only:
            # Stay in tailoring until the pipeline parks on resume_ready.
            fields["status_detail"] = (
                "Resume tailored and compiled."
                if compile_exit == 0
                else "Resume PDF fixed after tectonic failure."
            )
        else:
            fields["status"] = "navigating"
            fields["status_detail"] = (
                "Resume tailored and compiled. Preparing fill…"
                if compile_exit == 0
                else "Resume PDF fixed after tectonic failure. Preparing fill…"
            )
        _patch_job(job_id, **fields)
        # applied-email stamp is best-effort and needs the job dict.
        try:
            with _lock:
                if _jl_use_jobs_db():
                    from jobs_lock import locked_job_for_write

                    with locked_job_for_write(job_id) as job:
                        if job is not None:
                            stamp_applied_email_if_missing(job)
                else:
                    with locked_jobs_for_write() as data:
                        job = next(
                            (j for j in data["jobs"] if j["id"] == job_id), None
                        )
                        if job is not None:
                            stamp_applied_email_if_missing(job)
        except Exception as e:
            print(f"warn: stamp_applied_email after tectonic for {job_id}: {e}")
    else:
        _patch_job(
            job_id,
            status="stuck",
            question=(
                f"resume.tex was produced but tectonic failed to "
                f"compile it (exit {compile_exit}, see {log_name}). The LaTeX likely has "
                "a real syntax error - can you check it, or should I have the agent fix it?"
            ),
        )
    # Mac Desktop resume sync waits for page-fit / final publish — not this
    # mid-pipeline tectonic handoff (incomplete PDFs must not sync).


def _enqueue_mac_desktop_resume_sync(job_id: str) -> None:
    """Best-effort: sync this job's resume to Mac ``~/Desktop/Resumes``.

    Remote names come from ``sync_resumes_to_mac_desktop``:
    ``Company (Title YYYY-MM-DD).pdf`` + ``latex/<same-stem>.tex``.
    Does not touch Windows ``resumes/by_company/``.
    """
    try:
        root = ROOT  # noqa: F821 — server adopt injects ROOT
    except NameError:
        from pathlib import Path as _Path

        root = _Path(__file__).resolve().parent.parent
    script = root / "scripts" / "sync_resumes_to_mac_desktop.py"
    if not script.is_file():
        return
    try:
        import sys as _sys
        import subprocess as _sp

        args = [_sys.executable, str(script), "--job-id", str(job_id), "--fast", "--quiet"]
        kwargs: dict = {
            "args": args,
            "cwd": str(root),
            "stdout": _sp.DEVNULL,
            "stderr": _sp.DEVNULL,
            "stdin": _sp.DEVNULL,
        }
        if os.name == "nt":
            kwargs["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000
            kwargs["close_fds"] = True
        else:
            kwargs["start_new_session"] = True
        _sp.Popen(**kwargs)
    except OSError:
        pass


def _sync_mac_desktop_resume_now(job_id: str, *, timeout_s: float = 40.0) -> dict:
    """Wait briefly for a targeted Mac Desktop push of this job's latest resume.

    Fit+Recompile uses this so Finder shows the new PDF before the save
    response returns. Falls back to detached ``--fast`` enqueue on failure.
    """
    try:
        import sys as _sys

        try:
            root = ROOT  # noqa: F821 — server adopt injects ROOT
        except NameError:
            from pathlib import Path as _Path

            root = _Path(__file__).resolve().parent.parent
        scripts = str(root / "scripts")
        if scripts not in _sys.path:
            _sys.path.insert(0, scripts)
        from sync_resumes_to_mac_desktop import sync_job_immediate

        result = sync_job_immediate(str(job_id), timeout_s=timeout_s, quiet=True)
        if isinstance(result, dict) and result.get("ok"):
            return result
        err = (result or {}).get("error") if isinstance(result, dict) else None
        print(f"warn: mac desktop immediate sync: {err or result}")
        _enqueue_mac_desktop_resume_sync(job_id)
        return result if isinstance(result, dict) else {"ok": False}
    except Exception as exc:
        print(f"warn: mac desktop immediate sync failed: {exc}")
        _enqueue_mac_desktop_resume_sync(job_id)
        return {"ok": False, "error": str(exc)}


def _claim_fill_job(job_id: str) -> bool:
    """Register this job as having an active tailor/fill pipeline thread."""
    with _fill_job_guard:
        if job_id in _active_fill_jobs:
            return False
        _active_fill_jobs.add(job_id)
        return True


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
        text = PLAYBOOK_FILE.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return (
        "Here is PLAYBOOK.md in full - you haven't seen it yet this "
        "session, so this saves you the read() call you'd otherwise make "
        f"as your first action:\n\n{text}\n\n---\n\n"
    )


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


def _fill_pipeline_live(job_id: str, session_key: str | None = None) -> bool:
    """True when a tailor/fill thread or tracked proc still owns this job.

    Used by Start to distinguish a leftover ``tailoring`` claim (web
    restart / failed Play left status in-progress) from a live run.
    """
    jid = (job_id or "").strip()
    if jid:
        with _fill_job_guard:
            if jid in _active_fill_jobs:
                return True
    if session_key:
        return _session_running_local(session_key)
    return False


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


def _prewarm_openclaw_browser_async(url: str | None = None, **_kwargs) -> None:
    """Kick PartyRock Chrome without blocking Generate.

    Accepts unused ``url=`` / kwargs so a Windows hotfix caller cannot
    TypeError the Start path. Launch is fire-and-forget (no 45s schtasks
    poll, no idle-tab sweep).
    """

    def _run() -> None:
        try:
            _ensure_openclaw_managed_browser(
                required=False,
                url=url,
                wait_for_cdp=False,
                sweep_idle=False,
            )
        except TypeError:
            # Older adopted ensure() without url=/wait_for_cdp=.
            _ensure_openclaw_managed_browser(required=False)
        except Exception as e:
            print(f"warn: PartyRock prewarm failed: {e}")

    threading.Thread(
        target=_run,
        daemon=True,
        name="partyrock-browser-prewarm",
    ).start()


def _partyrock_keepwarm_loop() -> None:
    """Close idle PartyRock / LinkedIn profiles; never wipe user-data-dirs."""
    raw = ""
    try:
        raw = (os.environ.get("PARTYROCK_KEEPWARM_S") or "45").strip()
        interval = float(raw or "45")
    except ValueError:
        interval = 45.0
    interval = max(15.0, interval)
    while True:
        time.sleep(interval)
        try:
            from chrome_ondemand import close_idle_dedicated_chromes

            close_idle_dedicated_chromes()
        except Exception as e:
            print(f"warn: partyrock keepwarm: {e}")


def start_partyrock_keepwarm() -> None:
    """Idle-close dedicated Chromes. Generate / resolve start them on demand.

    Refresh must not stop the browser. Full UI Quit still can. Never wipe
    ChromePartyRock or ChromeLinkedInResolve.
    """
    threading.Thread(
        target=_partyrock_keepwarm_loop,
        daemon=True,
        name="partyrock-keepwarm",
    ).start()


def _running_session_keys() -> set[str]:
    with _running_procs_lock:
        local_keys = {k for k, p in _running_procs.items() if p.poll() is None}
    gateway_keys = gateway_running_session_keys()
    return local_keys | gateway_keys


def _fill_chrome_pids_for_job(job_id: str | None) -> list[int]:
    """Fill-profile Chrome PIDs for *job_id* (never UI / PartyRock / LinkedIn)."""
    if not job_id:
        return _chrome_for_testing_main_pids()
    try:
        sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))
        from browser_launch import FILL_PROFILES_ROOT, _sanitize_profile_token

        bit = _sanitize_profile_token(job_id)
        root = FILL_PROFILES_ROOT
        markers = [
            f"--user-data-dir={root}/{bit}_",
            f"--user-data-dir={root}\\{bit}_",
            f"--user-data-dir={str(root).replace(chr(92), '/')}/{bit}_",
        ]
        from jobhunter.platform.process import cmdlines_matching

        pids: list[int] = []
        seen: set[int] = set()
        for needle in ("chrome.exe", "Google Chrome", "Google Chrome for Testing"):
            for pid, line in cmdlines_matching(needle):
                if not any(m in line for m in markers):
                    continue
                if pid not in seen:
                    seen.add(pid)
                    pids.append(pid)
        return pids or _chrome_for_testing_main_pids()
    except Exception:
        return _chrome_for_testing_main_pids()


def _graceful_stop_fill_session(
    session_key: str | None,
    *,
    job_id: str | None = None,
) -> None:
    """Stop fill/agent without macOS Chrome-for-Testing crash dialogs.

    Order matters: soft-stop fill Chrome (job-scoped when possible) *before*
    hard-killing the Playwright/python process tree. Killing the parent first
    breaks ``--remote-debugging-pipe`` and CfT aborts → ReportCrash dialog.
    """
    from jobhunter.platform.process import pid_alive
    from jobhunter.platform.spawn import kill_process_tree, terminate_pid

    proc: subprocess.Popen | None = None
    if session_key:
        with _running_procs_lock:
            proc = _running_procs.get(session_key)

    # Phase 1 — soft-stop fill Chrome first (avoids broken-pipe abort).
    cft_pids: list[int] = []
    try:
        cft_pids = _fill_chrome_pids_for_job(job_id)
        for pid in cft_pids:
            terminate_pid(pid, graceful_s=5.0)
    except Exception as e:
        print(f"warn: fill Chrome SIGTERM on session stop: {e}")

    # Phase 2 — soft-stop process tree (Playwright + same-pg children).
    if proc is not None and proc.poll() is None:
        kill_process_tree(proc, wait_s=6.0)

    deadline = time.time() + 6.0
    while time.time() < deadline:
        proc_alive = proc is not None and proc.poll() is None
        cft_alive = [p for p in cft_pids if pid_alive(p)]
        if not proc_alive and not cft_alive:
            break
        time.sleep(0.15)

    # Phase 3 — hard kill leftovers (last resort; quiet-quit flags mitigate dialog).
    if proc is not None and proc.poll() is None:
        kill_process_tree(proc, wait_s=3.0)

    leftover = [p for p in cft_pids if pid_alive(p)]
    try:
        leftover = sorted({*leftover, *_fill_chrome_pids_for_job(job_id)})
        leftover = [p for p in leftover if pid_alive(p)]
    except Exception:
        pass
    for pid in leftover:
        terminate_pid(pid, graceful_s=0.5)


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


def _pgrep_f_pids(pattern: str, *, fresh: bool = False) -> list[int]:
    """PIDs matching a command-line pattern (snapshot-backed; no per-call CIM)."""
    from jobhunter.platform.process import pids_matching

    return pids_matching(pattern, fresh=fresh)


def _is_chrome_for_testing_main_cmd(cmd: str) -> bool:
    """True when *cmd* looks like a Playwright fill Chrome (not Helper)."""
    import re

    if "Helper" in cmd or "crashpad" in cmd:
        return False
    if "Google Chrome for Testing" in cmd:
        return True
    if re.search(r"/chrome(?:\s|$)", cmd):
        return True
    # Windows Playwright chrome.exe — require a debug pipe/port so daily
    # Chrome is not counted. PartyRock is excluded via markers.
    if re.search(r"(?i)(?:^|[\\/])chrome\.exe(?:\s|$)", cmd):
        if "--remote-debugging-pipe" in cmd or "--remote-debugging-port=" in cmd:
            return True
    return False


def _chrome_for_testing_main_pids(*, fresh: bool = False) -> list[int]:
    """Main Google Chrome for Testing processes (Playwright / fast_fill headed).

    Excludes the dashboard UI window (``dashboard_ui_profile`` / ``--app=:8787``)
    and OpenClaw PartyRock CDP (``~/.openclaw/browser/openclaw/user-data`` /
    ``:18800`` / ChromePartyRock). UI teardown is ``launch_dashboard.sh``;
    PartyRock stop is ``_stop_openclaw_managed_browser`` only.

    Shares the process snapshot with fill-hold pattern scans.
    """
    exclude = _fill_cft_exclude_markers()
    from jobhunter.platform.process import process_snapshot

    pids: list[int] = []
    for pid, line in process_snapshot(fresh=fresh):
        if not _is_chrome_for_testing_main_cmd(line):
            continue
        if any(marker in line for marker in exclude):
            continue
        pids.append(int(pid))
    return pids


def _kill_chrome_for_testing() -> list[int]:
    """Tear down Playwright Chrome-for-Testing (form-fill), never daily Chrome."""
    return _kill_pids_term_then_kill(_chrome_for_testing_main_pids(fresh=True))


def _ensure_openclaw_managed_browser(
    *,
    required: bool = False,
    url: str | None = None,
    wait_for_cdp: bool = True,
    sweep_idle: bool = True,
    **_kwargs,
) -> dict:
    """Start PartyRock CDP Chrome (ChromePartyRock on Windows). Never wipes it.

    ``url=`` is accepted so Start/prewarm cannot TypeError. Generate uses
    ``wait_for_cdp=False`` + ``sweep_idle=False`` so paste is not gated on
    schtasks polls or leftover-tab sweeps (tailor_resume claims its own tab).

    *required* (PR2-002): raise ``RuntimeError`` on failure instead of warn-only.
    Keep-warm / Generate kick keep ``required=False``.
    """
    with _openclaw_browser_start_lock:
        try:
            try:
                result = ensure_partyrock_browser_direct(
                    url=url,
                    wait_for_cdp=wait_for_cdp,
                    wait_s=0.0 if not wait_for_cdp else 20.0,
                )
            except TypeError:
                result = ensure_partyrock_browser_direct(url=url)
            if not result.get("ok"):
                msg = (
                    "PartyRock Chrome-for-Testing CDP start failed: "
                    f"{result.get('error') or result}"
                )
                if required:
                    raise RuntimeError(msg)
                print(f"warn: {msg}")
            if result.get("ok") and sweep_idle:
                # Leftover tabs; keep-warm sweeps extras. Generate skips so
                # paste is not gated (open_job_partyrock_tab still claims).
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


def _reset_fill_hold_caches() -> None:
    """Drop verdict memo + process snapshot (tests / after fill start-stop)."""
    with _fill_hold_cache_lock:
        _fill_hold_state["verdict"] = False
        _fill_hold_state["at"] = None
    try:
        from jobhunter.platform.process import invalidate_process_snapshot

        invalidate_process_snapshot()
    except Exception:
        pass


def _captcha_hold_marker_active() -> bool:
    """Cheap file-marker check — never forks CIM/ps."""
    try:
        from captcha_pause import captcha_waiting_marker_active

        if captcha_waiting_marker_active():
            return True
    except Exception:
        for marker in (
            ROOT / "skyvern_runtime" / "real_job_results" / ".captcha_waiting.json",
            ROOT / "logs" / ".captcha_waiting.json",
        ):
            try:
                if marker.is_file():
                    return True
            except OSError:
                pass
    return False


def _fill_hold_browser_active() -> bool:
    """True when a headed fill/CAPTCHA/Ready hold should protect CfT (CHR2-002/003).

    Signals: fresh captcha wait marker (TTL — CHR2-005), live fast_fill /
    run_fill_visible / hybrid_fill / real_job_test, or any Playwright fill
    Chrome-for-Testing main (excludes dashboard UI + OpenClaw PartyRock /
    ChromePartyRock — CHR3-004). PartyRock-alone is never a fill hold.

    Captcha markers short-circuit even when the memo is False. List GETs
    must not call this before the stamp cache / since_rev hit.
    Stamp the 15s memo *after* the shared process snapshot scan.
    """
    if _captcha_hold_marker_active():
        return True
    now = time.monotonic()
    at = _fill_hold_state.get("at")
    if at is not None and (now - at) < _FILL_HOLD_MEMO_S:
        return bool(_fill_hold_state.get("verdict"))
    with _fill_hold_cache_lock:
        now = time.monotonic()
        at = _fill_hold_state.get("at")
        if at is not None and (now - at) < _FILL_HOLD_MEMO_S:
            return bool(_fill_hold_state.get("verdict"))
        verdict = _fill_hold_browser_active_uncached()
        _fill_hold_state["verdict"] = verdict
        _fill_hold_state["at"] = time.monotonic()
        return verdict


def _fill_hold_browser_active_uncached() -> bool:
    if _captcha_hold_marker_active():
        return True
    from jobhunter.platform.process import process_snapshot

    rows = process_snapshot()
    for _pid, cmd in rows:
        if any(pat in cmd for pat in _FILL_SCRIPT_PATTERNS):
            return True
    # Same snapshot — PartyRock / ChromePartyRock excluded in CfT filter.
    return bool(_chrome_for_testing_main_pids())


def _stop_openclaw_managed_browser() -> dict:
    """Stop the PartyRock tailor CDP Chrome (port 18800).

    OpenClaw-free: there is no ``openclaw browser stop`` anymore — we launched
    Chrome-for-Testing directly, so we tear it down directly too, by killing
    only processes that carry the persistent user-data-dir or
    ``--remote-debugging-port=18800`` (never the user's daily Chrome).
    """
    if sys.platform == "win32":
        try:
            from chrome_ondemand import PARTYROCK, stop_role

            out = stop_role(PARTYROCK)
            return {"cli_stop": False, "killed": out.get("killed") or [], **out}
        except Exception:
            pass
    result: dict = {"cli_stop": False, "killed": []}
    # Match identifiable argv for the PartyRock CfT main(s) only.
    patterns = [
        f"--user-data-dir={OPENCLAW_BROWSER_USER_DATA}",
        f"--remote-debugging-port={OPENCLAW_BROWSER_CDP_PORT}",
    ]
    leftover: list[int] = []
    for pat in patterns:
        leftover.extend(_pgrep_f_pids(pat, fresh=True))
    # Drop helpers — killing the main Chrome is enough; helpers die with it.
    # Still include all matched PIDs: Helpers share the same user-data-dir argv
    # and can linger in Dock if the main exits oddly; SIGTERM on helpers is safe.
    killed = _kill_pids_term_then_kill(leftover)
    result["killed"] = killed
    return result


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
    if "paste_play_started" in low:
        return "partyrock", "Pasted JD and clicked Play — PartyRock generating…"
    if "submitted jd" in low or "pasted jd" in low:
        return "partyrock", "Pasted job description into PartyRock — Play running"
    if "cdp ready" in low or "partyrock ui ready" in low:
        return "partyrock", s_body[:500]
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
    low = (detail or "").lower()
    paste_play = event == "partyrock" and (
        "play" in low or "pasted" in low or "paste_play" in low
    )
    append_fill_activity(job_id, event=event, detail=detail, persist=paste_play)
    if paste_play and not _job_fill_aborted(job_id):
        _patch_job(job_id, status_detail=detail)


def pipeline_milestone(
    job_id: str,
    *,
    event: str,
    detail: str,
    status: str | None = None,
    status_detail: str | None = None,
) -> None:
    """Emit a human milestone into Live activity (+ optional durable timeline + patch).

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
    # Timeline persist: skip hot PartyRock/PDF chatter (activity buffer is enough).
    # Job patches use SQLite single-row ``_patch_job`` — cheap enough to keep
    # status_detail + updated_at fresh so orphan reconcile does not false-stuck
    # mid-compile after PartyRock wrote LaTeX (Wayve 2026-09-17).
    terminal = status in {
        "resume_ready",
        "stuck",
        "ready_for_review",
        "applied",
        "error",
    }
    persist = bool(terminal) or event not in {"partyrock", "pdf", "resume", "log"}
    append_fill_activity(job_id, event=event, detail=detail, persist=persist)
    patch: dict = {}
    if status is not None:
        patch["status"] = status
    if status_detail is not None:
        patch["status_detail"] = status_detail
    elif detail and (terminal or status is not None):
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


def _expand_resume_fs_path(raw: str) -> list[Path]:
    """Candidate paths for a stored resume string, including WSL/Mac leftovers."""
    text = (raw or "").strip()
    if not text:
        return []
    found: list[Path] = []
    p = Path(text)
    found.append(p if p.is_absolute() else ROOT / p)
    posix = text.replace("\\", "/")
    marker = "/job-hunter/"
    if marker in posix:
        found.append(ROOT / posix.split(marker, 1)[1])
    if (
        posix.startswith("/mnt/")
        and len(posix) > 6
        and posix[5].isalpha()
        and posix[6] == "/"
        and sys.platform == "win32"
    ):
        found.append(Path(f"{posix[5]}:/{posix[7:]}"))
    return found


def _by_company_search_dirs() -> list[Path]:
    """Live by_company plus pre-desktop backups when the live dir is a dangling symlink.

    ``resumes/`` has one folder per job. Globbing it on every list row made
    Applied ``GET /api/jobs`` spend tens of seconds in directory walks while
    Open stayed cached. Memoize per resumes root.
    """
    root_key = str(RESUMES_DIR)
    now = time.monotonic()
    memo = getattr(_by_company_search_dirs, "_memo", None)
    if (
        isinstance(memo, tuple)
        and len(memo) == 3
        and memo[0] == root_key
        and (now - float(memo[1])) < 60.0
    ):
        return list(memo[2])
    dirs: list[Path] = [RESUMES_DIR / "by_company"]
    try:
        dirs.extend(
            sorted(
                p
                for p in RESUMES_DIR.glob("by_company.pre-desktop-*")
                if p.is_dir()
            )
        )
    except OSError:
        pass
    try:
        _by_company_search_dirs._memo = (root_key, now, tuple(dirs))
    except Exception:
        pass
    return dirs


def _first_existing_resume(candidates: list[Path]) -> Path | None:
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


def _writable_by_company_dir() -> Path:
    """Prefer a real directory; skip a dangling Mac/WSL Desktop symlink."""
    dest = RESUMES_DIR / "by_company"
    try:
        if dest.exists():
            return dest
        if dest.is_symlink():
            backups = [
                p for p in _by_company_search_dirs() if p != dest and p.is_dir()
            ]
            if backups:
                return backups[-1]
    except OSError:
        pass
    return dest


def resolve_job_resume_file(job: dict | None) -> Path | None:
    """Return an on-disk resume PDF for this job, or None.

    Prefers ``job.resume_path`` only when the file exists, then
    ``resume_by_company_path``, ``resumes/<id>/resume.pdf``, then
    ``uploaded_resume.pdf``. Stale strings that point at missing files
    are ignored. Also tries conventional ``Company_resume_<file_id>.pdf``
    under by_company and ``by_company.pre-desktop-*`` backups.
    """
    if not isinstance(job, dict):
        return None
    # Stat cheap explicit paths before scanning resumes/. Applied rows almost
    # always have resume_path; the old code globbed by_company first anyway,
    # so each of 50 rows listed the whole resumes tree (~250ms) and the tab
    # hung until the client gave up. Progress then 503'd (list build slots full).
    rp = (job.get("resume_path") or "").strip()
    if rp:
        hit = _first_existing_resume(_expand_resume_fs_path(rp))
        if hit is not None:
            return hit
    rbc = (job.get("resume_by_company_path") or "").strip()
    if rbc:
        hit = _first_existing_resume(_expand_resume_fs_path(rbc))
        if hit is not None:
            return hit
    published_name = conventional_resume_filename(job)
    if published_name:
        hit = _first_existing_resume(
            [folder / published_name for folder in _by_company_search_dirs()]
        )
        if hit is not None:
            return hit
    jid = str(job.get("id") or "").strip()
    if not jid:
        return None
    tail = [
        RESUMES_DIR / jid / "resume.pdf",
        RESUMES_DIR / jid / "uploaded_resume.pdf",
    ]
    if published_name:
        tail.append(RESUMES_DIR / jid / published_name)
    return _first_existing_resume(tail)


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
            by_company_dir=_writable_by_company_dir(),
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
    """Return a readable resume PDF, publishing to by_company when possible.

    Preview/download must not 404 when the job-dir PDF exists but publishing
    fails (dangling ``resumes/by_company`` symlink to a Mac Desktop path).

    Critical: do **not** take ``locked_jobs_for_write`` when a PDF already
    exists. Every OmniDex iframe GET used to load the full jobs store under
    an exclusive write — that wedges the threaded :8787 server and leaves
    the preview mount as a solid black pane.
    """
    with _lock:
        data = read_jobs()
        job = next(
            (
                j
                for j in data["jobs"]
                if str(j.get("id")) == str(job_id)
            ),
            None,
        )
        if job is None:
            return None
        source = resolve_job_resume_file(job)
        if source is None or source.suffix.lower() != ".pdf":
            return None
        # Already on disk at the conventional by_company path — serve it.
        rbc = (job.get("resume_by_company_path") or "").strip()
        if rbc:
            for cand in _expand_resume_fs_path(rbc):
                try:
                    if cand.is_file() and cand.suffix.lower() == ".pdf":
                        return cand
                except OSError:
                    pass
        has_file_id = bool(str(job.get("file_id") or "").strip())

    # file_id already allocated: best-effort publish without exclusive write.
    if has_file_id:
        published = _publish_resume_by_company(job, source, None)
        if published is not None:
            try:
                if published.is_file():
                    return published
            except OSError:
                pass
        return source

    # Rare: allocate file_id / stamp by_company under exclusive write.
    with _lock:
        with locked_jobs_for_write() as data:
            job = next(
                (
                    j
                    for j in data["jobs"]
                    if str(j.get("id")) == str(job_id)
                ),
                None,
            )
            if job is None:
                return source
            source = resolve_job_resume_file(job) or source
            if source is None or source.suffix.lower() != ".pdf":
                return None
            published = _publish_resume_by_company(job, source, data)
            if published is not None:
                try:
                    if published.is_file():
                        job["updated_at"] = now_iso()
                        return published
                except OSError:
                    pass
            return source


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
    """Keep a matching .tex next to a saved resume PDF (job dir or by_company).

    Uses the PDF stem for the .tex basename (so a Desktop-style
    ``Company (Title YYYY-MM-DD).pdf`` gets the same stem under ``latex/``).

    If the PDF parent already has a ``latex/`` subdirectory (Mac Desktop/Resumes
    layout, or a rare by_company symlink into that tree), write the .tex there
    so it never lands beside root PDFs. Windows OmniDex by_company normally has
    no ``latex/`` and keeps ``Company_resume_#####.tex`` beside the PDF; Mac
    Finder naming is owned by ``sync_resumes_to_mac_desktop.py``.
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.is_file() or pdf_path.suffix.lower() != ".pdf":
        return None
    src = Path(tex_path) if tex_path is not None else pdf_path.with_suffix(".tex")
    if not src.is_file():
        return None
    latex_dir = pdf_path.parent / "latex"
    if latex_dir.is_dir():
        dest = latex_dir / f"{pdf_path.stem}.tex"
    else:
        dest = pdf_path.with_suffix(".tex")
    try:
        if dest.resolve() != src.resolve():
            dest.parent.mkdir(parents=True, exist_ok=True)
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
                    and not p.name.endswith("_original.tex")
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
    address_errs: list[str] = []
    if not str(snap.get("applied_address") or "").strip():
        snap["applied_address"] = (
            resolve_applied_address_for_job(job, error_out=address_errs) or ""
        )
    profile_loader = None
    if not test_mode:
        def profile_loader():
            if PROFILE_FILE.is_file():
                return json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
            return {}
    kit = build_copy_kit(
        snap,
        test_mode=bool(test_mode),
        tex=tex,
        profile_loader=profile_loader,
    )
    # Surface resolve failures so FastCopy is not a blank mystery on Windows.
    if address_errs and not str(snap.get("applied_address") or "").strip():
        kit["address_resolve_error"] = "; ".join(address_errs)[:400]
    return kit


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
    # Heal PartyRock leftovers (bare &, stray braces, dashes) before
    # tectonic so editor Retry matches the PartyRock write path.
    try:
        import sys as _sys

        scripts = str(ROOT / "scripts")
        if scripts not in _sys.path:
            _sys.path.insert(0, scripts)
        from tailor_resume import fix_known_latex_bugs as _fix_latex

        latex_source = _fix_latex(latex_source or "")
    except Exception as exc:
        print(f"warn: latex sanitizer skipped before compile: {exc}")
    token = f".resume-edit-{uuid.uuid4().hex}"
    temp_tex = job_dir / f"{token}.tex"
    temp_pdf = temp_tex.with_suffix(".pdf")
    temp_tex.write_text(latex_source, encoding="utf-8")
    try:
        try:
            compile_kw = {
                "capture_output": True,
                "text": True,
                "encoding": "utf-8",
                "errors": "replace",
                "timeout": 90,
                "cwd": str(job_dir),
            }
            try:
                from jobhunter.platform.spawn import hidden_child_kwargs

                compile_kw.update(hidden_child_kwargs())
            except Exception:
                pass
            compile_proc = subprocess.run(
                [TECTONIC_BIN, temp_tex.name],
                **compile_kw,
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
            fit_kw = {
                "capture_output": True,
                "text": True,
                "encoding": "utf-8",
                "errors": "replace",
                "timeout": 120,
                "cwd": str(job_dir),
                "env": fit_env,
            }
            try:
                from jobhunter.platform.spawn import hidden_child_kwargs

                fit_kw.update(hidden_child_kwargs())
            except Exception:
                pass
            fit_proc = subprocess.run(
                [
                    PYTHON_BIN,
                    "-u",
                    str(ROOT / "scripts" / "fit_resume_pages.py"),
                    str(temp_tex),
                ],
                **fit_kw,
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
        try:
            _refresh_tectonic_job_log(
                job_dir.name,
                job_dir / "resume.tex",
                ok=True,
                compile_exit=0,
                captured_output=compile_output,
                note="LaTeX editor compile",
            )
        except Exception as exc:
            print(f"warn: tectonic log refresh for {job_dir.name}: {exc}")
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


def resolve_applied_address_for_job(
    job: dict,
    *,
    error_out: list | None = None,
) -> str | None:
    """Resolve synthetic mailing address from resume city → fixture bank.

    Same path as scripts/backfill_applied_addresses.py / pick_address.py.
    Never reads profile.json. Returns a formatted line or None.
    Deterministic apartment pick seeded by job id (or sorted-first).
    When *error_out* is provided, append a short reason on failure (FastCopy).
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
            if error_out is not None:
                error_out.append(f"non-US location: {loc[:80]}")
            return None
    resume = _find_resume_for_address(job)
    if not resume:
        if error_out is not None:
            error_out.append("no resume PDF/tex for address resolve")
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
        line = format_address_line(pick) or None
        if not line and error_out is not None:
            error_out.append("address bank returned empty line")
        return line
    except Exception as e:
        print(f"warn: applied_address resolve failed for {job.get('id')}: {e}")
        if error_out is not None:
            error_out.append(str(e)[:240])
        return None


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
    elif os.name == "nt":
        # No native tk HUD on Windows prod — DOM overlay is the pause control.
        env.setdefault("FASTFILL_DOM_OVERLAY", "1")
        env.setdefault("FASTFILL_NATIVE_HUD", "0")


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
            rep = json.loads(out_path.read_text(encoding="utf-8"))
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
                rep = json.loads(out_path.read_text(encoding="utf-8"))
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
            report = json.loads(out_path.read_text(encoding="utf-8"))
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
                    report = json.loads(hybrid_out.read_text(encoding="utf-8"))
                    break
                except Exception:
                    report = None

    # Both engines must declare never_submit and must not have clicked
    # Submit. A True click with never_submit still true is a lie if the
    # status line says "Never submitted".
    if report is not None and (
        report.get("never_submit") is not True or report.get("submit_clicked") is True
    ):
        return (
            f"{prefix} SAFETY: Fast fill report via {engine} violated never_submit "
            f"(never_submit={report.get('never_submit')!r}, "
            f"submit_clicked={report.get('submit_clicked')!r}). "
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
            f"Never submitted. {mode_note} "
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
        return (
            f"{prefix} Fast fill finished via {engine}: status={status}, "
            f"elapsed={elapsed_s}.{extra} Never submitted "
            f"(test_mode={report.get('test_mode', test_mode)})."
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
    preclaimed: bool = False,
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

    test_mode=True (dashboard Test Mode ON) → same Best-Resume-v1 PartyRock URL,
    then Playwright fast_fill with dummy (same as Fast fill button) —
    never the agent fill path (avoids openclaw/node PATH failures after
    PartyRock and keeps Test Mode never-submit + dummy-only).
    test_mode=True + skip_partyrock=True → no PartyRock / tailor_resume;
    go straight to headed fast_fill with dummy resume + DUMMY_PROFILE.
    test_mode=False → same Best-Resume-v1 URL, then Playwright fast_fill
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
    claimed = bool(preclaimed)
    ctx_token = _bind_fill_run_ctx(job_id, run_gen)
    try:
        if claimed:
            pass
        elif not _claim_fill_job_for_run(job_id, run_gen):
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
    # Skip PartyRock when a resume is already on disk (upload or prior tailor),
    # or when Test Mode explicitly bypasses PartyRock — unless the dashboard
    # requested force_partyrock (Tailor + fill / explicit regenerate).
    # Generate-only without force reuses an on-disk PDF (no PartyRock).
    with _lock:
        data = read_jobs()
        job0 = next((j for j in data["jobs"] if j["id"] == job_id), None)
        if job0 is None:
            return
        existing_resume = resolve_job_resume_file(job0)
        apply_url0 = (job0.get("apply_url") or job0.get("job_url") or "").strip()

    if resume_only and existing_resume is None:
        force_partyrock = True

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
        if full_jd_file.exists():
            job_description = full_jd_file.read_text(
                encoding="utf-8", errors="replace"
            )
        else:
            job_description = job.get("job_description") or ""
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
                extract_kw = {
                    "capture_output": True,
                    "text": True,
                    "encoding": "utf-8",
                    "errors": "replace",
                    "timeout": 45,
                }
                try:
                    from jobhunter.platform.spawn import hidden_child_kwargs

                    extract_kw.update(hidden_child_kwargs())
                except Exception:
                    pass
                proc = subprocess.run(
                    [
                        PYTHON_BIN,
                        "-u",
                        str(ROOT / "scripts" / "extract_job_posting.py"),
                        extract_url,
                    ],
                    **extract_kw,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    result = json.loads(proc.stdout)
                    description = (result.get("description") or "").strip()
                    if description:
                        job_dir = RESUMES_DIR / job_id
                        job_dir.mkdir(parents=True, exist_ok=True)
                        (job_dir / "jd_full.txt").write_text(
                            description, encoding="utf-8"
                        )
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
    jd_file.write_text(job_description, encoding="utf-8")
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
            [TECTONIC_BIN, "-o", str(resume_tex.parent), str(resume_tex)],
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
        # Generate / Tailor+fill (force_partyrock) must re-run PartyRock even
        # when resume.tex/pdf leftovers exist from a prior attempt.
        if force_partyrock and (resume_tex.exists() or resume_pdf.exists()):
            append_fill_activity(
                job_id,
                event="partyrock",
                detail=(
                    "Leftover resume on disk — force_partyrock regenerating "
                    "via PartyRock."
                ),
                persist=True,
            )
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
            # Kick Chrome immediately. Do not wait for schtasks / CDP / idle
            # sweep — tailor_resume pastes as soon as the PartyRock UI is
            # interactive. url= is absorbed even on older ensure() signatures.
            try:
                _ensure_openclaw_managed_browser(
                    required=False,
                    url=pr_url,
                    wait_for_cdp=False,
                    sweep_idle=False,
                )
            except TypeError:
                _ensure_openclaw_managed_browser(required=False)
        except RuntimeError as e:
            # PR2-003: replace stale "Opening PartyRock…" with actionable stuck.
            if not _job_fill_aborted(job_id):
                _patch_job(
                    job_id,
                    status="stuck",
                    status_detail=(
                        f"PartyRock browser failed to start: {e}. "
                        "Fix: `./open_partyrock.sh` or "
                        "scripts\\open_partyrock_windows.ps1 "
                        "(ChromePartyRock + CDP :18800), then Retry."
                    ),
                    question=(
                        "PartyRock CDP did not come up. Run "
                        "`./open_partyrock.sh` or "
                        "scripts\\open_partyrock_windows.ps1, then Retry. "
                        "Never wipe ChromePartyRock."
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
                tailor_err = ""
                try:
                    log_text = Path(tailor_log).read_text(encoding="utf-8", errors="replace")
                    for line in reversed(log_text.splitlines()):
                        if "error:" in line.lower():
                            # Drop leading [HH:MM:SS] if present.
                            tailor_err = line.split("]", 1)[-1].strip()
                            if tailor_err.lower().startswith("error:"):
                                tailor_err = tailor_err[6:].strip()
                            break
                except Exception:
                    tailor_err = ""
                detail = (
                    f"PartyRock generate-resume failed (exit {tailor_exit}). "
                    + (f"{tailor_err} " if tailor_err else "")
                    + f"See {Path(tailor_log).name}. Use Retry or open "
                    "scripts\\open_partyrock_windows.ps1 "
                    "(schtasks /IT interactive Chrome) then Retry."
                )
                question = (
                    "PartyRock Flow not found or session logged out. "
                    "Sign in via open_partyrock_windows.ps1, confirm Best Resume v1 "
                    "exists, then Retry."
                    if tailor_err and (
                        "flow not found" in tailor_err.lower()
                        or "logged out" in tailor_err.lower()
                        or "sign-in" in tailor_err.lower()
                    )
                    else (
                        "Generate resume failed in PartyRock. Check the tailor "
                        "log / PartyRock tab, then Retry or Skip."
                    )
                )
                append_fill_activity(job_id, event="error", detail=detail)
                if not _job_fill_aborted(job_id):
                    _patch_job(
                        job_id,
                        status="stuck",
                        status_detail=detail,
                        question=question,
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
                persist=False,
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
            [TECTONIC_BIN, "-o", str(resume_tex.parent), str(resume_tex)],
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
        # Single-row publish — avoid full-store EX write under ``_lock`` (same
        # wedge class as post-tectonic persist).
        pub = None
        try:
            with _lock:
                if _jl_use_jobs_db():
                    from jobs_lock import locked_job_for_write

                    with locked_job_for_write(job_id) as job:
                        if job is not None:
                            pub = _publish_resume_by_company(job, resume_pdf, None)
                            job["updated_at"] = now_iso()
                            if pub is not None:
                                published_name = pub.name
                            else:
                                published_name = (
                                    conventional_resume_filename(job) or None
                                )
                else:
                    with locked_jobs_for_write() as data:
                        job = next(
                            (j for j in data["jobs"] if j["id"] == job_id), None
                        )
                        if job is not None:
                            pub = _publish_resume_by_company(job, resume_pdf, data)
                            job["updated_at"] = now_iso()
                            if pub is not None:
                                published_name = pub.name
                            else:
                                published_name = (
                                    conventional_resume_filename(job) or None
                                )
        except Exception as e:
            print(f"warn: resume publish after fit for {job_id}: {e}")
            published_name = None
        if published_name is not None:
            append_fill_activity(
                job_id,
                event="resume",
                detail=f"Published resume → {published_name}",
            )
        _enqueue_mac_desktop_resume_sync(job_id)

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
        log_path.write_text("", encoding="utf-8")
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

