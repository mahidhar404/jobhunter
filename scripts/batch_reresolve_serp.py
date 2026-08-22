#!/usr/bin/env python3
"""Batch re-resolve pruned unresolved_apply_url jobs via rotating HTML SERP.

Per job (sequential, workers=1):
  1. Optional cheap pass: existing apply_url / sibling company+title
  2. ``resolve_job`` with rotating HTML backends (Brave HTML → Bing → DDG)
     — no Google browser SERP, no LinkedIn session/CDP

Opt-in NordVPN + Google (manual batch CLI only — not discovery default):
  ``--nordvpn`` or ``NORDVPN_SERP=1`` enables Google CSE/HTML in rotation,
  NordVPN country switches on block/CAPTCHA/rate-limit, and Google cooldown
  circuit breaker. Never solves CAPTCHA; never routes LinkedIn through VPN.

State: logs/batch_reresolve_serp_state.json
Per-batch: logs/batch_reresolve_serp_batch{N}.json

Usage:
  .venv/bin/python3 scripts/batch_reresolve_serp.py --write
  .venv/bin/python3 scripts/batch_reresolve_serp.py --write --batch-size 20
  .venv/bin/python3 scripts/batch_reresolve_serp.py --write --reset-state
  .venv/bin/python3 scripts/batch_reresolve_serp.py --write --allow-cse
  NORDVPN_SERP=1 .venv/bin/python3 scripts/batch_reresolve_serp.py --write --nordvpn
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import nordvpn_rotate  # noqa: E402
import serp_batch_smart  # noqa: E402
from resolve_apply_urls import (  # noqa: E402
    DEFAULT_DELAY_S,
    UNRESOLVED_APPLY_URL_REASON,
    _CSE_QUOTA_EXHAUSTED,
    _restore_method_bucket,
    available_search_backends,
    filter_candidate_urls,
    locked_jobs_for_read,
    locked_jobs_for_write,
    public_search_was_attempted,
    resolve_job,
    restore_unresolved_deleted_job,
    search_bing_html,
    search_brave_html,
    search_duckduckgo,
    search_brave,
    search_google_cse,
    search_jsearch,
    load_search_keys,
    select_unresolved_deleted_for_reresolve,
    success_apply_resolve_reason,
    try_existing_or_sibling_apply_url,
)

LOGS = ROOT / "logs"
STATE_FILE = LOGS / "batch_reresolve_serp_state.json"
DEFAULT_BATCH_SIZE = 20
DEFAULT_JOB_DELAY_S = DEFAULT_DELAY_S
HTML_BACKEND_NAMES = frozenset({"brave_html", "bing", "duckduckgo"})


def nordvpn_serp_enabled(*, flag: bool | None = None) -> bool:
    if flag is not None:
        return bool(flag)
    return os.environ.get("NORDVPN_SERP", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def count_unresolved(jobs: list) -> int:
    return sum(
        1
        for j in jobs or []
        if isinstance(j, dict)
        and str(j.get("status") or "").strip().lower() == "deleted"
        and str(j.get("deleted_reason") or "").strip().lower() == UNRESOLVED_APPLY_URL_REASON
    )


def load_state(path: Path) -> dict:
    if not path.is_file():
        return {
            "batch_num": 0,
            "processed_ids": [],
            "reports": [],
            "config": {
                "html_only": True,
                "job_delay_s": DEFAULT_JOB_DELAY_S,
                "skip_cheap_pass": False,
                "nordvpn_serp": False,
            },
            "google_cooldown_until": None,
            "google_consecutive_blocks": 0,
            "backend_block_counts": {},
            "last_vpn_country": None,
            "vpn_rotation_idx": 0,
            "started_at": now_iso(),
        }
    try:
        data = json.loads(path.read_text())
        if not isinstance(data, dict):
            raise ValueError("state not dict")
    except (OSError, json.JSONDecodeError, ValueError):
        data = {}
    data.setdefault("batch_num", 0)
    data.setdefault("processed_ids", [])
    data.setdefault("reports", [])
    data.setdefault(
        "config",
        {
            "html_only": True,
            "job_delay_s": DEFAULT_JOB_DELAY_S,
            "skip_cheap_pass": False,
            "nordvpn_serp": False,
        },
    )
    data.setdefault("google_cooldown_until", None)
    data.setdefault("google_consecutive_blocks", 0)
    data.setdefault("backend_block_counts", {})
    data.setdefault("last_vpn_country", None)
    data.setdefault("vpn_rotation_idx", 0)
    return data


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = now_iso()
    path.write_text(json.dumps(state, indent=2, sort_keys=True))


def _backend_order(
    *,
    html_only: bool,
    nordvpn_serp: bool = False,
    state: dict | None = None,
) -> list[str]:
    """Return backend names in rotation order."""
    if nordvpn_serp:
        return serp_batch_smart.smart_backend_order(
            html_only=html_only,
            include_google=True,
            state=state or {},
        )
    names = [b["name"] for b in available_search_backends(include_ddg=True)]
    if html_only or _CSE_QUOTA_EXHAUSTED:
        names = [n for n in names if n not in ("google_cse", "brave", "jsearch")]
    # Ensure HTML trio present and ordered Brave → Bing → DDG.
    ordered: list[str] = []
    for want in ("brave_html", "bing", "duckduckgo"):
        if want in names:
            ordered.append(want)
    for n in names:
        if n not in ordered and n not in HTML_BACKEND_NAMES:
            ordered.append(n)
    return ordered


def make_rotating_search(
    *,
    html_only: bool,
    meta: dict[str, Any] | None = None,
):
    """Search fn: rotate configured backends; record winning backend in meta."""
    keys = load_search_keys()
    order = _backend_order(html_only=html_only)
    collected_global: list[str] = []

    def _run_backend(name: str, query: str) -> list[str]:
        if name == "bing":
            return search_bing_html(query)
        if name == "brave_html":
            return search_brave_html(query)
        if name == "duckduckgo":
            return search_duckduckgo(query)
        if name == "brave" and keys.get("brave"):
            return search_brave(query, keys["brave"])
        if name == "google_cse" and keys.get("google_cse_cx") and not _CSE_QUOTA_EXHAUSTED:
            cse_keys = keys.get("google_cse_keys") or (
                [keys["google_cse_key"]] if keys.get("google_cse_key") else []
            )
            if cse_keys:
                return search_google_cse(query, cse_keys, keys["google_cse_cx"])
        if name == "jsearch" and keys.get("jsearch"):
            return search_jsearch(query, keys["jsearch"])
        return []

    def search(query: str) -> list[str]:
        collected: list[str] = list(collected_global)
        for name in order:
            if name == "duckduckgo" and collected:
                continue
            try:
                urls = _run_backend(name, query) or []
            except Exception:
                urls = []
            if not urls:
                continue
            if meta is not None:
                meta.setdefault("backends_tried", []).append(name)
                meta["last_backend"] = name
            collected.extend(urls)
            if filter_candidate_urls(collected):
                if meta is not None:
                    meta["winning_backend"] = name
                return collected
        return collected

    return search


def resolve_one_deleted(
    job: dict,
    all_jobs: list,
    *,
    write: bool,
    html_only: bool,
    skip_cheap: bool,
    job_delay_s: float,
    nordvpn_serp: bool = False,
    state: dict | None = None,
    rotator: nordvpn_rotate.CountryRotator | None = None,
    on_state_change: Any | None = None,
) -> dict[str, Any]:
    """Resolve a single deleted job; restore on high confidence when write=True."""
    jid = str(job.get("id") or "")
    out: dict[str, Any] = {
        "id": jid,
        "company": job.get("company"),
        "title": job.get("title"),
        "restored": False,
        "method": None,
        "backend": None,
        "reason": None,
        "confidence": None,
        "url": None,
        "error": None,
    }

    if not skip_cheap:
        cheap = try_existing_or_sibling_apply_url(job, all_jobs)
        if cheap and str(cheap.get("confidence") or "") == "high" and cheap.get("url"):
            bucket = _restore_method_bucket(cheap.get("reason"), cheap.get("method"))
            out.update(
                {
                    "confidence": "high",
                    "reason": str(cheap.get("reason") or bucket),
                    "method": bucket,
                    "url": str(cheap.get("url") or ""),
                    "backend": None,
                }
            )
            if write:
                ok, err = _persist_restore(
                    jid,
                    url=out["url"],
                    resolve_reason=success_apply_resolve_reason(cheap),
                    resolve_method=str(cheap.get("method") or bucket),
                )
                out["restored"] = ok
                out["error"] = err
            else:
                out["restored"] = True
            return out

    snap = dict(job)
    snap["status"] = "discovered"
    snap.pop("deleted_reason", None)
    meta: dict[str, Any] = {}
    if nordvpn_serp:
        search_fn = serp_batch_smart.make_smart_rotating_search(
            html_only=html_only,
            include_google=True,
            state=state or {},
            rotator=rotator,
            meta=meta,
            on_state_change=on_state_change,
        )
    else:
        search_fn = make_rotating_search(html_only=html_only, meta=meta)
    try:
        result = resolve_job(
            snap,
            search_fn=search_fn,
            write=False,
            linkedin_session=False,
            delay_s=min(0.5, job_delay_s / 4) if job_delay_s else 0.0,
        )
    except Exception as e:
        out["error"] = str(e)[:200]
        out["reason"] = "exception"
        out["confidence"] = "low"
        return out

    conf = str(result.get("confidence") or "low")
    reason = str(result.get("reason") or "unknown")
    method = _restore_method_bucket(result.get("reason"), result.get("method"))
    out.update(
        {
            "confidence": conf,
            "reason": reason,
            "method": method,
            "backend": meta.get("winning_backend") or meta.get("last_backend"),
            "backends_tried": meta.get("backends_tried") or [],
            "blocks": meta.get("blocks") or [],
            "vpn_rotations": meta.get("vpn_rotations") or [],
        }
    )

    if conf != "high" or not result.get("url"):
        if write and public_search_was_attempted(job, result):
            try:
                with locked_jobs_for_write() as data:
                    live = next(
                        (j for j in data.get("jobs") or [] if str(j.get("id") or "") == jid),
                        None,
                    )
                    if live is not None:
                        live["apply_resolve_search_attempted"] = True
                        live["apply_resolve_reason"] = reason[:80]
                        live["apply_resolve_at"] = now_iso()
                        live["updated_at"] = now_iso()
            except Exception as e:
                out["error"] = f"stamp_failed: {e}"[:200]
        return out

    url = str(result.get("url") or "").strip()
    out["url"] = url
    if not write:
        out["restored"] = True
        return out

    ok, err = _persist_restore(
        jid,
        url=url,
        resolve_reason=str(result.get("reason") or "public_search"),
        resolve_method=str(result.get("method") or method),
    )
    out["restored"] = ok
    out["error"] = err
    return out


def _persist_restore(
    jid: str,
    *,
    url: str,
    resolve_reason: str,
    resolve_method: str,
) -> tuple[bool, str | None]:
    unblocked = None
    try:
        with locked_jobs_for_write() as data:
            live = next(
                (j for j in data.get("jobs") or [] if str(j.get("id") or "") == jid),
                None,
            )
            if live is None:
                return False, "job_missing"
            if not restore_unresolved_deleted_job(
                live,
                apply_url=url,
                resolve_reason=resolve_reason,
                resolve_method=resolve_method,
            ):
                return False, "restore_rejected"
            live["apply_resolve_search_attempted"] = True
            unblocked = dict(live)
    except Exception as e:
        return False, f"write_error: {e}"[:200]

    if unblocked is not None:
        try:
            from blocked_urls import unblock_job

            unblock_job(unblocked)
        except Exception:
            pass
    return True, None


def run_one_batch(state: dict, *, write: bool, batch_size: int) -> dict | None:
    cfg = state.get("config") or {}
    skip_ids = {str(x) for x in (state.get("processed_ids") or []) if x}
    html_only = bool(cfg.get("html_only", True))
    job_delay_s = float(cfg.get("job_delay_s") or DEFAULT_JOB_DELAY_S)
    skip_cheap = bool(cfg.get("skip_cheap_pass"))
    nordvpn_serp = bool(cfg.get("nordvpn_serp"))
    rotator: nordvpn_rotate.CountryRotator | None = None
    if nordvpn_serp and nordvpn_rotate.rotation_mode() == "cli_rotate":
        rotator = nordvpn_rotate.CountryRotator(
            start_index=int(state.get("vpn_rotation_idx") or 0),
        )

    def _persist_state() -> None:
        save_state(STATE_FILE, state)

    with locked_jobs_for_read() as data:
        jobs = list(data.get("jobs") or [])
        remaining_before = count_unresolved(jobs)
        batch = select_unresolved_deleted_for_reresolve(
            jobs,
            limit=batch_size,
            include_linkedin=True,
            skip_ids=skip_ids or None,
        )

    if not batch:
        return None

    batch_num = int(state.get("batch_num") or 0) + 1
    batch_ids = [str(j.get("id") or "") for j in batch if j.get("id")]

    per_job: list[dict] = []
    restored_ids: list[str] = []
    backend_hits: Counter[str] = Counter()
    method_hits: Counter[str] = Counter()
    failure_reasons: Counter[str] = Counter()
    lock_errors: list[str] = []

    for i, job in enumerate(batch):
        if i and job_delay_s > 0:
            time.sleep(job_delay_s)
        row = resolve_one_deleted(
            job,
            jobs,
            write=write,
            html_only=html_only,
            skip_cheap=skip_cheap,
            job_delay_s=job_delay_s,
            nordvpn_serp=nordvpn_serp,
            state=state,
            rotator=rotator,
            on_state_change=_persist_state,
        )
        per_job.append(row)
        if row.get("restored"):
            restored_ids.append(str(row.get("id") or ""))
            method_hits[str(row.get("method") or "unknown")] += 1
            if row.get("backend"):
                backend_hits[str(row["backend"])] += 1
        else:
            failure_reasons[str(row.get("reason") or "unknown")] += 1
        err = row.get("error")
        if err and "write_error" in str(err):
            lock_errors.append(str(err))

    with locked_jobs_for_read() as data:
        remaining_after = count_unresolved(data.get("jobs") or [])

    report = {
        "batch_num": batch_num,
        "at": now_iso(),
        "considered": len(batch),
        "restored": len(restored_ids),
        "restored_ids": restored_ids,
        "restored_by_method": dict(method_hits),
        "restored_by_backend": dict(backend_hits),
        "failure_reasons": dict(failure_reasons.most_common(12)),
        "remaining_before": remaining_before,
        "remaining_after": remaining_after,
        "dry_run": not write,
        "config": {
            "html_only": html_only,
            "job_delay_s": job_delay_s,
            "skip_cheap_pass": skip_cheap,
            "nordvpn_serp": nordvpn_serp,
            "cse_quota_exhausted": bool(_CSE_QUOTA_EXHAUSTED),
            "backend_order": _backend_order(
                html_only=html_only,
                nordvpn_serp=nordvpn_serp,
                state=state,
            ),
            "google_in_cooldown": serp_batch_smart.google_in_cooldown(state),
            "last_vpn_country": state.get("last_vpn_country"),
        },
        "lock_errors": lock_errors[:5] or None,
        "per_job": per_job,
    }

    batch_path = LOGS / f"batch_reresolve_serp_batch{batch_num}.json"
    batch_path.parent.mkdir(parents=True, exist_ok=True)
    batch_path.write_text(json.dumps(report, indent=2, sort_keys=True))

    state["batch_num"] = batch_num
    state["processed_ids"] = sorted(skip_ids | set(batch_ids))
    state.setdefault("reports", []).append(
        {
            "batch_num": batch_num,
            "considered": len(batch),
            "restored": len(restored_ids),
            "restored_by_method": dict(method_hits),
            "restored_by_backend": dict(backend_hits),
            "remaining_after": remaining_after,
        }
    )
    save_state(STATE_FILE, state)

    top_fail = failure_reasons.most_common(3)
    fail_str = ", ".join(f"{k}={v}" for k, v in top_fail) if top_fail else "none"
    backend_str = ", ".join(f"{k}={v}" for k, v in backend_hits.most_common(4)) or "none"
    tiny = (
        f"batch {batch_num}: {len(restored_ids)}/{len(batch)} restored "
        f"remaining={remaining_after} backends=[{backend_str}] "
        f"fail_top=[{fail_str}]"
    )
    if lock_errors:
        tiny += f" | lock_warn={len(lock_errors)}"
    print(tiny, flush=True)
    return report


def run_all(
    *,
    write: bool,
    batch_size: int,
    max_batches: int | None,
    reset_state: bool,
    html_only: bool,
    job_delay_s: float,
    nordvpn_serp: bool = False,
) -> dict:
    if reset_state and STATE_FILE.is_file():
        STATE_FILE.unlink()

    state = load_state(STATE_FILE)
    state.setdefault("config", {})
    state["config"]["html_only"] = html_only
    state["config"]["job_delay_s"] = job_delay_s
    state["config"]["nordvpn_serp"] = bool(nordvpn_serp)

    total_restored = 0
    batches_run = 0

    with locked_jobs_for_read() as data:
        start_remaining = count_unresolved(data.get("jobs") or [])

    backends = _backend_order(
        html_only=html_only,
        nordvpn_serp=nordvpn_serp,
        state=state,
    )
    vpn_note = ""
    if nordvpn_serp:
        mode = nordvpn_rotate.rotation_mode()
        vpn_note = f" | nordvpn_mode={mode}"
        if mode == "cli_rotate":
            vpn_note += f" sudo_cached={nordvpn_rotate.sudo_cached()}"
            vpn_note += f" countries={','.join(nordvpn_rotate.parse_countries())}"
        elif mode == "manual_skip":
            vpn_note += " (CLI rotation off — use NordVPN.app VPN before batch)"
        elif mode == "unavailable":
            vpn_note += " (CLI missing — Google backends only if keys exist)"
        if serp_batch_smart.google_in_cooldown(state):
            vpn_note += f" | google_cooldown_until={state.get('google_cooldown_until')}"
    print(
        f"start unresolved deleted: {start_remaining} | backends: {', '.join(backends)} "
        f"| cse_exhausted={_CSE_QUOTA_EXHAUSTED} | delay={job_delay_s}s{vpn_note}",
        flush=True,
    )

    while True:
        if max_batches is not None and batches_run >= max_batches:
            break
        report = run_one_batch(state, write=write, batch_size=batch_size)
        if report is None:
            with locked_jobs_for_read() as data:
                remaining = count_unresolved(data.get("jobs") or [])
            state = load_state(STATE_FILE)
            if remaining > 0 and not state.get("retry_pass_done") and state.get("processed_ids"):
                state["retry_pass_done"] = True
                state["processed_ids"] = []
                save_state(STATE_FILE, state)
                print(f"retry pass: {remaining} remaining (cleared processed_ids)", flush=True)
                continue
            break
        batches_run += 1
        total_restored += int(report.get("restored") or 0)
        state = load_state(STATE_FILE)

    with locked_jobs_for_read() as data:
        final_remaining = count_unresolved(data.get("jobs") or [])

    final = {
        "batches_run": batches_run,
        "total_restored": total_restored,
        "start_remaining": start_remaining,
        "final_remaining": final_remaining,
        "state_file": str(STATE_FILE),
        "cse_quota_exhausted": bool(_CSE_QUOTA_EXHAUSTED),
    }
    final_path = LOGS / "batch_reresolve_serp_final.json"
    final_path.parent.mkdir(parents=True, exist_ok=True)
    final_path.write_text(json.dumps(final, indent=2, sort_keys=True))
    print(
        f"done: batches={batches_run} restored={total_restored} remaining={final_remaining}",
        flush=True,
    )
    return final


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true", help="Persist restores to jobs.json")
    ap.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    ap.add_argument("--max-batches", type=int, default=None)
    ap.add_argument("--reset-state", action="store_true", help="Clear session state")
    ap.add_argument(
        "--allow-cse",
        action="store_true",
        help="Allow Google CSE / Brave API / JSearch when configured (default: HTML only)",
    )
    ap.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_JOB_DELAY_S,
        help=f"Seconds between sequential jobs (default {DEFAULT_JOB_DELAY_S})",
    )
    ap.add_argument(
        "--skip-cheap-pass",
        action="store_true",
        help="Skip existing/sibling cheap pass; go straight to resolve_job",
    )
    ap.add_argument(
        "--nordvpn",
        action="store_true",
        help=(
            "Opt-in NordVPN + Google smart rotation (also NORDVPN_SERP=1). "
            "Manual batch only — never discovery default."
        ),
    )
    args = ap.parse_args()
    run_all(
        write=bool(args.write),
        batch_size=max(1, int(args.batch_size)),
        max_batches=args.max_batches,
        reset_state=bool(args.reset_state),
        html_only=not bool(args.allow_cse),
        job_delay_s=max(0.0, float(args.delay)),
        nordvpn_serp=nordvpn_serp_enabled(flag=bool(args.nordvpn)),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
