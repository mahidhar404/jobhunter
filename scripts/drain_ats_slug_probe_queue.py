#!/usr/bin/env python3
"""Drain logs/ats_slug_probe_queue.json — re-probe transient failures gently.

Loads queued (platform, slug) pairs, re-probes live boards:
  - live  → optional --commit into ats_companies.json
  - ghost → drop from queue (permanent miss)
  - transient (429/5xx/timeout) → keep in queue

Default is --dry-run (no registry or queue writes).

Example (do NOT run full LastRound 9k probe in automation):
  # .venv/bin/python3 scripts/import_public_ats_slugs.py \\
  #     --sources lastround --platforms greenhouse lever ashby \\
  #     --probe --workers 6 --max-new 500 --commit

  .venv/bin/python3 scripts/drain_ats_slug_probe_queue.py
  .venv/bin/python3 scripts/drain_ats_slug_probe_queue.py --workers 4 --commit
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
PROBE_QUEUE_FILE = LOGS / "ats_slug_probe_queue.json"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_ats as sa  # noqa: E402

SUPPORTED = frozenset(sa.SLUG_PATTERNS.keys())


def log(msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def _normalize_slug(slug: str) -> str:
    return (slug or "").strip().lower().strip("/")


def probe_one(ats: str, slug: str) -> str:
    """Return live | ghost | transient."""
    try:
        ok = sa.probe_slug(ats, slug)
        return "live" if ok else "ghost"
    except sa.TransientFetchError:
        return "transient"
    except Exception:
        return "transient"


def load_queue() -> list[dict]:
    if not PROBE_QUEUE_FILE.exists():
        return []
    try:
        data = json.loads(PROBE_QUEUE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    pending = data.get("pending") if isinstance(data, dict) else None
    if not isinstance(pending, list):
        return []
    out: list[dict] = []
    for item in pending:
        if not isinstance(item, dict):
            continue
        ats = _normalize_slug(str(item.get("ats") or ""))
        slug = _normalize_slug(str(item.get("slug") or ""))
        if ats in SUPPORTED and slug:
            out.append({**item, "ats": ats, "slug": slug})
    return out


def save_queue(pending: list[dict]) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    PROBE_QUEUE_FILE.write_text(
        json.dumps(
            {
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "pending": pending,
            },
            indent=2,
        )
        + "\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report only; no registry or queue writes (default when --commit omitted)",
    )
    parser.add_argument(
        "--commit",
        action="store_true",
        help="Write live slugs to registry and update probe queue",
    )
    parser.add_argument(
        "--workers", type=int, default=4, help="Probe concurrency (gentle)"
    )
    parser.add_argument(
        "--limit", type=int, default=0, help="Max queue items to process (0=all)"
    )
    args = parser.parse_args()

    if args.commit:
        args.dry_run = False
    elif not args.dry_run:
        args.dry_run = True

    queue = load_queue()
    if not queue:
        log(f"queue empty or missing → {PROBE_QUEUE_FILE}")
        return 0

    to_process = queue[: args.limit] if args.limit and args.limit > 0 else queue
    log(f"re-probing {len(to_process)} of {len(queue)} queued slug(s) workers={args.workers}")

    live: list[tuple[str, str, dict]] = []
    ghosts: list[tuple[str, str]] = []
    transient: list[tuple[str, str, dict]] = []

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(probe_one, item["ats"], item["slug"]): item for item in to_process}
        done = 0
        for fut in as_completed(futs):
            item = futs[fut]
            ats, slug = item["ats"], item["slug"]
            status = fut.result()
            done += 1
            if status == "live":
                live.append((ats, slug, item))
            elif status == "ghost":
                ghosts.append((ats, slug))
            else:
                transient.append((ats, slug, item))
            if done % 25 == 0 or done == len(futs):
                log(
                    f"  progress {done}/{len(futs)} "
                    f"live={len(live)} ghost={len(ghosts)} transient={len(transient)}"
                )
            if done % 20 == 0:
                time.sleep(0.15)

    log(
        f"result: live={len(live)} ghost={len(ghosts)} transient={len(transient)}"
    )

    if args.dry_run:
        log("dry-run: no registry or queue write")
        return 0

    processed_keys = {(item["ats"], item["slug"]) for item in to_process}
    keep_transient = [item for _a, _s, item in transient]
    # Remaining queue = unprocessed tail + still-transient from this batch
    remaining = [item for item in queue if (item["ats"], item["slug"]) not in processed_keys]
    remaining.extend(keep_transient)
    qseen: set[tuple[str, str]] = set()
    qclean: list[dict] = []
    for item in remaining:
        key = (item.get("ats"), item.get("slug"))
        if key in qseen:
            continue
        qseen.add(key)  # type: ignore[arg-type]
        qclean.append(item)
    save_queue(qclean)
    log(f"updated probe queue ({len(qclean)} remaining) → {PROBE_QUEUE_FILE}")

    if not live:
        return 0

    registry = sa.load_registry()
    known = {
        ats: {_normalize_slug(s) for s in (registry.get(ats) or []) if s}
        for ats in SUPPORTED
    }
    added = 0
    for ats, slug, _item in live:
        if slug not in known[ats]:
            registry.setdefault(ats, []).append(slug)
            known[ats].add(slug)
            added += 1
    for ats in SUPPORTED:
        registry[ats] = sorted({_normalize_slug(s) for s in (registry.get(ats) or []) if s})
    sa.save_registry(registry)
    log(f"committed {added} live slug(s) → {sa.REGISTRY_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
