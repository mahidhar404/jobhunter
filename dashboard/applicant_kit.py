"""Applicant toolkit — LLM-free, local-compute helpers for preparing applications.

Everything here is a pure function over job dicts (the *prepared* Market pool
from ``market_stats.prepare_jobs`` or plain job dicts) plus one tiny JSON
preferences store for checklists and saved searches.

Hard rules (enforced in tests):

* No model calls, no network, no reads of ``profile.json`` / ``credentials.json`` /
  ``resumes/`` / ``listings/`` / ``logs/``.
* No writes to ``jobs.db`` / ``jobs.json``. The only write path is the prefs file
  (``data/applicant_prefs.json`` or ``JH_APPLICANT_PREFS``), owner-only at the HTTP layer.
* Resume text is processed in memory and never stored or echoed back.
* Cover-letter / negotiation output is *template text with placeholders*; it never
  invents Yogesh's experience, EEO answers, or work-authorization.
* Every aggregate carries its denominator; unknowns stay explicit.
"""

from __future__ import annotations

import functools
import json
import math
import os
import re
import tempfile
import threading
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import market_geo
import market_stats

# ------------------------------------------------------------------ helpers
_CO_SUFFIX_RE = re.compile(
    r"\b(?:inc|incorporated|llc|l\.l\.c|ltd|limited|corp|corporation|co|company|plc|gmbh|lp|llp|holdings?|group)\b\.?",
    re.I,
)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def company_key(name: Any) -> str:
    """Case/punctuation/suffix-insensitive company key ("Acme, Inc." == "ACME")."""
    low = str(name or "").lower().replace("&", " and ")
    low = _CO_SUFFIX_RE.sub(" ", low)
    return _NON_ALNUM_RE.sub(" ", low).strip()


def _now_iso(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")


def _jstr(job: dict, key: str, cap: int = 300) -> str:
    v = job.get(key)
    return str(v)[:cap] if v is not None else ""


def job_view(job: dict) -> dict[str, Any]:
    """Small, safe projection of a job for API responses."""
    return {
        "id": job.get("id"),
        "title": _jstr(job, "title"),
        "company": _jstr(job, "company"),
        "location": _jstr(job, "location"),
        "status": _jstr(job, "status", 40),
        "apply_url": _jstr(job, "apply_url", 500) or _jstr(job, "job_url", 500),
    }


def find_job(pool: Iterable[dict], job_id: Any) -> dict | None:
    jid = str(job_id or "").strip()
    if not jid:
        return None
    for j in pool:
        if str(j.get("id")) == jid:
            return j
    return None


def search_jobs(pool: Iterable[dict], q: str, *, limit: int = 20) -> list[dict[str, Any]]:
    """Case-insensitive all-tokens match over ``company title location`` (job picker)."""
    toks = [t for t in re.split(r"\s+", (q or "").lower().strip()) if t]
    if not toks:
        return []
    exact = find_job(pool, (q or "").strip()) if len(toks) == 1 else None
    if exact is not None:  # deep link: /kit?job_id=<id>
        return [job_view(exact)]
    out = []
    for j in pool:
        hay = f"{j.get('company') or ''} {j.get('title') or ''} {j.get('location') or ''}".lower()
        if all(t in hay for t in toks):
            out.append(j)
    out.sort(key=lambda j: str(j.get("created_at") or ""), reverse=True)
    return [job_view(j) for j in out[: max(1, min(int(limit), 100))]]


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        raise ValueError("empty")
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = (len(sorted_vals) - 1) * p
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def _usd(v: float | None) -> str:
    return "n/a" if v is None else f"${v:,.0f}"


# ==================================================================
# 1. Application checklist
# ==================================================================
_LOGIN_ATS = {"Workday", "iCIMS", "Oracle / Taleo", "SuccessFactors", "ADP", "UKG / UltiPro", "Dayforce"}
_JD_CLEARANCE_RE = re.compile(r"security clearance|\bts/sci\b|top secret|\bpublic trust\b|secret clearance", re.I)


def _flag(job: dict, key: str) -> bool:
    v = job.get(key)
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "y", "required")
    return bool(v)


def build_checklist(job: dict, done: Iterable[str] = ()) -> dict[str, Any]:
    """Ordered, job-aware to-do list. ``done`` = completed item ids.

    Items never auto-answer EEO / work-authorization and never imply the agent
    submits: the final submit is a human step.
    """
    ats = job.get("_ats") or market_stats.classify_ats(job)
    mode = job.get("_mode") or market_stats.infer_work_mode(job)[0]
    jd = str(job.get("job_description") or "")
    items: list[dict[str, str]] = []

    def add(item_id: str, label: str, group: str, why: str = "") -> None:
        items.append({"id": item_id, "label": label, "group": group, "why": why})

    add("read_jd", "Read the full posting; confirm title, level, location and pay", "Research")
    if _flag(job, "jd_incomplete") or not jd.strip():
        add("open_full_posting", "Stored JD preview is incomplete — open the full posting before applying", "Research", "jd_incomplete / empty preview")
    if mode in ("onsite", "hybrid"):
        add("confirm_commute", f"Confirm commute / relocation is acceptable ({mode})", "Research", "work mode")
    if _flag(job, "staffing_agency"):
        add("verify_end_client", "Staffing agency posting — identify the end client; avoid duplicate submissions via other agencies", "Research", "staffing_agency")
    if _flag(job, "c2c"):
        add("confirm_engagement", "Confirm W2 vs C2C engagement type", "Research", "c2c")
    if _flag(job, "clearance") or _JD_CLEARANCE_RE.search(jd):
        add("confirm_clearance", "Confirm clearance / US-person eligibility before investing time", "Eligibility", "clearance mentioned")
    elif _flag(job, "us_person"):
        add("confirm_us_person", "US-person requirement flagged — confirm eligibility", "Eligibility", "us_person")
    add("work_auth", "Work-authorization answers come from your own profile — never guessed or auto-filled blind", "Eligibility")
    if _flag(job, "visa_sponsorship"):
        add("sponsorship_note", "Posting mentions visa sponsorship — read the exact wording", "Eligibility", "visa_sponsorship")
    add("check_duplicates", "Check for an earlier application to this company / req (avoid double-applying)", "Prepare")
    add("keyword_gap", "Run Resume keyword gap vs this title family", "Prepare")
    add("resume_tailored", "Resume tailored with only skills and results you can back up", "Prepare")
    add("cover_letter", "Cover-letter outline filled in (if the form asks, or the role is a priority)", "Prepare")
    add("referral", "Look for a referral / human contact at the company", "Prepare")
    add("salary_notes", "Review pay band + negotiation notes", "Prepare")
    if ats in _LOGIN_ATS:
        add("portal_account", f"{ats} needs a candidate-portal account — create/confirm it (store the password in your manager)", "Apply", f"ATS: {ats}")
    add("captcha_human", "If a CAPTCHA appears, solve it yourself — automation stops there", "Apply")
    add("eeo_review", "EEO / demographic questions: answer yourself or choose 'prefer not to say' — never guessed", "Apply")
    add("review_fields", "Review every pre-filled field (name, contact, dates, salary expectation) before submit", "Apply")
    add("submit_human", "Submit manually — the agent never presses Submit", "Apply")
    add("mark_applied", "Mark applied + save the confirmation email / screenshot", "Follow up")
    add("follow_up", "Set a follow-up reminder (~7 business days)", "Follow up")
    add("prep_interview", "Skim the interview-prep questions for this title", "Follow up")

    done_set = {str(d) for d in done}
    for it in items:
        it["done"] = it["id"] in done_set
    n_done = sum(1 for it in items if it["done"])
    return {
        "ok": True,
        "job": job_view(job),
        "items": items,
        "done": n_done,
        "total": len(items),
        "pct": round(100 * n_done / len(items), 1) if items else 0.0,
        "ats": ats,
        "work_mode": mode,
    }


# ==================================================================
# 2. Salary negotiation notes (disclosed pay + local peers)
# ==================================================================
HOURS_PER_YEAR = 2080


def _num(v: Any) -> float | None:
    """Finite number from int/float or a forgiving string ("$120,000", "120k")."""
    if isinstance(v, str):
        s = v.strip().lower().replace("$", "").replace(",", "").replace(" ", "")
        mult = 1.0
        if s.endswith("k"):
            s, mult = s[:-1], 1000.0
        try:
            return market_stats._num(float(s) * mult)
        except ValueError:
            return None
    return market_stats._num(v)


def parse_pay(job: dict) -> dict[str, Any]:
    """Disclosed pay → ``{lo, hi, mid, basis, flags}``. Annual USD; hourly annualised ×2080."""
    lo = _num(job.get("salary_min"))
    hi = _num(job.get("salary_max"))
    basis = "disclosed"
    if lo is None and hi is None:
        lo = _num(job.get("salary_min_fallback"))
        hi = _num(job.get("salary_max_fallback"))
        basis = "fallback"
    vals = [v for v in (lo, hi) if v is not None and v > 0]
    flags: list[str] = []
    if not vals:
        return {"lo": None, "hi": None, "mid": None, "basis": "none", "flags": []}
    lo_v = min(vals)
    hi_v = max(vals)
    if hi_v < 1000:  # looks hourly
        lo_v, hi_v = lo_v * HOURS_PER_YEAR, hi_v * HOURS_PER_YEAR
        basis = "hourly_annualized"
        flags.append("hourly_rate_annualized_x2080")
    if len(vals) == 1:
        flags.append("single_figure")
    if hi_v > 1_000_000 or lo_v < 20_000:
        return {"lo": None, "hi": None, "mid": None, "basis": "implausible", "flags": flags + ["implausible"]}
    if lo_v and hi_v / lo_v > 2.5:
        flags.append("very_wide_band")
    return {"lo": lo_v, "hi": hi_v, "mid": (lo_v + hi_v) / 2, "basis": basis, "flags": flags}


def _peer_pool(pool: Iterable[dict], job: dict, *, min_peers: int = 8) -> tuple[list[float], str]:
    fam = job.get("_family") or market_stats.classify_role(job.get("title"))
    sen = job.get("_seniority") or market_stats.classify_seniority(job.get("title"))
    jid = str(job.get("id"))
    same_fam: list[dict] = []
    for p in pool:
        if str(p.get("id")) == jid:
            continue
        pf = p.get("_family") or market_stats.classify_role(p.get("title"))
        if pf != fam:
            continue
        sal = p.get("_sal") if "_sal" in p else market_stats._salary_mid(p)[0]
        if sal is not None:
            same_fam.append({"sal": sal, "sen": p.get("_seniority") or market_stats.classify_seniority(p.get("title"))})
    both = sorted(p["sal"] for p in same_fam if p["sen"] == sen)
    if len(both) >= min_peers:
        return both, f"{fam} · {sen}"
    return sorted(p["sal"] for p in same_fam), f"{fam} (any level)"


def salary_notes(job: dict, pool: Iterable[dict] = (), *, min_peers: int = 8) -> dict[str, Any]:
    """Negotiation notes from the *posted* band and local peer pay (advisory templates)."""
    pool = list(pool)
    pay = parse_pay(job)
    peers, peer_label = _peer_pool(pool, job, min_peers=min_peers) if pool else ([], "")
    market: dict[str, Any] = {"n": len(peers), "label": peer_label, "directional_only": len(peers) < min_peers}
    if peers:
        market.update(
            p25=round(_percentile(peers, 0.25)), p50=round(_percentile(peers, 0.5)), p75=round(_percentile(peers, 0.75)),
        )
    notes: list[str] = []
    levers = [
        "Base salary", "Sign-on bonus", "Equity / RSUs / options", "Annual bonus target", "Level / title",
        "Remote or hybrid flexibility", "Start date", "PTO", "Learning / conference budget", "Relocation (if applicable)",
    ]
    scripts: list[dict[str, str]] = []
    out: dict[str, Any] = {
        "ok": True, "job": job_view(job), "pay": pay, "market": market, "notes": notes, "levers": levers, "scripts": scripts,
        "disclaimer": "Advisory template text from posted pay + local peers. Base pay only; bonus/equity usually not disclosed. Not legal or financial advice.",
    }

    if pay["mid"] is None:
        why = {"implausible": "The posted figures look implausible (parsed as unusable).", "none": "No pay disclosed on this posting."}.get(pay["basis"], "No usable pay.")
        notes.append(why)
        if market["n"] and not market["directional_only"]:
            notes.append(
                f"Local peers ({market['label']}, n={market['n']}) disclose a median of {_usd(market['p50'])} "
                f"(IQR {_usd(market['p25'])}–{_usd(market['p75'])}). Use that as a rough reference only."
            )
        elif market["n"]:
            notes.append(f"Only {market['n']} comparable postings disclose pay — too few to rely on; treat as directional.")
        else:
            notes.append("No comparable disclosed pay in the local store.")
        scripts.append({
            "when": "Recruiter screen — before giving a number",
            "text": "Could you share the approved salary range for this role? I'd like to make sure we're aligned before going further.",
        })
        scripts.append({
            "when": "They ask for your expectation first",
            "text": "I'd rather learn the range for the level you're hiring at first. What is the budget for this position?",
        })
        out["anchor"] = None
        return out

    lo, hi, mid = pay["lo"], pay["hi"], pay["mid"]
    single = "single_figure" in pay["flags"]
    if single:
        anchor = round(mid * 1.07, -2)
        target = round(mid * 1.03, -2)
        floor = round(mid, -2)
        notes.append(f"Only one figure is posted ({_usd(mid)}); treat it as the likely midpoint, not the ceiling.")
    else:
        anchor = round(hi, -2)
        target = round(lo + 0.75 * (hi - lo), -2)
        floor = round(mid, -2)
        notes.append(f"Posted band {_usd(lo)}–{_usd(hi)} (midpoint {_usd(mid)}, spread {round(100 * (hi - lo) / mid)}% of midpoint).")
    if "hourly_rate_annualized_x2080" in pay["flags"]:
        notes.append("Posted as an hourly rate; annual figures assume 2,080 hours (no overtime, benefits not included).")
    if "very_wide_band" in pay["flags"]:
        notes.append("Very wide band — ask which part of it applies to your level before anchoring.")
    if pay["basis"] == "fallback":
        notes.append("Pay comes from a fallback parse of the posting, not a structured field — verify on the original listing.")

    if market["n"] and not market["directional_only"]:
        diff = (mid - market["p50"]) / market["p50"] * 100
        pos = "above" if diff > 2 else "below" if diff < -2 else "in line with"
        rank = 100.0 * sum(1 for v in peers if v <= mid) / len(peers)
        notes.append(
            f"Band midpoint is {abs(diff):.0f}% {pos} the local peer median ({_usd(market['p50'])}, n={market['n']}, {market['label']}); "
            f"about the {rank:.0f}th percentile of disclosed peers."
        )
        out["percentile_vs_peers"] = round(rank, 1)
        out["delta_vs_median_pct"] = round(diff, 1)
    elif market["n"]:
        notes.append(f"Only {market['n']} comparable disclosed-pay postings locally — peer comparison is directional.")

    out["anchor"] = {
        "open_with": anchor, "target": target, "floor_midpoint": floor,
        "meaning": "open_with = first number you say; target = realistic landing zone; floor_midpoint = walk-away guide unless you win other levers. Adjust to your situation.",
    }
    scripts.extend([
        {
            "when": "Recruiter asks for expectations",
            "text": (
                f"The posting lists {_usd(lo)}–{_usd(hi)}. Given my background in [your strongest relevant skills], "
                f"I'm targeting the upper end — around {_usd(anchor)} — and I'm flexible on how that is structured."
            ) if not single else (
                f"The posting lists about {_usd(mid)}. Based on [your strongest relevant skills], I'm looking for something in the {_usd(target)}–{_usd(anchor)} range."
            ),
        },
        {
            "when": "They ask for your current salary",
            "text": "I'd prefer to focus on the value of this role and the market range rather than my current compensation. What flexibility is there within the band?",
        },
        {
            "when": "Offer below target",
            "text": f"Thank you — I'm excited about the role. To accept I'd need the base closer to {_usd(target)}; if base is capped, could we look at sign-on, equity, or level?",
        },
        {
            "when": "Verbal offer received",
            "text": "Thank you! Could you send the details in writing? I'd like 24–48 hours to review the full package.",
        },
    ])
    notes.append("Negotiate after a written offer; ask for the full package (bonus, equity vesting, benefits start date) and get changes in writing.")
    return out


# ==================================================================
# 3. Company concentration alerts
# ==================================================================
_INFLIGHT_BUCKETS = {"ready", "progress", "applied", "stuck"}


def concentration_alerts(
    pool: Iterable[dict],
    *,
    top_n: int = 10,
    share_warn: float = 0.05,
    share_info: float = 0.02,
    min_open_for_share: int = 10,
    inflight_warn: int = 3,
    dup_title_warn: int = 4,
) -> dict[str, Any]:
    """Where the open queue and your in-flight applications over-index on one company."""
    pool = list(pool)
    top_n = max(1, min(int(top_n), 50))
    open_ct: Counter = Counter()
    inflight_ct: Counter = Counter()
    labels: dict[str, str] = {}
    titles: dict[str, Counter] = {}
    n_open = n_open_unknown = n_inflight = 0
    for j in pool:
        bucket = j.get("_bucket") or market_stats.queue_bucket(j.get("status"))
        key = company_key(j.get("company"))
        if bucket == "open":
            n_open += 1
            if not key:
                n_open_unknown += 1
                continue
            open_ct[key] += 1
            labels.setdefault(key, str(j.get("company") or "").strip())
            tk = re.sub(r"\s+", " ", str(j.get("title") or "").lower()).strip()
            titles.setdefault(key, Counter())[tk] += 1
        elif bucket in _INFLIGHT_BUCKETS:
            n_inflight += 1
            if key:
                inflight_ct[key] += 1
                labels.setdefault(key, str(j.get("company") or "").strip())

    n_known = n_open - n_open_unknown
    alerts: list[dict[str, Any]] = []
    top = []
    for key, c in open_ct.most_common(top_n):
        share = c / n_known if n_known else 0.0
        top.append({"company": labels[key], "open": c, "share_pct": round(100 * share, 2), "inflight": inflight_ct.get(key, 0)})
        if c >= min_open_for_share and share >= share_info:
            level = "warn" if share >= share_warn else "info"
            alerts.append({
                "kind": "queue_dominance", "level": level, "company": labels[key], "count": c, "share_pct": round(100 * share, 2),
                "message": f"{labels[key]} holds {c} of {n_known} open roles ({100 * share:.1f}%). Your queue may be skewed — sample a few, don't carpet-apply.",
            })
    for key, c in inflight_ct.most_common():
        if c >= inflight_warn:
            alerts.append({
                "kind": "inflight_cluster", "level": "warn", "company": labels[key], "count": c,
                "message": f"{c} applications in flight at {labels[key]}. Recruiters see all of them — pick the best-fit reqs and pause the rest.",
            })
    for key, tc in titles.items():
        t, c = tc.most_common(1)[0]
        if c >= dup_title_warn:
            alerts.append({
                "kind": "duplicate_title", "level": "info", "company": labels[key], "count": c, "title": t,
                "message": f"{labels[key]} lists “{t}” {c} times (likely multi-location copies). Apply once.",
            })
    order = {"warn": 0, "info": 1}
    alerts.sort(key=lambda a: (order.get(a["level"], 2), -a["count"], a["company"].lower()))
    hhi = sum((c / n_known) ** 2 for c in open_ct.values()) * 10000 if n_known else 0.0
    top5 = sum(c for _, c in open_ct.most_common(5))
    return {
        "ok": True,
        "n_open": n_open,
        "n_open_with_company": n_known,
        "n_open_unknown_company": n_open_unknown,
        "n_companies_open": len(open_ct),
        "n_inflight": n_inflight,
        "hhi": round(hhi, 1),
        "top5_share_pct": round(100 * top5 / n_known, 2) if n_known else None,
        "top": top,
        "alerts": alerts,
        "thresholds": {
            "share_warn": share_warn, "share_info": share_info, "min_open_for_share": min_open_for_share,
            "inflight_warn": inflight_warn, "dup_title_warn": dup_title_warn,
        },
    }


# ==================================================================
# 4. Commute / remote filter presets
# ==================================================================
PRESETS: tuple[dict[str, Any], ...] = (
    {"id": "remote_only", "label": "Remote only", "modes": ["remote"], "needs_home": False, "radius_mi": None,
     "description": "Jobs inferred remote (field → location/title → JD phrases)."},
    {"id": "remote_or_hybrid", "label": "Remote or hybrid", "modes": ["remote", "hybrid"], "needs_home": False, "radius_mi": None,
     "description": "Anything not purely on-site."},
    {"id": "hybrid_nearby", "label": "Hybrid near home", "modes": ["hybrid"], "needs_home": True, "radius_mi": 30,
     "description": "Hybrid roles within the radius of your home city."},
    {"id": "onsite_nearby", "label": "On-site near home", "modes": ["onsite", "unknown"], "needs_home": True, "radius_mi": 25,
     "description": "On-site / unknown-mode roles within the radius (unknown mode is kept, not guessed)."},
    {"id": "short_commute", "label": "Short commute (any mode)", "modes": ["remote", "hybrid", "onsite", "unknown"], "needs_home": True, "radius_mi": 15,
     "description": "Remote roles plus anything physically within 15 mi."},
    {"id": "remote_plus_nearby", "label": "Remote + near home", "modes": ["remote", "hybrid", "onsite", "unknown"], "needs_home": True, "radius_mi": 40,
     "description": "Remote roles plus anything within 40 mi."},
)
_PRESET_BY_ID = {p["id"]: p for p in PRESETS}
ROAD_FACTOR = 1.3
AVG_MPH = 30.0


def haversine_mi(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


@functools.lru_cache(maxsize=40000)
def _places_cached(location: str) -> tuple[tuple[str, float | None, float | None, str, bool], ...]:
    out = []
    for p in market_geo.resolve_location(location):
        out.append((p["kind"], p.get("lat"), p.get("lon"), str(p.get("state") or ""), bool(p.get("remote"))))
    return tuple(out)


def resolve_home(home: str) -> dict[str, Any] | None:
    """City-level home resolution; state-only returns an approximate centroid flagged ``approx``."""
    for p in market_geo.resolve_location(home or ""):
        if p["kind"] == "city" and p.get("lat") is not None:
            return {"label": p["label"], "lat": p["lat"], "lon": p["lon"], "state": p.get("state"), "approx": bool(p.get("approx"))}
    for p in market_geo.resolve_location(home or ""):
        if p["kind"] == "state" and p.get("state"):
            c = market_geo.state_centroid(p["state"])
            if c:
                return {"label": p["label"], "lat": c[0], "lon": c[1], "state": p["state"], "approx": True}
    return None


def apply_preset(
    pool: Iterable[dict],
    preset_id: str,
    *,
    home: str = "",
    radius_mi: float | None = None,
    scope_open_only: bool = True,
    limit: int = 50,
) -> dict[str, Any]:
    """Filter ``pool`` with a commute/remote preset. Remote jobs never need a distance."""
    preset = _PRESET_BY_ID.get(preset_id)
    if preset is None:
        return {"ok": False, "error": f"unknown preset '{preset_id}'", "presets": [p["id"] for p in PRESETS]}
    radius = float(radius_mi) if radius_mi not in (None, "") else preset["radius_mi"]
    if radius is not None:
        radius = max(1.0, min(float(radius), 3000.0))
    home_geo = resolve_home(home) if home else None
    if preset["needs_home"] and home_geo is None:
        return {"ok": False, "error": "home city required (e.g. 'Boston, MA')", "preset": preset_id, "needs_home": True}

    modes = set(preset["modes"])
    pool = [j for j in pool if (not scope_open_only or (j.get("_bucket") or market_stats.queue_bucket(j.get("status"))) == "open")]
    rows: list[dict[str, Any]] = []
    n_considered = n_unresolved = 0
    for j in pool:
        mode = j.get("_mode") or market_stats.infer_work_mode(j)[0]
        if mode not in modes:
            continue
        n_considered += 1
        if mode == "remote":
            rows.append({**job_view(j), "mode": mode, "distance_mi": None, "est_drive_min": None})
            continue
        if not preset["needs_home"]:
            rows.append({**job_view(j), "mode": mode, "distance_mi": None, "est_drive_min": None})
            continue
        best = None
        for kind, lat, lon, state, remote in _places_cached(str(j.get("location") or "")):
            if kind == "city" and lat is not None:
                d = haversine_mi(home_geo["lat"], home_geo["lon"], lat, lon)
                best = d if best is None or d < best else best
        if best is None:
            n_unresolved += 1
            continue
        if radius is not None and best > radius:
            continue
        rows.append({
            **job_view(j), "mode": mode, "distance_mi": round(best, 1),
            "est_drive_min": int(round(best * ROAD_FACTOR / AVG_MPH * 60)),
        })
    rows.sort(key=lambda r: (r["distance_mi"] is None, r["distance_mi"] or 0, str(r["company"]).lower()))
    return {
        "ok": True,
        "preset": {k: preset[k] for k in ("id", "label", "description", "modes", "needs_home")},
        "home": home_geo,
        "radius_mi": radius if preset["needs_home"] else None,
        "n_matched": len(rows),
        "n_in_modes": n_considered,
        "n_unresolved_location": n_unresolved,
        "rows": rows[: max(1, min(int(limit), 200))],
        "note": "Distance is straight-line city-centre; drive time ≈ distance × 1.3 at 30 mph (estimate only). Jobs whose location can't be placed on the offline gazetteer are counted, not guessed.",
    }


# ==================================================================
# 5. Resume keyword gap vs JD titles (local tokens only)
# ==================================================================
_ALIAS_GROUPS: tuple[tuple[str, ...], ...] = (
    ("ml", "machine learning"),
    ("ai", "artificial intelligence"),
    ("llm", "llms", "large language model", "large language models"),
    ("nlp", "natural language processing"),
    ("cv", "computer vision"),
    ("bi", "business intelligence"),
    ("genai", "generative ai", "gen ai"),
    ("mlops", "ml ops"),
    ("etl", "elt"),
    ("dl", "deep learning"),
    ("sde", "swe", "software engineer"),
)
_ALIAS: dict[str, tuple[str, ...]] = {}
for _g in _ALIAS_GROUPS:
    for _t in _g:
        _ALIAS[_t] = _g

_RESUME_CAP = 80_000
_WORD_RE = re.compile(r"[a-z][a-z0-9+#.]*")


def _norm_tok(tok: str) -> str:
    tok = tok.strip(".")
    if tok.endswith("ies") and len(tok) > 4:
        return tok[:-3] + "y"
    if tok.endswith("s") and not tok.endswith("ss") and len(tok) > 3:
        return tok[:-1]
    return tok


def _resume_index(text: str) -> tuple[set[str], str]:
    text = (text or "")[:_RESUME_CAP].lower()
    toks = [_norm_tok(t) for t in _WORD_RE.findall(text)]
    return set(toks), " " + " ".join(toks) + " "


def _term_in_resume(term: str, toks: set[str], flat: str) -> bool:
    variants = {term} | set(_ALIAS.get(term, ()))
    for v in variants:
        parts = [_norm_tok(p) for p in v.split()]
        if len(parts) == 1:
            if parts[0] in toks:
                return True
        elif " " + " ".join(parts) + " " in flat:
            return True
    return False


def _title_matches(job: dict, q_toks: list[str]) -> bool:
    title = str(job.get("title") or "").lower()
    return all(t in title for t in q_toks)


def keyword_gap(
    resume_text: str,
    pool: Iterable[dict],
    *,
    role_query: str = "",
    family: str = "",
    job: dict | None = None,
    limit: int = 25,
    min_peers: int = 5,
) -> dict[str, Any]:
    """Which title terms (and skills) common in matching job titles are absent from the resume.

    ``resume_text`` is processed in memory only. Output never repeats resume text.
    """
    pool = list(pool)
    limit = max(5, min(int(limit), 60))
    q_toks = [t for t in re.split(r"\s+", (role_query or "").lower().strip()) if t]
    peers = []
    for j in pool:
        if family and (j.get("_family") or market_stats.classify_role(j.get("title"))) != family:
            continue
        if q_toks and not _title_matches(j, q_toks):
            continue
        peers.append(j)
    toks, flat = _resume_index(resume_text)
    resume_chars = len((resume_text or "").strip())
    out: dict[str, Any] = {
        "ok": True,
        "resume_chars": resume_chars,
        "resume_truncated": resume_chars > _RESUME_CAP,
        "role_query": role_query,
        "family": family,
        "n_peers": len(peers),
        "basis": "title tokens + bigrams of matching postings vs resume tokens (local; no LLM; resume not stored)",
    }
    if resume_chars < 40:
        out.update(ok=False, error="paste at least a few lines of resume text")
        return out
    uni: Counter = Counter()
    bi: Counter = Counter()
    for j in peers:
        terms = list(j["_terms"]) if "_terms" in j else market_stats.title_tokens(j.get("title"))
        uni.update(set(terms))
        bi.update({f"{a} {b}" for a, b in zip(terms, terms[1:])})
    n = len(peers)
    out["title_terms"] = {"n_peers": n, "present": [], "missing": [], "coverage_pct": None, "directional_only": n < min_peers}
    if n:
        floor = max(2, math.ceil(0.01 * n)) if n >= 20 else 1
        cand = [(t, c, "term") for t, c in uni.items() if c >= floor] + [(t, c, "phrase") for t, c in bi.items() if c >= max(2, floor)]
        # Prefer phrases only if they add info (count meaningfully < both parts is fine either way).
        cand.sort(key=lambda x: (-x[1], x[2] != "phrase", x[0]))
        cand = cand[: limit * 2]
        present, missing = [], []
        for t, c, kind in cand:
            row = {"term": t, "kind": kind, "peers": c, "share_pct": round(100 * c / n, 1)}
            (present if _term_in_resume(t, toks, flat) else missing).append(row)
        # drop a phrase when it's fully contained in an identical-signal listed unigram pair
        present, missing = present[:limit], missing[:limit]
        total = len(present) + len(missing)
        out["title_terms"].update(
            present=present, missing=missing,
            coverage_pct=round(100 * len(present) / total, 1) if total else None,
        )

    resume_skills = market_stats.extract_skills((resume_text or "")[:_RESUME_CAP])
    peer_skills: Counter = Counter()
    for j in peers:
        peer_skills.update(j["_skills"] if "_skills" in j else market_stats.extract_skills(market_stats._job_text(j)))
    sk_rows = []
    for name, c in peer_skills.most_common(limit):
        sk_rows.append({"skill": name, "peers": c, "share_pct": round(100 * c / n, 1) if n else None, "in_resume": name in resume_skills})
    out["peer_skills"] = {
        "basis": market_stats.JD_BASIS,
        "rows": sk_rows,
        "missing": [r for r in sk_rows if not r["in_resume"]][:15],
    }
    if job is not None:
        jskills = set(job["_skills"]) if "_skills" in job else market_stats.extract_skills(market_stats._job_text(job))
        out["job_skills"] = {
            "job": job_view(job),
            "matched": sorted(jskills & resume_skills),
            "missing": sorted(jskills - resume_skills),
            "coverage_pct": round(100 * len(jskills & resume_skills) / len(jskills), 1) if jskills else None,
        }
    out["tips"] = [
        "Add a term only if you genuinely have the experience — mirror the wording of what you already did.",
        "Phrases beat single words: 'feature engineering' in a bullet reads better than a keyword list.",
        "Terms from titles are market-wide signals; the posting's own skills (above, when a job is selected) matter more.",
    ]
    return out


# ==================================================================
# 6. Cover-letter outline (template — not LLM)
# ==================================================================
_CAT_PROMPT = {
    "Language": "a project where you wrote production {s} — scope, scale, and the outcome",
    "Cloud": "how you ran or deployed something on {s} — reliability, cost, or speed you improved",
    "Data Eng": "a pipeline or model you built with {s} — volume, latency, quality checks, who used it",
    "Database": "a data problem you solved with {s} — schema or query decisions and the effect",
    "ML": "a model you shipped using {s} — metric moved, how you validated it, how it was monitored",
    "Eng": "how you applied {s} on a team — practice adopted and result",
}
_THEMES: tuple[tuple[re.Pattern, str, str], ...] = tuple(
    (re.compile(rx, re.I), name, prompt)
    for rx, name, prompt in (
        (r"stakeholder|cross[- ]functional|partner with", "Cross-functional work", "a time you partnered with non-technical stakeholders to land a result"),
        (r"mentor|coach|lead(?:ing)? a team|team lead", "Mentoring / leadership", "how you grew a teammate or led a small effort"),
        (r"\bproduction\b|at scale|\bscalab", "Production at scale", "a system you ran in production — load, incidents, what you hardened"),
        (r"experiment|a/b test|causal", "Experimentation", "an experiment you designed or analysed and the decision it drove"),
        (r"customer|user[- ]facing|product", "Product impact", "how your work changed a user- or customer-facing outcome"),
        (r"communicat|present|storytell", "Communication", "a time you explained a technical result to an executive audience"),
    )
)
_JD_STOP = frozenset(
    "the and for with that this will have you your our are from their they but not all can has more about work "
    "team role job position company experience years year ability strong skills etc including such using use "
    "must within across into other well also who what when where which while new best help build working "
    "required preferred plus bonus candidate candidates looking join responsibilities qualifications requirements "
    "benefits equal opportunity employer".split()
)


def jd_keywords(text: str, *, limit: int = 12) -> list[dict[str, Any]]:
    """Frequency keywords from JD text (non-skill filler removed)."""
    c: Counter = Counter()
    for t in _WORD_RE.findall((text or "").lower()):
        t = t.strip(".")
        if len(t) < 4 or t in _JD_STOP or t.isdigit():
            continue
        c[_norm_tok(t)] += 1
    return [{"term": t, "count": n} for t, n in c.most_common(limit) if n >= 2]


def cover_letter_outline(job: dict, *, max_points: int = 4) -> dict[str, Any]:
    """Fill-in-the-blanks outline keyed to the JD's skills and themes. Never invents experience."""
    max_points = max(1, min(int(max_points), 6))
    title = str(job.get("title") or "this role").strip()
    company = str(job.get("company") or "your company").strip()
    jd = str(job.get("job_description") or "")
    skills = job["_skills"] if "_skills" in job else market_stats.extract_skills(market_stats._job_text(job))
    # Rank skills by how often an alias-ish mention appears in the JD, then name.
    low = jd.lower()
    ranked = sorted(skills, key=lambda s: (-low.count(s.lower()), s))
    points: list[dict[str, str]] = []
    for s in ranked[:max_points]:
        cat = market_stats.SKILLS.get(s, ("Eng",))[0]
        prompt = _CAT_PROMPT.get(cat, _CAT_PROMPT["Eng"]).format(s=s)
        points.append({"keyword": s, "kind": "skill", "prompt": f"[Evidence: {prompt}.]"})
    for rx, name, prompt in _THEMES:
        if len(points) >= max_points:
            break
        if rx.search(jd):
            points.append({"keyword": name, "kind": "theme", "prompt": f"[Evidence: {prompt}.]"})
    keywords = jd_keywords(jd)
    incomplete = _flag(job, "jd_incomplete") or len(jd.strip()) < 200

    sections: list[dict[str, str]] = [
        {"section": "Greeting", "text": f"Dear {company} Hiring Team,  [or the hiring manager's name if listed]"},
        {
            "section": "Opening",
            "text": f"I'm applying for the {title} role at {company}. [One sentence: your single strongest credential for this role, with a number.]",
        },
    ]
    for i, p in enumerate(points, 1):
        sections.append({"section": f"Body {i} — {p['keyword']}", "text": p["prompt"]})
    sections.append({
        "section": "Why this company",
        "text": f"[One specific thing about {company} — a product, mission, or recent launch you researched yourself. Not generated.]",
    })
    sections.append({
        "section": "Closing",
        "text": "Thank you for your time. I'd welcome a conversation about how I can contribute to [team/goal]. [Availability / start date if relevant.]",
    })
    md_lines = [f"# Cover-letter outline — {title} @ {company}", ""]
    for s in sections:
        md_lines += [f"**{s['section']}**", s["text"], ""]
    md_lines.append("_Target 250–350 words. Fill every [bracket] with facts you can verify; delete anything you can't back up._")
    return {
        "ok": True,
        "job": job_view(job) if job.get("id") is not None else {"title": title, "company": company},
        "skills": ranked,
        "keywords": keywords,
        "points": points,
        "sections": sections,
        "markdown": "\n".join(md_lines),
        "word_target": [250, 350],
        "jd_incomplete": incomplete,
        "basis": market_stats.JD_BASIS,
        "source": "fixed template + local keyword extraction (no LLM)",
    }


# ==================================================================
# 7. Saved search alerts (stub — in-app only) + prefs store
# ==================================================================
MAX_SAVED_SEARCHES = 25
MAX_CHECKLISTS = 1000
_MODES = {"", "remote", "hybrid", "onsite", "unknown"}
_SAVED_KEYS = ("q", "family", "seniority", "mode", "min_salary", "city", "ats")


def _default_prefs_path() -> Path:
    env = os.environ.get("JH_APPLICANT_PREFS")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent / "data" / "applicant_prefs.json"


class PrefsStore:
    """Atomic JSON store for checklist progress and saved searches (thread-safe)."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path is not None else _default_prefs_path()
        self._lock = threading.RLock()

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".applicant_prefs.", suffix=".tmp", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=1, sort_keys=True)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def load(self) -> dict[str, Any]:
        with self._lock:
            d = self._read()
            d.setdefault("checklists", {})
            d.setdefault("saved_searches", [])
            return d

    # ---- checklist
    def checklist_done(self, job_id: str) -> list[str]:
        with self._lock:
            return list((self.load()["checklists"].get(str(job_id)) or {}).get("done") or [])

    def set_checklist_item(self, job_id: str, item: str, done: bool, valid_ids: Iterable[str], *, now: datetime | None = None) -> list[str]:
        job_id = str(job_id).strip()[:200]
        item = str(item).strip()
        valid = set(valid_ids)
        if not job_id:
            raise ValueError("job_id required")
        if item not in valid:
            raise ValueError(f"unknown checklist item '{item[:40]}'")
        with self._lock:
            d = self.load()
            cl = d["checklists"]
            if job_id not in cl and len(cl) >= MAX_CHECKLISTS:
                raise ValueError("checklist store full")
            cur = set((cl.get(job_id) or {}).get("done") or [])
            (cur.add if done else cur.discard)(item)
            cur &= valid
            cl[job_id] = {"done": sorted(cur), "updated": _now_iso(now)}
            self._write(d)
            return sorted(cur)

    # ---- saved searches
    def list_searches(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self.load()["saved_searches"])

    def add_search(self, name: str, filters: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
        clean = sanitize_filters(filters)
        name = re.sub(r"\s+", " ", str(name or "")).strip()[:80]
        if not name:
            raise ValueError("name required")
        if not any(clean.values()):
            raise ValueError("at least one filter required")
        with self._lock:
            d = self.load()
            if len(d["saved_searches"]) >= MAX_SAVED_SEARCHES:
                raise ValueError(f"max {MAX_SAVED_SEARCHES} saved searches")
            row = {
                "id": "ss_" + uuid.uuid4().hex[:8],
                "name": name,
                "filters": clean,
                "created": _now_iso(now),
                "last_checked": _now_iso(now),
                "delivery": "in-app (stub)",
            }
            d["saved_searches"].append(row)
            self._write(d)
            return row

    def delete_search(self, sid: str) -> bool:
        with self._lock:
            d = self.load()
            before = len(d["saved_searches"])
            d["saved_searches"] = [s for s in d["saved_searches"] if s.get("id") != sid]
            if len(d["saved_searches"]) == before:
                return False
            self._write(d)
            return True

    def ack_search(self, sid: str, *, now: datetime | None = None) -> dict[str, Any] | None:
        with self._lock:
            d = self.load()
            for s in d["saved_searches"]:
                if s.get("id") == sid:
                    s["last_checked"] = _now_iso(now)
                    self._write(d)
                    return s
            return None


def sanitize_filters(f: Any) -> dict[str, Any]:
    f = f if isinstance(f, dict) else {}
    out: dict[str, Any] = {}
    for k in ("q", "family", "seniority", "city", "ats"):
        v = re.sub(r"\s+", " ", str(f.get(k) or "")).strip()[:80]
        out[k] = v
    mode = str(f.get("mode") or "").strip().lower()
    out["mode"] = mode if mode in _MODES else ""
    ms = _num(f.get("min_salary"))
    out["min_salary"] = int(ms) if ms and 0 < ms < 5_000_000 else 0
    return out


def match_job(job: dict, flt: dict[str, Any]) -> bool:
    """True if ``job`` matches a (sanitised) saved-search filter. All set filters must match."""
    q = str(flt.get("q") or "").lower().split()
    if q:
        hay = f"{job.get('title') or ''} {job.get('company') or ''}".lower()
        if not all(t in hay for t in q):
            return False
    if flt.get("family") and (job.get("_family") or market_stats.classify_role(job.get("title"))) != flt["family"]:
        return False
    if flt.get("seniority") and (job.get("_seniority") or market_stats.classify_seniority(job.get("title"))) != flt["seniority"]:
        return False
    if flt.get("mode") and (job.get("_mode") or market_stats.infer_work_mode(job)[0]) != flt["mode"]:
        return False
    if flt.get("city") and flt["city"].lower() not in str(job.get("location") or "").lower():
        return False
    if flt.get("ats") and (job.get("_ats") or market_stats.classify_ats(job)) != flt["ats"]:
        return False
    ms = flt.get("min_salary") or 0
    if ms:
        pay = parse_pay(job)
        if pay["hi"] is None or pay["hi"] < ms:
            return False
    return True


def _created_dt(job: dict) -> datetime | None:
    c = job.get("_created") if "_created" in job else market_stats._parse_dt(job.get("created_at"))
    if c is not None and c.tzinfo is None:
        c = c.replace(tzinfo=timezone.utc)
    return c


def check_saved_searches(searches: Iterable[dict], pool: Iterable[dict], *, sample: int = 5) -> list[dict[str, Any]]:
    """Per-search matches over open jobs plus what's new since ``last_checked`` (no delivery)."""
    pool = [j for j in pool if (j.get("_bucket") or market_stats.queue_bucket(j.get("status"))) == "open"]
    out = []
    for s in searches:
        flt = sanitize_filters(s.get("filters"))
        last = market_stats._parse_dt(s.get("last_checked"))
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        matches = [j for j in pool if match_job(j, flt)]
        new = []
        for j in matches:
            c = _created_dt(j)
            if last is not None and c is not None and c > last:
                new.append(j)
        new.sort(key=lambda j: _created_dt(j) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        out.append({
            "id": s.get("id"), "name": s.get("name"), "filters": flt,
            "last_checked": s.get("last_checked"), "delivery": s.get("delivery", "in-app (stub)"),
            "n_matches": len(matches), "n_new": len(new), "n_open_scanned": len(pool),
            "new_sample": [job_view(j) for j in new[:sample]],
        })
    return out
