#!/usr/bin/env python3
"""COLD tier-1 slug schedule for sharded nightly ATS fetches.

Writes ``logs/ats_cold_tier1.json`` from slugscout AI/ML/DS USA CSV when missing.
"""
from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COLD_TIER1_FILE = ROOT / "logs" / "ats_cold_tier1.json"
DEFAULT_SLUGSCOUT_AI_CSV = (
    ROOT / "data" / "ats_slug_imports" / "slugscout" / "ats_slugs_AI_ML_DS_USA.csv"
)
DEFAULT_NOTE = "Scout AI/ML/DS USA tier1 schedule"


def _supported_platforms() -> frozenset[str]:
    import scrape_ats as sa

    return frozenset(sa.SLUG_PATTERNS.keys())


def _normalize_slug(slug: str) -> str:
    return (slug or "").strip().lower().strip("/")


def _normalize_platform(raw: str, supported: frozenset[str]) -> str | None:
    p = (raw or "").strip().lower()
    aliases = {
        "gh": "greenhouse",
        "greenhous": "greenhouse",
        "boards.greenhouse.io": "greenhouse",
        "ashbyhq": "ashby",
        "smartrecruiters.com": "smartrecruiters",
    }
    p = aliases.get(p, p)
    return p if p in supported else None


def slugs_from_slugscout_csv(csv_path: Path) -> dict[str, list[str]]:
    """Parse slugscout CSV into platform → sorted slug lists (supported only)."""
    supported = _supported_platforms()
    buckets: dict[str, set[str]] = {}
    if not csv_path.exists():
        return {}
    text = csv_path.read_text(encoding="utf-8", errors="replace")
    for row in csv.DictReader(text.splitlines()):
        slug = _normalize_slug(row.get("slug") or "")
        plat = _normalize_platform(row.get("platform") or "", supported)
        if not slug or not plat:
            continue
        buckets.setdefault(plat, set()).add(slug)
    return {ats: sorted(slugs) for ats, slugs in sorted(buckets.items())}


def write_cold_tier1(
    slugs: dict[str, list[str]],
    *,
    note: str = DEFAULT_NOTE,
    path: Path = COLD_TIER1_FILE,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "note": note,
        "slugs": {ats: sorted({_normalize_slug(s) for s in rows if s}) for ats, rows in sorted(slugs.items())},
    }
    path.write_text(json.dumps(payload, indent=2) + "\n")
    return path


def ensure_cold_tier1_file(
    *,
    csv_path: Path | None = None,
    path: Path = COLD_TIER1_FILE,
) -> Path:
    """Create tier1 JSON if missing; populate from slugscout CSV when available."""
    if path.exists():
        return path
    src = csv_path or DEFAULT_SLUGSCOUT_AI_CSV
    slugs = slugs_from_slugscout_csv(src) if src.exists() else {}
    write_cold_tier1(slugs, path=path)
    return path
