#!/usr/bin/env python3
"""Snapshot Adzuna poll before/after metrics (no secrets)."""
from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
OUT = LOGS / "adzuna_before_after_20260914.json"


def _adzuna_us_slice(state: dict) -> dict:
    rec = (state.get("sources") or {}).get("adzuna_us") or {}
    return {
        k: rec.get(k)
        for k in (
            "last_checked_at",
            "interval_s",
            "outcome",
            "consecutive_failed",
            "circuit_open_until",
            "runs",
        )
    }


def snapshot(tag: str) -> dict:
    state = json.loads((LOGS / "continuous_poll_state.json").read_text(encoding="utf-8"))
    enabled = json.loads((LOGS / "continuous_poll_enabled.json").read_text(encoding="utf-8"))
    gate_raw = {}
    gate_path = LOGS / "adzuna_us_fetch_gate.json"
    if gate_path.is_file():
        gate_raw = json.loads(gate_path.read_text(encoding="utf-8"))
    reason = str(gate_raw.get("circuit_reason") or "")
    listing_path = ROOT / "listings" / "poll" / f"{datetime.now().date().isoformat()}-adzuna-us-poll.json"
    listing = []
    if listing_path.is_file():
        listing = json.loads(listing_path.read_text(encoding="utf-8"))
    terms: list[str] = []
    quota = LOGS / "poll_quota.jsonl"
    if quota.is_file():
        today = datetime.now(timezone.utc).date().isoformat()
        for line in quota.read_text(encoding="utf-8", errors="replace").splitlines():
            if "adzuna" not in line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("provider") != "adzuna":
                continue
            if str(row.get("ts") or "").startswith(today):
                terms.append(str(row.get("term") or "unknown"))
    return {
        "tag": tag,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "poll_enabled": bool(enabled.get("enabled")),
        "adzuna_term_idx": state.get("adzuna_term_idx"),
        "adzuna_us": _adzuna_us_slice(state),
        "gate": {
            "claimed_at": gate_raw.get("claimed_at"),
            "min_gap_s": gate_raw.get("min_gap_s"),
            "circuit_open_until": gate_raw.get("circuit_open_until"),
            "reason_has_raw_app_key": (
                "app_key=" in reason and "REDACTED" not in reason.upper()
            ),
        },
        "listing_n": len(listing),
        "listing_terms": dict(Counter(r.get("search_term") for r in listing)),
        "calls_today": len(terms),
        "calls_today_by_term": dict(Counter(terms)),
        "unique_terms_today": len(set(terms)),
    }


def main() -> int:
    tag = (sys.argv[1] if len(sys.argv) > 1 else "before").strip() or "before"
    snap = snapshot(tag)
    prev = {}
    if OUT.is_file():
        try:
            prev = json.loads(OUT.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            prev = {}
    prev[tag] = snap
    prev["updated_at"] = datetime.now(timezone.utc).isoformat()
    OUT.write_text(json.dumps(prev, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(snap, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
