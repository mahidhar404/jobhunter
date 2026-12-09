#!/usr/bin/env python3
"""Read-only A/B coverage of harvest vs portal Open.

Prints counts only. No titles, companies, URLs, or profile fields.
Does not read logs/, credentials, profile, or web_keys.
Does not write jobs.db.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "dashboard"))

from discovery_sources import (  # noqa: E402
    BROKEN_SOURCE_IDS,
    DISCOVERY_SOURCE_IDS,
    INDIA_ONLY_SOURCE_IDS,
)

DB = ROOT / "data" / "jobs.db"
BLOCKLIST = ROOT / "blocked_urls.json"

# Portal catalog exclusions (dashboard/portal_catalog.py). cancelled is Open
# in the operator queue and excluded from the portal catalog.
EXCLUDED = (
    "deleted",
    "skipped_manual",
    "skipped_duplicate",
    "skipped_contract",
    "skipped_easy_apply",
    "cancelled",
)

# DB source key when the poll id differs.
SOURCE_FOLD = {
    "adzuna_us": "adzuna",
    "adzuna": "adzuna",
    "expresskaam_in": "expresskaam",
    "expresskaam": "expresskaam",
}


def _conn() -> sqlite3.Connection:
    uri = f"file:{DB}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.execute("PRAGMA query_only=ON")
    return conn


def _truthy(val) -> bool:
    if val is None:
        return False
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    return str(val).strip().lower() in ("1", "true", "yes")


def _blank(val) -> bool:
    return not str(val or "").strip()


def _awaiting(payload: dict) -> bool:
    if _truthy(payload.get("linkedin_auto_enrich_pending")) and _blank(
        payload.get("linkedin_auto_enrich_at")
    ):
        return True
    if _truthy(payload.get("adzuna_auto_enrich_pending")) and _blank(
        payload.get("adzuna_auto_enrich_at")
    ):
        return True
    return False


def _portal_stub(status: str, apply_url: str, job_url: str, payload: dict) -> bool:
    if status in EXCLUDED:
        return False
    if not _truthy(payload.get("needs_url")):
        return False
    return _blank(apply_url) and _blank(job_url)


def _region_bucket(raw: str) -> str:
    val = (raw or "").strip().lower()
    if val in ("", "us", "usa", "united states"):
        return "us_or_blank"
    if val in ("india", "in"):
        return "india"
    return "other"


def _blocklist_hits() -> dict[str, int]:
    """Count blocklist URL strings that mention a source token. No URL text out."""
    if not BLOCKLIST.is_file():
        return {}
    try:
        data = json.loads(BLOCKLIST.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    urls = data.get("urls") if isinstance(data, dict) else None
    if not isinstance(urls, list):
        urls = []
    needles = (
        "remotive.com",
        "internshala.com",
        "remoteok.com",
        "himalayas.app",
        "jobicy.com",
        "expresskaam",
        "adzuna.",
        "linkedin.com",
        "myworkdayjobs.com",
    )
    counts = {n: 0 for n in needles}
    for item in urls:
        text = str(item or "").lower()
        for n in needles:
            if n in text:
                counts[n] += 1
    counts["_url_entries"] = len(urls)
    return counts


def _probe_remotive() -> str:
    """Public Remotive feed: raw rows vs title gate. Counts only."""
    try:
        from listing_relevance import is_relevant
    except Exception as e:
        return f"relevance import failed ({type(e).__name__})"
    req = urllib.request.Request(
        "https://remotive.com/api/remote-jobs",
        headers={"User-Agent": "job-hunter-coverage/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as e:
        return f"fetch failed ({type(e).__name__})"
    jobs = body.get("jobs") if isinstance(body, dict) else None
    if not isinstance(jobs, list):
        return "fetch ok but no jobs list"
    raw = len(jobs)
    passed = 0
    for row in jobs:
        if not isinstance(row, dict):
            continue
        if is_relevant(str(row.get("title") or "")):
            passed += 1
    return f"upstream raw={raw} title_gate_pass={passed} db_rows_see_table"


def main() -> int:
    if not DB.is_file():
        print(f"missing {DB}")
        return 1
    cutoff7 = (datetime.now(timezone.utc) - timedelta(days=7)).strftime(
        "%Y-%m-%dT%H:%M:%S"
    )
    cutoff2 = (datetime.now(timezone.utc) - timedelta(days=2)).strftime(
        "%Y-%m-%dT%H:%M:%S"
    )
    conn = _conn()
    rows = conn.execute(
        """
        SELECT source, status, created_at, apply_url, job_url, payload_json
        FROM jobs
        """
    )
    per: dict[str, dict] = {}

    def bucket(source: str) -> dict:
        src = source or "(blank)"
        rec = per.get(src)
        if rec is None:
            rec = {
                "total": 0,
                "discovered": 0,
                "deleted": 0,
                "applied": 0,
                "other_status": 0,
                "portal_eligible": 0,
                "stub_excluded": 0,
                "created_7d": 0,
                "discovered_7d": 0,
                "deleted_7d": 0,
                "deleted_2d": 0,
                "pending_missing_jd": 0,
                "pending_missing_jd_7d": 0,
                "del_reasons": Counter(),
                "del_reasons_7d": Counter(),
                "eligible_region": Counter(),
                "eligible_closed": 0,
                "eligible_unresolved": 0,
                "eligible_empty_jd": 0,
                "last_created": "",
            }
            per[src] = rec
        return rec

    eligible_by_created: list[tuple[str, str]] = []
    status_tot = Counter()
    for source, status, created_at, apply_url, job_url, payload_raw in rows:
        status = str(status or "")
        created_at = str(created_at or "")
        src = str(source or "(blank)")
        rec = bucket(src)
        rec["total"] += 1
        status_tot[status] += 1
        if created_at > rec["last_created"]:
            rec["last_created"] = created_at
        try:
            payload = json.loads(payload_raw or "{}")
        except json.JSONDecodeError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        if status == "discovered":
            rec["discovered"] += 1
        elif status == "deleted":
            rec["deleted"] += 1
        elif status == "applied":
            rec["applied"] += 1
        else:
            rec["other_status"] += 1
        new7 = created_at >= cutoff7
        new2 = created_at >= cutoff2
        if new7:
            rec["created_7d"] += 1
            if status == "discovered":
                rec["discovered_7d"] += 1
            elif status == "deleted":
                rec["deleted_7d"] += 1
        if new2 and status == "deleted":
            rec["deleted_2d"] += 1
        reason = str(payload.get("deleted_reason") or "").strip()
        if status == "deleted" and reason:
            rec["del_reasons"][reason] += 1
            if new7:
                rec["del_reasons_7d"][reason] += 1
        pending_jd = (
            status == "deleted"
            and reason == "missing_jd"
            and _awaiting(payload)
        )
        if pending_jd:
            rec["pending_missing_jd"] += 1
            if new7:
                rec["pending_missing_jd_7d"] += 1
        stub = _portal_stub(status, apply_url or "", job_url or "", payload)
        if stub:
            rec["stub_excluded"] += 1
        eligible = status not in EXCLUDED and not stub
        if eligible:
            rec["portal_eligible"] += 1
            rec["eligible_region"][_region_bucket(str(payload.get("region") or ""))] += 1
            if _truthy(payload.get("closed_posting")):
                rec["eligible_closed"] += 1
            if _truthy(payload.get("unresolved_apply_url")):
                rec["eligible_unresolved"] += 1
            desc = payload.get("job_description") or ""
            if not str(desc).strip():
                rec["eligible_empty_jd"] += 1
            eligible_by_created.append((created_at, src))

    eligible_by_created.sort(reverse=True)
    first80 = Counter(src for _, src in eligible_by_created[:80])

    print("snapshot", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    print("db", DB.name, "rows", sum(status_tot.values()))
    print("status", dict(status_tot))
    print("broken_adapters", sorted(BROKEN_SOURCE_IDS) or "(none)")
    print(
        "india_only_default_off_in_code",
        ",".join(INDIA_ONLY_SOURCE_IDS),
        "(settings file not read)",
    )
    print("source_key_fold", SOURCE_FOLD)
    print("remotive_probe", _probe_remotive())
    print("blocklist_token_counts", _blocklist_hits())
    print()
    header = (
        "source total discovered deleted applied portal_eligible stub "
        "created_7d still_discovered_7d deleted_7d pending_missing_jd "
        "eligible_other_region eligible_closed eligible_unresolved "
        "eligible_empty_jd in_first_80 last_created top_delete_reasons"
    )
    print(header)
    sources = set(per) | set(DISCOVERY_SOURCE_IDS)
    # Show DB key, and catalog ids that fold onto another key, as their own
    # line only when the DB key is absent.
    folded_present = {SOURCE_FOLD.get(s, s) for s in per}
    for src in sorted(sources, key=lambda s: (-per.get(s, {}).get("total", 0), s)):
        if src in SOURCE_FOLD and src not in per and SOURCE_FOLD[src] in folded_present:
            print(
                f"{src} FOLDED_INTO {SOURCE_FOLD[src]} "
                "(no separate DB source key; not a zero-row board)"
            )
            continue
        rec = per.get(src) or bucket(src)
        reasons = ",".join(
            f"{k}:{v}" for k, v in rec["del_reasons"].most_common(4)
        ) or "-"
        reasons7 = ",".join(
            f"{k}:{v}" for k, v in rec["del_reasons_7d"].most_common(4)
        ) or "-"
        other_region = rec["eligible_region"].get("other", 0) + rec[
            "eligible_region"
        ].get("india", 0)
        print(
            f"{src} total={rec['total']} discovered={rec['discovered']} "
            f"deleted={rec['deleted']} applied={rec['applied']} "
            f"portal_eligible={rec['portal_eligible']} stub={rec['stub_excluded']} "
            f"created_7d={rec['created_7d']} still_open_7d={rec['discovered_7d']} "
            f"deleted_7d={rec['deleted_7d']} "
            f"pending_missing_jd={rec['pending_missing_jd']} "
            f"pending_missing_jd_7d={rec['pending_missing_jd_7d']} "
            f"eligible_non_us={other_region} "
            f"eligible_closed={rec['eligible_closed']} "
            f"eligible_unresolved={rec['eligible_unresolved']} "
            f"eligible_empty_jd={rec['eligible_empty_jd']} "
            f"in_first_80={first80.get(src, 0)} "
            f"last_created={rec['last_created'] or '-'} "
            f"delete_all={reasons} delete_7d={reasons7}"
        )
    print()
    print(
        "portal_eligible_total",
        sum(r["portal_eligible"] for r in per.values()),
        "first_80_is_newest_created_at_not_a_source_cap",
    )
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
