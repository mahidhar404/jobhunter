"""Open-queue employer concentration (top employers + Herfindahl), LLM-free.

Uses the same Open definition as ``stats_aggregate`` / the Ops UI: status in
the open bucket, excluding needs_url / recovered URL stubs.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

from market_stats import _pct
from stats_aggregate import _is_needs_url_stub, queue_bucket

# Herfindahl on 0–10000 scale (sum of squared percentage shares).
HHI_HIGHLY_CONCENTRATED = 2500
TOP10_CONCENTRATED_PCT = 50.0
TOP1_BURST_PCT = 20.0
MIN_JOBS_FOR_ALERT = 25


def _company(job: dict[str, Any]) -> str:
    return str(job.get("company") or "Unknown").strip() or "Unknown"


def iter_open_queue_jobs(jobs: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        if queue_bucket(job.get("status")) != "open":
            continue
        if _is_needs_url_stub(job):
            continue
        out.append(job)
    return out


def compute_open_employer_concentration(
    jobs: list[dict[str, Any]],
    *,
    top_n: int = 15,
    min_alert_n: int = MIN_JOBS_FOR_ALERT,
) -> dict[str, Any]:
    """Top employers, HHI, and concentration alert over the Open queue."""
    open_jobs = iter_open_queue_jobs(jobs)
    n = len(open_jobs)
    cos = Counter(_company(j) for j in open_jobs)
    ranked = cos.most_common(top_n)
    cum = 0
    top: list[dict[str, Any]] = []
    for name, c in ranked:
        cum += c
        top.append(
            {
                "name": name,
                "count": c,
                "pct": _pct(c, n),
                "cum_pct": _pct(cum, n),
            }
        )
    top1 = _pct(ranked[0][1], n) if ranked else None
    top5 = _pct(sum(c for _, c in cos.most_common(5)), n)
    top10 = _pct(sum(c for _, c in cos.most_common(10)), n)
    hhi = round(sum((100.0 * c / n) ** 2 for c in cos.values())) if n else None
    label = None
    if top10 is not None:
        if top10 < 25:
            label = "diffuse"
        elif top10 < TOP10_CONCENTRATED_PCT:
            label = "moderate"
        else:
            label = "concentrated"

    alert_reasons: list[str] = []
    if n >= min_alert_n:
        if label == "concentrated":
            alert_reasons.append("top10_share")
        if hhi is not None and hhi >= HHI_HIGHLY_CONCENTRATED:
            alert_reasons.append("hhi")
        if top1 is not None and top1 >= TOP1_BURST_PCT:
            alert_reasons.append("top1_share")

    return {
        "n_open": n,
        "distinct": len(cos),
        "top": top,
        "top1_pct": top1,
        "top5_pct": top5,
        "top10_pct": top10,
        "hhi": hhi,
        "label": label,
        "alert": bool(alert_reasons),
        "alert_reasons": alert_reasons,
        "thresholds": {
            "min_open_for_alert": min_alert_n,
            "hhi_highly_concentrated": HHI_HIGHLY_CONCENTRATED,
            "top10_concentrated_pct": TOP10_CONCENTRATED_PCT,
            "top1_burst_pct": TOP1_BURST_PCT,
        },
        "note": (
            "Open queue only (excludes needs_url stubs). Label by top-10 share "
            "(<25% diffuse, <50% moderate, else concentrated). HHI = sum of squared "
            "% shares (0–10000). Alert when n≥min and (top10 concentrated, HHI≥2500, "
            "or top-1≥20%)."
        ),
    }
