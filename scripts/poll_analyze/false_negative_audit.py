#!/usr/bin/env python3
"""Audit potential false negatives: jobs.db created_at vs board.last_change_at."""
from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "poll_analyze"))

from poll_analyze import jobs_db_path, load_metrics, print_json  # noqa: E402


def _parse_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    text = str(ts).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _latest_board_by_unit(metrics: list[dict]) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    for row in metrics:
        if row.get("type") != "board":
            continue
        uid = str(row.get("unit_id") or "")
        if not uid:
            continue
        ts = _parse_ts(row.get("ts"))
        prev = latest.get(uid)
        prev_ts = _parse_ts(prev.get("ts")) if prev else None
        if prev is None or (ts and prev_ts and ts > prev_ts):
            latest[uid] = row
    return latest


def _recent_jobs(db_path: Path, since_iso: str | None, limit: int = 500) -> list[dict]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        if since_iso:
            cur = conn.execute(
                "SELECT id, source, created_at, company, title, apply_url "
                "FROM jobs WHERE created_at >= ? ORDER BY created_at DESC LIMIT ?",
                (since_iso, limit),
            )
        else:
            cur = conn.execute(
                "SELECT id, source, created_at, company, title, apply_url "
                "FROM jobs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            )
        return [dict(r) for r in cur]
    finally:
        conn.close()


def main() -> int:
    metrics = load_metrics()
    boards = _latest_board_by_unit(metrics)

    first_ts = None
    for row in metrics:
        ts = row.get("ts")
        if ts:
            first_ts = str(ts) if first_ts is None else min(first_ts, str(ts))

    db_path = jobs_db_path()
    if not db_path:
        print_json({"error": "jobs.db not found", "candidates_checked": True})
        return 1

    jobs = _recent_jobs(db_path, first_ts)
    suspects: list[dict] = []

    for job in jobs:
        created = _parse_ts(job.get("created_at"))
        if not created:
            continue
        source = str(job.get("source") or "")
        for uid, board in boards.items():
            if board.get("outcome") != "unchanged":
                continue
            plat = str(board.get("platform") or "")
            if plat and source and plat not in source and source not in plat:
                continue
            last_change = _parse_ts(board.get("last_change_at"))
            board_ts = _parse_ts(board.get("ts"))
            ref = last_change or board_ts
            if ref and created > ref:
                suspects.append({
                    "job_id": job.get("id"),
                    "source": source,
                    "created_at": job.get("created_at"),
                    "unit_id": uid,
                    "board_outcome": board.get("outcome"),
                    "board_last_change_at": board.get("last_change_at"),
                    "board_ts": board.get("ts"),
                    "lag_seconds": round((created - ref).total_seconds(), 1),
                })
                break

    out = {
        "jobs_db": str(db_path),
        "board_units_tracked": len(boards),
        "jobs_scanned": len(jobs),
        "suspect_false_negatives": suspects,
        "suspect_count": len(suspects),
        "note": (
            "Suspects = job created_at after board last_change_at while outcome=unchanged. "
            "Review manually — may include attribution mismatch."
        ),
    }
    print_json(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
