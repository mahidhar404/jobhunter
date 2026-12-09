#!/usr/bin/env python3
"""Soft-delete Open rows that share one specific apply URL and company+title.

Keeps one winner (applied row, else longer JD, else earlier created_at).
Does not block the shared URL. Different apply URLs stay, including SAP
country variants. Default is dry-run.

Usage:
  .venv/bin/python3 scripts/collapse_same_apply_dupes.py
  .venv/bin/python3 scripts/collapse_same_apply_dupes.py --apply
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dedup_jobs import (  # noqa: E402
    apply_dup_key,
    apply_dup_winner,
    fold_apply_dup_urls,
    mark_loser_merged,
)
from jobs_db import sqlite_readonly_uri, upsert_jobs_batch  # noqa: E402

DB = ROOT / "data" / "jobs.db"
OPEN_SQL = (
    "discovered",
    "active",
    "open",
    "new",
    "pending",
    "applied",
)


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(sqlite_readonly_uri(DB), uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _load_open() -> list[dict]:
    conn = _connect()
    marks = ",".join("?" * len(OPEN_SQL))
    try:
        rows = conn.execute(
            f"""
            SELECT id, company, title, location, apply_url, status, created_at,
                   length(coalesce(json_extract(payload_json, '$.job_description'), '')) AS jd_len
            FROM jobs
            WHERE lower(COALESCE(status, '')) IN ({marks})
            """,
            OPEN_SQL,
        ).fetchall()
    finally:
        conn.close()
    out = []
    for row in rows:
        out.append(
            {
                "id": row["id"],
                "company": row["company"],
                "title": row["title"],
                "location": row["location"],
                "apply_url": row["apply_url"],
                "status": row["status"],
                "created_at": row["created_at"],
                "_jd_len": row["jd_len"] or 0,
            }
        )
    return out


def _load_payloads(ids: list[str]) -> dict[str, dict]:
    conn = _connect()
    found: dict[str, dict] = {}
    try:
        for i in range(0, len(ids), 200):
            chunk = ids[i : i + 200]
            marks = ",".join("?" * len(chunk))
            for (raw,) in conn.execute(
                f"SELECT payload_json FROM jobs WHERE id IN ({marks})",
                chunk,
            ):
                job = json.loads(raw)
                if isinstance(job, dict) and job.get("id"):
                    found[str(job["id"])] = job
    finally:
        conn.close()
    return found


def _sap_same_location_note(rows: list[dict]) -> None:
    """Report SAP repeated titles. Different apply URLs are not collapsed."""
    sap = [
        row
        for row in rows
        if str(row.get("company") or "") == "SAP IT Business Systeme"
        and str(row.get("status") or "").lower() == "discovered"
    ]
    by_title: dict[str, list[dict]] = defaultdict(list)
    for row in sap:
        by_title[str(row.get("title") or "")].append(row)
    print(f"sap_discovered={len(sap)}")
    same_loc_ids: list[str] = []
    for title, group in sorted(by_title.items(), key=lambda kv: -len(kv[1])):
        if len(group) < 2:
            continue
        urls = {row.get("apply_url") or "" for row in group}
        locs = {row.get("location") or "" for row in group}
        print(
            f"sap_title n={len(group)} urls={len(urls)} locs={len(locs)}\t{title[:70]}"
        )
        if len(locs) == 1 and len(urls) > 1:
            same_loc_ids.extend(str(row["id"]) for row in group)
    if not same_loc_ids:
        return
    payloads = _load_payloads(same_loc_ids)
    by_title_full: dict[str, list[dict]] = defaultdict(list)
    for job in payloads.values():
        by_title_full[str(job.get("title") or "")].append(job)
    for title, group in by_title_full.items():
        hashes = {_jd_hash(str(job.get("job_description") or "")) for job in group}
        print(
            f"sap_same_loc_jd title={title[:60]} rows={len(group)} "
            f"jd_hashes={len(hashes)} identical={len(hashes) == 1}"
        )


def _jd_hash(text: str) -> str:
    squashed = " ".join((text or "").split()).lower()
    return hashlib.sha256(squashed.encode("utf-8", errors="replace")).hexdigest()[:12]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    rows = _load_open()
    groups: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for row in rows:
        key = apply_dup_key(row)
        if key:
            groups[key].append(row)
    dups = {key: group for key, group in groups.items() if len(group) > 1}
    protected_only = 0
    loser_ids: list[str] = []
    winner_ids: list[str] = []
    for group in dups.values():
        winner = apply_dup_winner(group)
        losers = [
            item
            for item in group
            if item["id"] != winner["id"]
            and str(item.get("status") or "").lower() != "applied"
        ]
        if not losers:
            protected_only += 1
            continue
        winner_ids.append(str(winner["id"]))
        loser_ids.extend(str(item["id"]) for item in losers)
    extra = len(loser_ids)
    mode = "apply" if args.apply else "dry-run"
    print(f"mode={mode}")
    print(f"open_rows={len(rows)}")
    print(f"apply_dup_groups={len(dups)} extras={extra} protected_only_groups={protected_only}")
    shown = 0
    for group in sorted(dups.values(), key=len, reverse=True):
        if shown >= 8:
            break
        winner = apply_dup_winner(group)
        print(
            f"n={len(group)} winner={winner['id'][:24]} status={winner.get('status')}\t"
            f"{(group[0].get('company') or '')[:28]} | {(group[0].get('title') or '')[:46]}"
        )
        shown += 1
    _sap_same_location_note(rows)
    if not args.apply:
        return 0
    payloads = _load_payloads(list(dict.fromkeys(winner_ids + loser_ids)))
    changed: list[dict] = []
    merged = 0
    seen_winners: set[str] = set()
    for group in dups.values():
        winner_stub = apply_dup_winner(group)
        winner = payloads.get(str(winner_stub["id"]))
        if not isinstance(winner, dict):
            continue
        winner_status = str(winner.get("status") or "").lower()
        touched = False
        for item in group:
            if item["id"] == winner.get("id"):
                continue
            loser = payloads.get(str(item["id"]))
            if not isinstance(loser, dict):
                continue
            if str(loser.get("status") or "").lower() == "applied":
                continue
            if winner_status != "applied":
                fold_apply_dup_urls(winner, loser)
            mark_loser_merged(
                loser, winner, why="apply_url", deleted_reason="duplicate"
            )
            changed.append(loser)
            merged += 1
            touched = True
        if touched and winner_status != "applied" and winner.get("id") not in seen_winners:
            changed.append(winner)
            seen_winners.add(str(winner.get("id")))
    written = upsert_jobs_batch(changed) if changed else 0
    print(f"merged={merged} upserted={written}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
