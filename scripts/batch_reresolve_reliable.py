#!/usr/bin/env python3
"""Batch re-resolve pruned unresolved_apply_url jobs via reliable-only paths.

Phase A: LinkedIn HTTP (resolve_linkedin_http_many) for LinkedIn rows in batch.
Phase B: sibling + ATS board + unwrap (reresolve_unresolved_deleted reliable_only).

State: logs/batch_reresolve_reliable_state.json
Per-batch: logs/batch_reresolve_reliable_batch{N}.json

Usage:
  .venv/bin/python3 scripts/batch_reresolve_reliable.py --write
  .venv/bin/python3 scripts/batch_reresolve_reliable.py --write --batch-size 20
  .venv/bin/python3 scripts/batch_reresolve_reliable.py --write --reset-state
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from resolve_apply_urls import (  # noqa: E402
    UNRESOLVED_APPLY_URL_REASON,
    locked_jobs_for_read,
    locked_jobs_for_write,
    reresolve_unresolved_deleted,
    restore_unresolved_deleted_job,
    select_unresolved_deleted_for_reresolve,
    success_apply_resolve_reason,
)
from linkedin_resolve_apply import (  # noqa: E402
    job_linkedin_url,
    resolve_linkedin_http_many,
)

LOGS = ROOT / "logs"
STATE_FILE = LOGS / "batch_reresolve_reliable_state.json"
DEFAULT_BATCH_SIZE = 20
DEFAULT_WORKERS = 4
DEFAULT_LI_CONCURRENCY = 20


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


def is_linkedin_job(job: dict) -> bool:
    if not isinstance(job, dict):
        return False
    try:
        return bool(job_linkedin_url(job))
    except Exception:
        blob = " ".join(
            str(job.get(k) or "") for k in ("source", "apply_url", "job_url", "source_url")
        ).lower()
        return "linkedin.com" in blob or str(job.get("source") or "").lower() == "linkedin"


def select_batch(
    jobs: list,
    *,
    limit: int,
    skip_ids: set[str],
    linkedin_first: bool = True,
    linkedin_priority_fill: bool = False,
) -> list[dict]:
    """Pick up to ``limit`` unresolved deleted jobs.

    When ``linkedin_priority_fill`` is set, fill the batch with LinkedIn rows
    first (newest deleted_at), then top-up from the default aggregator ranking.
    """
    if linkedin_priority_fill:
        pool = select_unresolved_deleted_for_reresolve(
            jobs, limit=None, include_linkedin=True, skip_ids=skip_ids or None,
        )
        li = [j for j in pool if is_linkedin_job(j)]
        non = [j for j in pool if j not in li]
        if linkedin_first:
            picked = li[:limit]
            if len(picked) < limit:
                picked.extend(non[: max(0, limit - len(picked))])
            return picked
        return (li + non)[:limit]

    picked = select_unresolved_deleted_for_reresolve(
        jobs, limit=limit, include_linkedin=True, skip_ids=skip_ids or None,
    )
    if not linkedin_first or len(picked) <= 1:
        return picked
    li = [j for j in picked if is_linkedin_job(j)]
    non = [j for j in picked if j not in li]
    return li + non


def load_state(path: Path) -> dict:
    if not path.is_file():
        return {
            "batch_num": 0,
            "processed_ids": [],
            "reports": [],
            "config": {
                "workers": DEFAULT_WORKERS,
                "linkedin_concurrency": DEFAULT_LI_CONCURRENCY,
                "skip_linkedin_http": False,
                "linkedin_first": True,
            },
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
            "workers": DEFAULT_WORKERS,
            "linkedin_concurrency": DEFAULT_LI_CONCURRENCY,
            "skip_linkedin_http": False,
            "linkedin_first": True,
            "linkedin_priority_fill": False,
        },
    )
    return data


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = now_iso()
    path.write_text(json.dumps(state, indent=2, sort_keys=True))


def phase_a_linkedin_http(
    jobs: list[dict],
    *,
    write: bool,
    concurrency: int,
    skip: bool = False,
) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "considered": 0,
        "restored": 0,
        "restored_ids": [],
        "failures": [],
        "reason_histogram": {},
        "skipped": bool(skip),
        "not_logged_in": False,
    }
    if skip or not jobs:
        return summary

    pairs: list[tuple[str, str]] = []
    for job in jobs:
        jid = str(job.get("id") or "")
        url = job_linkedin_url(job)
        if jid and url:
            pairs.append((jid, url))
    summary["considered"] = len(pairs)
    if not pairs:
        return summary

    try:
        results = resolve_linkedin_http_many(pairs, concurrency=concurrency)
    except Exception as e:
        summary["error"] = str(e)[:200]
        for jid, _u in pairs:
            summary["failures"].append({"id": jid, "reason": "exception", "message": str(e)[:120]})
        summary["reason_histogram"] = Counter(f["reason"] for f in summary["failures"])
        return summary

    by_id = {str(r.get("id") or ""): r for r in (results or []) if isinstance(r, dict)}
    reasons: Counter[str] = Counter()

    for jid, _u in pairs:
        result = by_id.get(jid) or {
            "confidence": "low",
            "url": None,
            "reason": "missing",
            "method": "linkedin_http",
        }
        conf = str(result.get("confidence") or "low")
        reason = str(result.get("reason") or "unknown")
        reasons[reason] += 1
        if reason == "not_logged_in":
            summary["not_logged_in"] = True

        if conf == "high" and result.get("url"):
            url = str(result.get("url") or "").strip()
            resolve_reason = success_apply_resolve_reason(result)
            if not write:
                summary["restored"] += 1
                summary["restored_ids"].append(jid)
                continue
            unblocked = None
            try:
                with locked_jobs_for_write() as data:
                    live = next(
                        (j for j in data.get("jobs") or [] if str(j.get("id") or "") == jid),
                        None,
                    )
                    if live is None:
                        summary["failures"].append({"id": jid, "reason": "job_missing"})
                        continue
                    if restore_unresolved_deleted_job(
                        live,
                        apply_url=url,
                        resolve_reason=resolve_reason,
                        resolve_method="linkedin_http",
                    ):
                        live["apply_resolve_search_attempted"] = True
                        unblocked = dict(live)
                    else:
                        summary["failures"].append({"id": jid, "reason": "restore_rejected"})
                        continue
            except Exception as e:
                summary["failures"].append({"id": jid, "reason": "write_error", "message": str(e)[:120]})
                continue
            if unblocked is not None:
                try:
                    from blocked_urls import unblock_job

                    unblock_job(unblocked)
                except Exception:
                    pass
                summary["restored"] += 1
                summary["restored_ids"].append(jid)
        else:
            summary["failures"].append(
                {"id": jid, "reason": reason, "confidence": conf, "method": "linkedin_http"}
            )

    summary["reason_histogram"] = dict(reasons)
    return summary


def analyze_failures(
    batch: list[dict],
    phase_a: dict,
    phase_b: dict,
    jobs_by_id: dict[str, dict],
    restored_ids: set[str],
) -> dict[str, Any]:
    still = [j for j in batch if str(j.get("id") or "") not in restored_ids]
    reason_hist: Counter[str] = Counter()
    linkedin_still = 0
    easy_apply = 0
    http_error = 0
    board_miss = 0

    for job in still:
        jid = str(job.get("id") or "")
        live = jobs_by_id.get(jid) or job
        r = str(live.get("apply_resolve_reason") or "unknown").strip().lower() or "unknown"
        reason_hist[r] += 1
        if is_linkedin_job(live):
            linkedin_still += 1
        if r == "easy_apply":
            easy_apply += 1
        elif r == "http_error":
            http_error += 1
        elif r in ("no_ats_host", "ats_board_api", "unfetchable_ats", "board_miss"):
            board_miss += 1

    li_fail = Counter(
        str(f.get("reason") or "unknown")
        for f in (phase_a.get("failures") or [])
    )

    return {
        "still_in_batch": len(still),
        "apply_resolve_reason": dict(reason_hist.most_common(12)),
        "linkedin_still": linkedin_still,
        "non_linkedin_still": len(still) - linkedin_still,
        "easy_apply": easy_apply,
        "http_error": http_error,
        "board_miss": board_miss,
        "linkedin_http_failures": dict(li_fail.most_common(8)),
        "phase_b_still_unresolved": int(phase_b.get("still_unresolved") or 0),
        "phase_b_errors": len(phase_b.get("errors") or []),
    }


def apply_tweak(state: dict, analysis: dict, phase_a: dict) -> tuple[str | None, dict]:
    """Return (one-line tweak description, updated config)."""
    cfg = dict(state.get("config") or {})
    tweak: str | None = None

    if phase_a.get("not_logged_in") and not cfg.get("skip_linkedin_http"):
        cfg["skip_linkedin_http"] = True
        tweak = "skip LinkedIn HTTP (not_logged_in); sibling/board only"

        cfg["linkedin_priority_fill"] = True
        tweak = "LinkedIn-priority batch fill (maximize HTTP phase A hits)"

    workers = int(cfg.get("workers") or DEFAULT_WORKERS)
    prev_restored = 0
    reports = state.get("reports") or []
    if reports:
        prev_restored = int(reports[-1].get("restored") or 0)
    if (
        not tweak
        and analysis.get("phase_b_still_unresolved", 0) >= 15
        and workers < 8
        and prev_restored > 0
    ):
        cfg["workers"] = workers + 2
        tweak = f"bump reliable workers {workers}→{cfg['workers']}"

    li_conc = int(cfg.get("linkedin_concurrency") or DEFAULT_LI_CONCURRENCY)
    li_restored = int(phase_a.get("restored") or 0)
    li_considered = int(phase_a.get("considered") or 0)
    if (
        not tweak
        and not cfg.get("skip_linkedin_http")
        and li_considered >= 8
        and li_restored >= 4
        and li_conc < 32
        and int((analysis.get("linkedin_http_failures") or {}).get("http_error") or 0) < 5
    ):
        cfg["linkedin_concurrency"] = min(32, li_conc + 4)
        tweak = f"bump LinkedIn HTTP concurrency {li_conc}→{cfg['linkedin_concurrency']}"

    http_err_n = int((analysis.get("linkedin_http_failures") or {}).get("http_error") or 0)
    if not tweak and http_err_n >= 10 and li_conc > 8:
        cfg["linkedin_concurrency"] = max(8, li_conc - 8)
        tweak = f"lower LinkedIn HTTP concurrency {li_conc}→{cfg['linkedin_concurrency']} (http_error spike)"

    if not cfg.get("linkedin_first", True):
        cfg["linkedin_first"] = True
        if not tweak:
            tweak = "enable LinkedIn-first batch selection"

    return tweak, cfg


def run_one_batch(state: dict, *, write: bool, batch_size: int) -> dict | None:
    cfg = state.get("config") or {}
    skip_ids = {str(x) for x in (state.get("processed_ids") or []) if x}

    with locked_jobs_for_read() as data:
        jobs = list(data.get("jobs") or [])
        remaining_before = count_unresolved(jobs)
        batch = select_batch(
            jobs,
            limit=batch_size,
            skip_ids=skip_ids,
            linkedin_first=bool(cfg.get("linkedin_first", True)),
            linkedin_priority_fill=bool(cfg.get("linkedin_priority_fill")),
        )
        jobs_by_id = {str(j.get("id") or ""): j for j in jobs if j.get("id")}

    if not batch:
        return None

    batch_num = int(state.get("batch_num") or 0) + 1
    batch_ids = [str(j.get("id") or "") for j in batch if j.get("id")]

    linkedin_batch = [j for j in batch if is_linkedin_job(j)]
    phase_a = phase_a_linkedin_http(
        linkedin_batch,
        write=write,
        concurrency=int(cfg.get("linkedin_concurrency") or DEFAULT_LI_CONCURRENCY),
        skip=bool(cfg.get("skip_linkedin_http")),
    )
    restored_a = set(phase_a.get("restored_ids") or [])
    remainder_ids = {jid for jid in batch_ids if jid not in restored_a}

    empty_b = {
        "considered": 0,
        "restored": 0,
        "still_unresolved": 0,
        "restored_by": {"sibling": 0, "existing": 0, "ats_board_api": 0, "public_search": 0},
        "upgraded": [],
        "errors": [],
    }
    if remainder_ids:
        phase_b = reresolve_unresolved_deleted(
            write=write,
            reliable_only=True,
            include_linkedin=True,
            job_ids=remainder_ids,
            workers=int(cfg.get("workers") or DEFAULT_WORKERS),
            extra_skip_ids=skip_ids,
        )
    else:
        phase_b = empty_b
    restored_b_ids = {
        str(u.get("id") or "")
        for u in (phase_b.get("upgraded") or [])
        if u.get("id")
    }
    all_restored = restored_a | restored_b_ids

    with locked_jobs_for_read() as data:
        remaining_after = count_unresolved(data.get("jobs") or [])

    analysis = analyze_failures(batch, phase_a, phase_b, jobs_by_id, all_restored)
    tweak, new_cfg = apply_tweak(state, analysis, phase_a)

    restored_total = len(all_restored)
    restored_by = {
        "linkedin_http": len(restored_a),
        "sibling": int((phase_b.get("restored_by") or {}).get("sibling") or 0),
        "existing": int((phase_b.get("restored_by") or {}).get("existing") or 0),
        "ats_board_api": int((phase_b.get("restored_by") or {}).get("ats_board_api") or 0),
    }

    report = {
        "batch_num": batch_num,
        "at": now_iso(),
        "considered": len(batch),
        "linkedin_in_batch": len(linkedin_batch),
        "restored": restored_total,
        "restored_by": restored_by,
        "phase_a": {
            "considered": phase_a.get("considered"),
            "restored": phase_a.get("restored"),
            "not_logged_in": phase_a.get("not_logged_in"),
            "skipped": phase_a.get("skipped"),
            "reason_histogram": phase_a.get("reason_histogram"),
        },
        "phase_b": {
            "considered": phase_b.get("considered"),
            "restored": phase_b.get("restored"),
            "still_unresolved": phase_b.get("still_unresolved"),
            "restored_by": phase_b.get("restored_by"),
        },
        "remaining_before": remaining_before,
        "remaining_after": remaining_after,
        "analysis": analysis,
        "tweak_applied": tweak,
        "dry_run": not write,
    }

    batch_path = LOGS / f"batch_reresolve_reliable_batch{batch_num}.json"
    batch_path.parent.mkdir(parents=True, exist_ok=True)
    batch_path.write_text(json.dumps(report, indent=2, sort_keys=True))

    state["batch_num"] = batch_num
    state["processed_ids"] = sorted(skip_ids | set(batch_ids))
    state["config"] = new_cfg
    state.setdefault("reports", []).append(
        {
            "batch_num": batch_num,
            "considered": len(batch),
            "restored": restored_total,
            "restored_by": restored_by,
            "remaining_after": remaining_after,
            "tweak_applied": tweak,
        }
    )
    save_state(STATE_FILE, state)

    tiny = (
        f"batch {batch_num}: {restored_total}/{len(batch)} restored "
        f"(li={restored_by['linkedin_http']} sib={restored_by['sibling']} "
        f"exist={restored_by['existing']} board={restored_by['ats_board_api']}) "
        f"remaining={remaining_after}"
    )
    if tweak:
        tiny += f" | tweak: {tweak}"
    print(tiny, flush=True)
    return report


def run_all(
    *,
    write: bool,
    batch_size: int,
    max_batches: int | None,
    reset_state: bool,
) -> dict:
    if reset_state and STATE_FILE.is_file():
        STATE_FILE.unlink()

    state = load_state(STATE_FILE)
    total_restored = 0
    batches_run = 0

    with locked_jobs_for_read() as data:
        start_remaining = count_unresolved(data.get("jobs") or [])
    print(f"start unresolved deleted: {start_remaining}", flush=True)

    while True:
        if max_batches is not None and batches_run >= max_batches:
            break
        report = run_one_batch(state, write=write, batch_size=batch_size)
        if report is None:
            with locked_jobs_for_read() as data:
                remaining = count_unresolved(data.get("jobs") or [])
            state = load_state(STATE_FILE)
            if (
                remaining > 0
                and not state.get("retry_pass_done")
                and state.get("processed_ids")
            ):
                state["retry_pass_done"] = True
                state["processed_ids"] = []
                cfg = state.get("config") or {}
                cfg["linkedin_concurrency"] = min(
                    int(cfg.get("linkedin_concurrency") or DEFAULT_LI_CONCURRENCY),
                    12,
                )
                cfg["linkedin_priority_fill"] = True
                state["config"] = cfg
                save_state(STATE_FILE, state)
                print(
                    f"retry pass: {remaining} remaining, li_concurrency={cfg['linkedin_concurrency']}",
                    flush=True,
                )
                continue
            break
        batches_run += 1
        total_restored += int(report.get("restored") or 0)
        state = load_state(STATE_FILE)
        if int(report.get("considered") or 0) == 0:
            break

    with locked_jobs_for_read() as data:
        final_remaining = count_unresolved(data.get("jobs") or [])

    final = {
        "batches_run": batches_run,
        "total_restored": total_restored,
        "start_remaining": start_remaining,
        "final_remaining": final_remaining,
        "state_file": str(STATE_FILE),
    }
    print(
        f"done: batches={batches_run} restored={total_restored} "
        f"remaining={final_remaining}",
        flush=True,
    )
    return final


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true", help="Persist restores to jobs.json")
    ap.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    ap.add_argument("--max-batches", type=int, default=None)
    ap.add_argument("--reset-state", action="store_true", help="Clear session state")
    args = ap.parse_args()
    run_all(
        write=bool(args.write),
        batch_size=max(1, int(args.batch_size)),
        max_batches=args.max_batches,
        reset_state=bool(args.reset_state),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
