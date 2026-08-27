#!/usr/bin/env python3
"""Thin CLI for COLD sharded ATS board fetches (wraps scrape_ats.py).

Sets JOBHUNTER_ATS_FETCH_MODE=full and forwards shard/tier1/platform options.

Usage:
  .venv/bin/python3 scripts/ats_cold_shard_fetch.py --shard 0/5 --tier1-only
  .venv/bin/python3 scripts/ats_cold_shard_fetch.py --shard 2/5 --platforms greenhouse lever
  JOBHUNTER_ATS_COLD_SHARD=1/5 .venv/bin/python3 scripts/ats_cold_shard_fetch.py --tier1-only

Requires --shard i/N or JOBHUNTER_ATS_COLD_SHARD=i/N in the environment.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import scrape_ats as sa  # noqa: E402


def _parse_shard(raw: str) -> tuple[int, int]:
    if "/" not in raw:
        raise argparse.ArgumentTypeError("shard must be i/N (e.g. 0/5)")
    left, right = raw.split("/", 1)
    try:
        i = int(left.strip())
        n = int(right.strip())
    except ValueError as exc:
        raise argparse.ArgumentTypeError("shard indices must be integers") from exc
    if n <= 0 or i < 0 or i >= n:
        raise argparse.ArgumentTypeError(f"shard must satisfy 0 <= i < N (got {i}/{n})")
    return i, n


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="COLD sharded ATS fetch (full registry, optional tier1-only).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--shard",
        type=_parse_shard,
        default=None,
        help="Shard index/count i/N (or set JOBHUNTER_ATS_COLD_SHARD)",
    )
    parser.add_argument(
        "--tier1-only",
        action="store_true",
        help="Fetch only slugs listed in logs/ats_cold_tier1.json",
    )
    parser.add_argument(
        "--platforms",
        nargs="+",
        choices=sorted(sa.SLUG_PATTERNS),
        default=None,
        help="Subset of ATS platforms (default: all)",
    )
    parser.add_argument("--out", default=None, help="Output listings JSON path")
    parser.add_argument("--no-guess", action="store_true", help="Skip speculative slug probes")
    parser.add_argument(
        "--seed-from",
        nargs="*",
        default=None,
        help="Listings files to scan for new slugs (default: listings/*.json)",
    )
    parser.add_argument(
        "--skip-urls",
        default=None,
        help="JSON file of URL keys to skip (jobs.json / blocked)",
    )
    args, extra = parser.parse_known_args(argv)

    shard = args.shard
    if shard is None:
        env_shard = (os.environ.get("JOBHUNTER_ATS_COLD_SHARD") or "").strip()
        if env_shard:
            shard = _parse_shard(env_shard)
    if shard is None:
        parser.error("requires --shard i/N or JOBHUNTER_ATS_COLD_SHARD=i/N")

    i, n = shard
    os.environ["JOBHUNTER_ATS_FETCH_MODE"] = "full"
    os.environ["JOBHUNTER_ATS_COLD_SHARD"] = f"{i}/{n}"
    if args.tier1_only:
        os.environ["JOBHUNTER_ATS_COLD_TIER1_ONLY"] = "1"
    else:
        os.environ.pop("JOBHUNTER_ATS_COLD_TIER1_ONLY", None)

    forward = []
    if args.out:
        forward.extend(["--out", args.out])
    if args.seed_from is not None:
        forward.extend(["--seed-from", *args.seed_from])
    if args.no_guess:
        forward.append("--no-guess")
    if args.platforms:
        forward.extend(["--platforms", *args.platforms])
    if args.skip_urls:
        forward.extend(["--skip-urls", args.skip_urls])
    forward.extend(extra)

    print(
        f"[ats_cold_shard_fetch] COLD full fetch shard {i}/{n}"
        + (" tier1-only" if args.tier1_only else ""),
        flush=True,
    )
    sys.argv = ["scrape_ats.py", *forward]
    sa.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
