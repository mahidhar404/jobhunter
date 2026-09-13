#!/usr/bin/env python3
"""Dry-run tagging precision validation against data/jobs.db.

Read-only. Never writes jobs / stamps. Dummy-safe: uses payload fields only
(no resumes/, no profile PII).

Usage:
  .venv-win/Scripts/python.exe scripts/validate_tagging_precision.py
  .venv-win/Scripts/python.exe scripts/validate_tagging_precision.py --limit 0
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from discovery_filters import (  # noqa: E402
    auto_delete_reason,
    is_clearly_non_us_location,
    is_excluded_title,
    looks_like_c2c,
    looks_like_staffing,
    requires_excessive_experience,
    requires_security_clearance,
    requires_us_citizen_or_greencard,
    stamp_clearance_us_person_tags,
)
from discovery_filters import (  # noqa: E402
    detect_extra_precision_tags,
)

DB = ROOT / "data" / "jobs.db"


def _jd(p: dict) -> str:
    return str(p.get("job_description") or p.get("description") or "")


def _load(statuses: list[str], limit: int) -> list[dict]:
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    out: list[dict] = []
    for st in statuses:
        sql = "SELECT payload_json FROM jobs WHERE status = ?"
        params: list = [st]
        if limit and limit > 0:
            sql += " LIMIT ?"
            params.append(limit)
        for row in con.execute(sql, params):
            try:
                p = json.loads(row["payload_json"] or "{}")
            except json.JSONDecodeError:
                continue
            if isinstance(p, dict):
                p["_status"] = st
                out.append(p)
    con.close()
    return out


def _sample(rows: list, n: int = 5) -> list[str]:
    return rows[:n]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=2500, help="Per-status cap (0=all)")
    ap.add_argument("--examples", type=int, default=8)
    args = ap.parse_args()
    limit = args.limit

    jobs = _load(["discovered", "deleted"], limit)
    open_jobs = [j for j in jobs if j.get("_status") == "discovered"]
    deleted = [j for j in jobs if j.get("_status") == "deleted"]
    print(f"scanned open={len(open_jobs)} deleted={len(deleted)} limit/status={limit}")

    # --- Recompute core tags vs stamps (disagreement = candidate FP/FN) ---
    disagree = defaultdict(list)
    stamp_counts = Counter()
    recomputed_counts = Counter()
    new_tag_hits = defaultdict(list)
    always_on_leftovers = defaultdict(list)
    ALWAYS_ON = (
        "stale_listing",
        "management_track",
        "non_us_location",
        "excessive_yoe",
    )

    precision_fixes = {
        "lead_gen_keep": [],  # was management_track via lead, now keep
        "pca_keep": [],
        "ca_province_non_us": [],  # newly non-US via ON/BC/…
        "canada_country_ca_tail": [],  # "…, Canada, CA" ATS dump
        "staffing_recruiter_drop": [],  # stamp True but recompute False
        "c2c_noise_drop": [],
    }

    for job in jobs:
        title = job.get("title")
        company = job.get("company")
        location = job.get("location")
        url = job.get("apply_url") or job.get("job_url")
        jd = _jd(job)
        job_type = job.get("job_type")
        status = job.get("_status")
        jid = job.get("id")

        tags = stamp_clearance_us_person_tags(
            title=title,
            company=company,
            location=location,
            description=jd,
            url=url,
            job_type=job_type,
        )
        extras = detect_extra_precision_tags(
            title=title, description=jd, location=location, company=company
        )

        for k, v in tags.items():
            if v:
                recomputed_counts[f"{k}={v}"] += 1
            stamped = job.get(k)
            if k == "visa_sponsorship":
                if (stamped or None) != (v or None):
                    disagree[f"visa:{stamped!r}->{v!r}"].append(
                        f"{status}|{jid}|{title}|{company}"
                    )
            else:
                sb = bool(stamped)
                rb = bool(v)
                if sb != rb:
                    direction = "stamp+ recompute-" if sb and not rb else "stamp- recompute+"
                    disagree[f"{k}:{direction}"].append(
                        f"{status}|{jid}|{title}|{str(company)[:40]}"
                    )
            if job.get(k):
                stamp_counts[f"stamp_{k}"] += 1

        for k, v in extras.items():
            if v:
                new_tag_hits[k].append(
                    f"{status}|{jid}|{title}|loc={location}|co={str(company)[:32]}"
                )

        # Precision-fix spotters
        t = str(title or "")
        if re.search(r"\blead[\s\-]*gen", t, re.I) and not is_excluded_title(t):
            precision_fixes["lead_gen_keep"].append(f"{status}|{jid}|{t}")
        if re.search(r"principal\s+component", t, re.I) and not is_excluded_title(t):
            precision_fixes["pca_keep"].append(f"{status}|{jid}|{t}")
        loc = str(location or "")
        if is_clearly_non_us_location(loc) and re.search(
            r",\s*(?:ON|BC|AB|QC|MB|SK|NS|NB|NL|PE)\b", loc, re.I
        ):
            precision_fixes["ca_province_non_us"].append(f"{status}|{jid}|{loc}|{t}")
        if (
            is_clearly_non_us_location(loc)
            and re.search(r"\bcanada\b", loc, re.I)
            and re.search(r",\s*CA\s*$", loc, re.I)
        ):
            precision_fixes["canada_country_ca_tail"].append(
                f"{status}|{jid}|{loc}|{t}"
            )
        if job.get("staffing_agency") and not tags["staffing_agency"]:
            precision_fixes["staffing_recruiter_drop"].append(
                f"{status}|{jid}|{company}|{t}"
            )
        if job.get("c2c") and not tags["c2c"]:
            precision_fixes["c2c_noise_drop"].append(f"{status}|{jid}|{t}")

        # Open jobs wrongly hard-prunable under recompute (potential FP if applied)
        if status == "discovered":
            reason = auto_delete_reason(
                title=title,
                location=location,
                company=company,
                description=jd,
                url=url,
                job_type=job_type,
                date_posted=job.get("date_posted"),
            )
            if reason:
                disagree[f"open_would_prune:{reason}"].append(
                    f"{jid}|{t}|{loc}|{company}"
                )
                if reason in ALWAYS_ON:
                    always_on_leftovers[reason].append(
                        f"{jid}|{t}|{loc}|{company}"
                    )

    print("\n=== Always-on Open leftovers (target 0) ===")
    for reason in ALWAYS_ON:
        rows = always_on_leftovers.get(reason, [])
        verdict = "PASS" if not rows else "FAIL"
        print(f"  {reason}: {len(rows)} [{verdict}]")
        for s in _sample(rows, args.examples):
            print(f"    - {s[:160]}")

    print("\n=== Stamp vs recompute disagreements (top) ===")
    for key, rows in sorted(disagree.items(), key=lambda kv: -len(kv[1]))[:40]:
        print(f"\n{key}: n={len(rows)}")
        for s in _sample(rows, args.examples):
            print(f"  - {s[:160]}")

    print("\n=== Precision-fix effects on this sample ===")
    for key, rows in precision_fixes.items():
        print(f"{key}: n={len(rows)}")
        for s in _sample(rows, min(5, args.examples)):
            print(f"  - {s[:160]}")

    print("\n=== New candidate tags (hit counts + samples) ===")
    for key, rows in sorted(new_tag_hits.items(), key=lambda kv: -len(kv[1])):
        print(f"\n{key}: n={len(rows)}")
        for s in _sample(rows, args.examples):
            print(f"  - {s[:160]}")

    print("\n=== Recomputed positive rates ===")
    for k, n in recomputed_counts.most_common(30):
        print(f"  {k}: {n}")

    # Manual FP heuristics for new tags: open hits that look suspicious
    print("\n=== Heuristic FP review notes (new tags on Open) ===")
    for key in ("phd_required", "relocation_required", "new_grad_or_entry", "internship_title"):
        open_hits = [r for r in new_tag_hits.get(key, []) if r.startswith("discovered|")]
        print(f"{key}: open_hits={len(open_hits)}")
        for s in _sample(open_hits, 5):
            print(f"  - {s[:160]}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
