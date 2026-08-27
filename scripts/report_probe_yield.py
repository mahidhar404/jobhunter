#!/usr/bin/env python3
"""Summarize slug import probe outcomes and board relevance yield."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ats_board_activity as activity  # noqa: E402

IMPORT_LOG = ROOT / "logs" / "ats_slug_import_log.json"
DEFAULT_OUT = ROOT / "logs" / "probe_yield_report.json"


def _load_import_log() -> dict:
    if not IMPORT_LOG.exists():
        return {}
    try:
        data = json.loads(IMPORT_LOG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _load_activity() -> dict:
    path = activity.ACTIVITY_FILE
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def build_probe_yield_report() -> dict:
    """Aggregate import log probe counts + per-platform relevance yield."""
    imp = _load_import_log()
    act = _load_activity()

    probe = {
        "live_committed": int(imp.get("committed") or 0),
        "ghosts": int(imp.get("ghosts") or 0),
        "transient": int(imp.get("transient") or 0),
        "candidates": int(imp.get("candidates") or 0),
        "probed": bool(imp.get("probed")),
        "finished_at": imp.get("finished_at"),
    }

    per_platform: dict[str, dict] = {}
    for platform, boards in sorted(act.items()):
        if not isinstance(boards, dict):
            continue
        boards_total = 0
        boards_with_hits = 0
        relevant_sum = 0
        zero_streak_ge3 = 0
        for rec in boards.values():
            if not isinstance(rec, dict):
                continue
            boards_total += 1
            count = int(rec.get("last_relevant_count") or 0)
            relevant_sum += count
            if count > 0:
                boards_with_hits += 1
            if int(rec.get("consecutive_zero_hits") or 0) >= 3:
                zero_streak_ge3 += 1
        yield_pct = (
            round(100.0 * boards_with_hits / boards_total, 1) if boards_total else 0.0
        )
        per_platform[platform] = {
            "boards_tracked": boards_total,
            "boards_with_relevant_hits": boards_with_hits,
            "last_relevant_sum": relevant_sum,
            "yield_pct": yield_pct,
            "cold_skip_candidates": zero_streak_ge3,
        }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "import_log": probe,
        "activity_boards": sum(v.get("boards_tracked", 0) for v in per_platform.values()),
        "per_platform": per_platform,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help=f"Optional JSON output (default: print only; use {DEFAULT_OUT})",
    )
    args = parser.parse_args()

    report = build_probe_yield_report()
    imp = report["import_log"]
    print(
        "probe import: "
        f"live_committed={imp['live_committed']} "
        f"ghost={imp['ghosts']} transient={imp['transient']} "
        f"(probed={imp['probed']})"
    )
    print(f"activity boards tracked: {report['activity_boards']}")
    for plat, row in report["per_platform"].items():
        print(
            f"  {plat}: tracked={row['boards_tracked']} "
            f"with_hits={row['boards_with_relevant_hits']} "
            f"yield={row['yield_pct']}% "
            f"cold_skip={row['cold_skip_candidates']}"
        )

    out = args.json_out if args.json_out is not None else DEFAULT_OUT
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"wrote → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
