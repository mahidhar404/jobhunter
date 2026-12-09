"""Honest hive fill analytics (read-only; no Chrome, no network, no PII).

Scans a hive hub (``skyvern_runtime/eval_results/<orch_*>``) of fastfill
``report.json`` files and produces ONE honest scoreboard payload:

* **Strict PASS** = headed + ``ready_for_review is True`` + ``never_submit`` +
  not ``submit_clicked``. Nothing else is ever called PASS here.
* A clearly separate tier, **SUBSTANTIAL_NOT_READY**, for runs that look
  complete (submit visible, no hard leftovers, vision COMPLETE, >=5 fills) but
  were never marked ready. It is *reported*, never booked.
* A **FAIL taxonomy** (Pareto) so the next code loop targets the tag that moves
  the most URLs, not whatever failed most recently.
* **Claim-vs-evidence gap**: the number written in ``SCOREBOARD.md`` vs the
  number the reports can actually prove.
* Cost of thrash: Chrome-seconds burned on non-passing attempts, retry burn per
  URL, pass-then-fail regressions, runs that died with no report.

Everything is derived from report metadata only (labels/reasons/counters).
Never reads ``profile.json`` / ``credentials.json`` / resumes.
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
EVAL_ROOT = REPO_ROOT / "skyvern_runtime" / "eval_results"
DEFAULT_HUB = "orch_100_95pct_20261028"
STATS_TZ = ZoneInfo("America/New_York")
GOAL_PCT = 95.0
CACHE_TTL_S = 45.0

CLASS_ORDER = (
    "PASS_STRICT",
    "SUBSTANTIAL_NOT_READY",
    "FAIL",
    "NO_FORM",
    "BLOCKED",
    "INVALID_NOT_HEADED",
    "SAFETY_VIOLATION",
)
_RANK = {c: i for i, c in enumerate(reversed(CLASS_ORDER))}  # higher = better

_BLOCK_RE = re.compile(
    r"job_closed|auth_wall|blocked_captcha|captcha|human_verification|no_apply_form|"
    r"maintenance|headed_cap|launch_cap|not_found|404|410",
    re.I,
)
_OPTIONAL_RE = re.compile(r"optional", re.I)
_IGNORE_REASONS = frozenset({"already_correct_skip", "already_correct_keep"})

# Priority for choosing the *primary* tag of a failing report (first hit wins).
TAG_PRIORITY = (
    "BROWSER_CLOSED",
    "ENTRY_NOT_REACHED",
    "HOW_HEARD",
    "DATES_DEGREE",
    "EEO_DEMOGRAPHIC",
    "CHOICE_UNANSWERED",
    "CONTACT_ADDRESS",
    "READBACK_MISMATCH",
    "FALSE_COMPLETE",
    "THRASH",
    "WIDGET_COMMIT",
    "RESUME",
    "UNCLASSIFIED_FIELD",
    "VALIDATION_BLOCK",
    "REQUIRED_EMPTY_OTHER",
    "UNKNOWN_FAIL",
)
TAG_LABELS = {
    "BROWSER_CLOSED": "Browser/page closed mid-fill (Chrome clash / orphan kill)",
    "ENTRY_NOT_REACHED": "Form never reached (contact page absent)",
    "HOW_HEARD": "How-Heard chip not committed / wrong",
    "DATES_DEGREE": "Dates / Degree / education not committed",
    "EEO_DEMOGRAPHIC": "EEO / demographic widgets not committed",
    "CHOICE_UNANSWERED": "Yes/No & radio groups left unanswered",
    "CONTACT_ADDRESS": "Phone / address / contact fields",
    "READBACK_MISMATCH": "Readback empty or mismatched (false 'verified')",
    "FALSE_COMPLETE": "Vision said COMPLETE while required fields empty",
    "THRASH": "Thrash re-touches (field churn)",
    "WIDGET_COMMIT": "Select / listbox / multiselect commit failures",
    "RESUME": "Resume upload missing or failed",
    "UNCLASSIFIED_FIELD": "Unclassified custom question / essay",
    "VALIDATION_BLOCK": "Wizard validation blocked advance",
    "REQUIRED_EMPTY_OTHER": "Other required field empty",
    "UNKNOWN_FAIL": "No machine-readable cause in report",
}

_EEO_RE = re.compile(
    r"gender|race|ethnic|veteran|disabilit|lgbt|pronoun|sexual|orientation|transgender|"
    r"hispanic|\bage\b|demographic|eeo",
    re.I,
)
_HH_RE = re.compile(r"how[\s_]*(did[\s_]*you[\s_]*)?(hear|find)|hear[\s_]*about|how_heard|referral source", re.I)
_DATES_RE = re.compile(
    r"degree|end[\s_]*date|start[\s_]*date|enddate|startdate|field[\s_]*of[\s_]*study|"
    r"school|graduat|\bfrom\b|\bto\b\s*\*|date_readback",
    re.I,
)
_CONTACT_RE = re.compile(
    r"phone|address|zip|postal|city|state|country|linkedin|e-?mail|first name|last name|location",
    re.I,
)

_cache_lock = threading.Lock()
_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_report_cache: dict[str, tuple[float, int, dict[str, Any] | None]] = {}


# --------------------------------------------------------------------------- helpers


def norm_url(url: str) -> str:
    u = (url or "").split("?")[0].split("#")[0].strip().lower().rstrip("/")
    for suf in ("/apply", "/application"):
        if u.endswith(suf):
            u = u[: -len(suf)]
    return u


def platform_of(report: dict[str, Any]) -> str:
    plat = str(report.get("platform") or "").strip().lower()
    if plat:
        return plat
    host = (urlparse(str(report.get("url") or "")).hostname or "").lower()
    for needle, name in (
        ("myworkdayjobs", "workday"),
        ("greenhouse", "greenhouse"),
        ("lever.co", "lever"),
        ("ashbyhq", "ashby"),
        ("icims", "icims"),
        ("smartrecruiters", "smartrecruiters"),
        ("workable", "workable"),
        ("bamboohr", "bamboohr"),
        ("applytojob", "applytojob"),
    ):
        if needle in host:
            return name
    return host.split(".")[-2] if host.count(".") else (host or "unknown")


def wilson_ci(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval in percent. (0, 0) when n == 0."""
    if n <= 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (round(100 * max(0.0, centre - half), 1), round(100 * min(1.0, centre + half), 1))


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    k = (len(ordered) - 1) * pct / 100.0
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    if lo == hi:
        return round(ordered[lo], 1)
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo), 1)


def _pct(num: int, den: int) -> float | None:
    return round(100.0 * num / den, 1) if den else None


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


# --------------------------------------------------------------------------- leftovers


def hard_leftovers(report: dict[str, Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for item in report.get("leftovers") or []:
        if not isinstance(item, dict):
            out.append({"label": str(item)[:80], "reason": "unstructured"})
            continue
        label = str(item.get("label") or item.get("name") or "")
        reason = str(item.get("reason") or "")
        if _OPTIONAL_RE.search(label) or reason in _IGNORE_REASONS:
            continue
        out.append({"label": label[:80], "reason": reason[:120]})
    return out


def tag_leftover(label: str, reason: str) -> str:
    lab, rea = label.lower(), reason.lower()
    if "has been closed" in rea or "target page" in rea or "browser has been closed" in rea:
        return "BROWSER_CLOSED"
    if rea == "contact_page_absent" or rea.startswith("job_closed"):
        return "ENTRY_NOT_REACHED"
    if _HH_RE.search(lab) or "how_heard" in rea or "hierarchical" in rea:
        return "HOW_HEARD"
    if "date" in rea or _DATES_RE.search(lab):
        return "DATES_DEGREE"
    if _EEO_RE.search(lab) or _EEO_RE.search(rea):
        return "EEO_DEMOGRAPHIC"
    if "unanswered_choice" in rea or "radio" in rea or "yes_no" in lab or "yes/no" in lab:
        return "CHOICE_UNANSWERED"
    if _CONTACT_RE.search(lab):
        return "CONTACT_ADDRESS"
    if any(k in rea for k in ("empty_readback", "live_mismatch", "live_empty", "wrong_autofill", "unverified_readback")):
        return "READBACK_MISMATCH"
    if rea.startswith("resume") or "resume_" in rea:
        return "RESUME"
    if any(k in rea for k in ("gh_select", "option_click", "multiselect", "not_in_dom", "formfield_not_found", "fill_error")):
        return "WIDGET_COMMIT"
    if "unclassified" in rea:
        return "UNCLASSIFIED_FIELD"
    if "required_empty" in rea:
        return "REQUIRED_EMPTY_OTHER"
    return "REQUIRED_EMPTY_OTHER"


# --------------------------------------------------------------------------- classify


def classify_report(report: dict[str, Any]) -> dict[str, Any]:
    """Honest per-report classification + fail tags. Pure function."""
    vision = report.get("vision_judge_live")
    vision = vision if isinstance(vision, dict) else {}
    vision_verdict = str(vision.get("verdict") or "").upper()
    filled = _int(report.get("filled_count") if report.get("filled_count") is not None else report.get("filled_n"))
    if not filled and isinstance(report.get("filled"), (list, dict)):
        filled = len(report["filled"])
    elif not filled:
        filled = _int(report.get("filled"))
    headed = report.get("headed") is True and report.get("headless") is not True
    hard = hard_leftovers(report)
    required_empty = bool(report.get("required_empty_after_fill"))
    blocker = str(report.get("blocker") or "")
    reason = str(report.get("verdict_reason") or "")
    form_reached = filled > 0 or report.get("form_reached") is True
    never_submit = report.get("never_submit") is True
    submit_clicked = bool(report.get("submit_clicked"))
    submit_visible = bool(vision.get("submit_visible"))

    if submit_clicked or report.get("never_submit") is False:
        cls = "SAFETY_VIOLATION"
    elif not headed:
        cls = "INVALID_NOT_HEADED"
    elif report.get("ready_for_review") is True and never_submit:
        cls = "PASS_STRICT"
    elif not form_reached and _BLOCK_RE.search(f"{blocker} {reason}"):
        cls = "BLOCKED"
    elif not form_reached:
        cls = "NO_FORM"
    elif submit_visible and not hard and not required_empty and vision_verdict == "COMPLETE" and filled >= 5:
        cls = "SUBSTANTIAL_NOT_READY"
    else:
        cls = "FAIL"

    tags: list[str] = []
    if cls in ("FAIL", "NO_FORM"):
        for item in hard:
            tags.append(tag_leftover(item["label"], item["reason"]))
        if reason == "thrash_retouches":
            tags.append("THRASH")
        if vision_verdict == "COMPLETE" and (hard or required_empty):
            tags.append("FALSE_COMPLETE")
        if report.get("demoted_false_verified"):
            tags.append("READBACK_MISMATCH")
        if blocker in ("validation_errors", "multipage_incomplete", "page_incomplete", "self_id_incomplete"):
            tags.append("VALIDATION_BLOCK")
        if blocker == "contact_incomplete":
            tags.append("CONTACT_ADDRESS")
        if cls == "NO_FORM":
            tags.append("ENTRY_NOT_REACHED")
        if not tags:
            tags.append("UNKNOWN_FAIL")
    uniq = sorted(set(tags), key=TAG_PRIORITY.index)
    elapsed = report.get("elapsed_seconds")
    try:
        elapsed_s = float(elapsed) if elapsed is not None else None
    except (TypeError, ValueError):
        elapsed_s = None
    return {
        "class": cls,
        "tags": uniq,
        "primary_tag": uniq[0] if uniq else None,
        "platform": platform_of(report),
        "url": str(report.get("url") or ""),
        "headed": headed,
        "filled": filled,
        "hard_leftovers": len(hard),
        "required_empty": required_empty,
        "blocker": blocker,
        "verdict_reason": reason,
        "vision": vision_verdict,
        "elapsed_s": elapsed_s,
    }


# --------------------------------------------------------------------------- IO


def resolve_hub(name: str | None = None) -> Path | None:
    """Hub dir under eval_results. ``name`` must be a bare directory name."""
    raw = (name or os.environ.get("JOB_HUNTER_HIVE_HUB") or DEFAULT_HUB).strip()
    if not raw or raw != os.path.basename(raw) or raw in (".", ".."):
        return None
    hub = (EVAL_ROOT / raw).resolve()
    try:
        hub.relative_to(EVAL_ROOT.resolve())
    except ValueError:
        return None
    return hub if hub.is_dir() else None


def list_hubs() -> list[str]:
    if not EVAL_ROOT.is_dir():
        return []
    return sorted(p.name for p in EVAL_ROOT.iterdir() if p.is_dir() and p.name.startswith("orch_"))


def _load_report(path: Path) -> dict[str, Any] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    key = str(path)
    cached = _report_cache.get(key)
    if cached and cached[0] == st.st_mtime and cached[1] == st.st_size:
        return cached[2]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict) or not data.get("url"):
        data = None
    _report_cache[key] = (st.st_mtime, st.st_size, data)
    return data


def scan_hub(hub: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (classified attempts, run dirs that logged but wrote no report)."""
    attempts: list[dict[str, Any]] = []
    no_report: list[dict[str, Any]] = []
    for root, _dirs, files in os.walk(hub):
        rootp = Path(root)
        rel = str(rootp.relative_to(hub)).replace("\\", "/")
        if "report.json" in files:
            path = rootp / "report.json"
            data = _load_report(path)
            if data is None:
                continue
            rec = classify_report(data)
            rec["run"] = rel
            try:
                rec["ts"] = path.stat().st_mtime
            except OSError:
                rec["ts"] = 0.0
            attempts.append(rec)
        elif ("run.log" in files or "flight.jsonl" in files) and rel != ".":
            has_flight = "flight.jsonl" in files
            has_log = "run.log" in files
            ts = 0.0
            for name in ("flight.jsonl", "run.log"):
                if name not in files:
                    continue
                try:
                    ts = max(ts, (rootp / name).stat().st_mtime)
                except OSError:
                    pass
            no_report.append({"run": rel, "flight": has_flight, "log": has_log, "ts": ts})
    return attempts, no_report


def _claimed_absolute(hub: Path) -> tuple[int | None, str | None]:
    board = hub / "SCOREBOARD.md"
    try:
        text = board.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None, None
    m = re.search(r"HIVE ABSOLUTE\s*=\s*\**\s*(\d+)", text, re.I) or re.search(
        r"absolute\s*(?:passes?|ledger)?\s*[:=]?\s*\**(\d+)\**", text, re.I
    )
    upd = re.search(r"\*\*Updated:\*\*\s*([^\n]+)", text)
    return (int(m.group(1)) if m else None, upd.group(1).strip()[:120] if upd else None)


def _ledger_contradictions(hub: Path) -> dict[str, Any]:
    """Runner-ledger rows that say PASS while their own flags say otherwise."""
    path = hub / "ledger.jsonl"
    total = pass_rows = bad = 0
    examples: list[str] = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {"rows": 0, "pass_rows": 0, "contradicted": 0, "examples": []}
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        total += 1
        if str(row.get("class") or "").upper() != "PASS":
            continue
        pass_rows += 1
        if row.get("empty_required") or str(row.get("advance_blocked") or "").strip() or str(row.get("blocker") or "").strip():
            bad += 1
            if len(examples) < 8:
                examples.append(str(row.get("name") or row.get("url") or "?")[:70])
    return {"rows": total, "pass_rows": pass_rows, "contradicted": bad, "examples": examples}


# --------------------------------------------------------------------------- chart payloads (UI-ready; no PII)


def build_charts(
    *,
    taxonomy: list[dict[str, Any]],
    platforms: list[dict[str, Any]],
    best_by_url_classes: dict[str, int],
    scored_urls: int,
    timeline: list[dict[str, Any]] | None = None,
    crashes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compact series for /hive charts: FAIL Pareto, crashes, daily timeline, platform mix."""
    open_total = sum(int(t.get("open_urls_now") or 0) for t in taxonomy)
    pareto: list[dict[str, Any]] = []
    cum_open = 0
    for row in taxonomy:
        open_n = int(row.get("open_urls_now") or 0)
        if open_n <= 0:
            continue
        cum_open += open_n
        pareto.append(
            {
                "tag": row["tag"],
                "label": row.get("label") or row["tag"],
                "open_urls": open_n,
                "fail_attempts": int(row.get("fail_attempts") or 0),
                "open_share_pct": _pct(open_n, open_total or open_n),
                "cumulative_open_pct": _pct(cum_open, open_total or cum_open),
            }
        )
    pareto = pareto[:14]

    attempt_total = sum(int(r.get("fail_attempts") or 0) for r in taxonomy)
    attempt_pareto: list[dict[str, Any]] = []
    cum_attempt = 0
    for row in sorted(taxonomy, key=lambda r: (-int(r.get("fail_attempts") or 0), r.get("tag") or "")):
        att = int(row.get("fail_attempts") or 0)
        if att <= 0:
            continue
        cum_attempt += att
        attempt_pareto.append(
            {
                "tag": row["tag"],
                "label": row.get("label") or row["tag"],
                "fail_attempts": att,
                "primary_attempts": int(row.get("primary_attempts") or 0),
                "open_urls": int(row.get("open_urls_now") or 0),
                "attempt_share_pct": _pct(att, attempt_total or att),
                "cumulative_attempt_pct": _pct(cum_attempt, attempt_total or cum_attempt),
            }
        )
    attempt_pareto = attempt_pareto[:14]

    pareto_detail = [
        {
            "tag": row["tag"],
            "label": row.get("label") or row["tag"],
            "fail_attempts": int(row.get("fail_attempts") or 0),
            "primary_attempts": int(row.get("primary_attempts") or 0),
            "open_urls_now": int(row.get("open_urls_now") or 0),
            "urls_touched": int(row.get("urls_touched") or 0),
            "share_pct": row.get("share_pct"),
            "top_platforms": row.get("top_platforms") or [],
        }
        for row in taxonomy[:20]
    ]

    url_total = sum(int(p.get("urls") or 0) for p in platforms)
    plat_sorted = sorted(platforms, key=lambda r: (-int(r.get("urls") or 0), r.get("platform") or ""))
    top_plat = plat_sorted[:8]
    rest_urls = max(0, url_total - sum(int(p.get("urls") or 0) for p in top_plat))
    mix_rows = [{"name": p["platform"], "count": int(p["urls"])} for p in top_plat if int(p.get("urls") or 0)]
    if rest_urls:
        mix_rows.append({"name": "Everything else", "count": rest_urls})

    scored_mix = {
        "PASS_STRICT": int(best_by_url_classes.get("PASS_STRICT") or 0),
        "SUBSTANTIAL_NOT_READY": int(best_by_url_classes.get("SUBSTANTIAL_NOT_READY") or 0),
        "FAIL": int(best_by_url_classes.get("FAIL") or 0),
    }
    outcome_rows = [
        {"name": "Strict PASS", "key": "PASS_STRICT", "count": scored_mix["PASS_STRICT"]},
        {"name": "Substantial (not booked)", "key": "SUBSTANTIAL_NOT_READY", "count": scored_mix["SUBSTANTIAL_NOT_READY"]},
        {"name": "FAIL (scored)", "key": "FAIL", "count": scored_mix["FAIL"]},
    ]
    blocked = int(best_by_url_classes.get("BLOCKED") or 0) + int(best_by_url_classes.get("NO_FORM") or 0)
    blocked += int(best_by_url_classes.get("INVALID_NOT_HEADED") or 0) + int(
        best_by_url_classes.get("SAFETY_VIOLATION") or 0
    )
    if blocked:
        outcome_rows.append({"name": "Blocked / no form / invalid", "key": "OTHER", "count": blocked})

    crash = crashes or {}
    crash_rows = [
        {"name": "No report.json", "key": "no_report", "count": int(crash.get("runs_without_report") or 0)},
        {"name": "Browser closed (tag)", "key": "browser_closed", "count": int(crash.get("reports_with_browser_closed") or 0)},
    ]
    tl_rows = list(timeline or [])[-14:]
    for row in tl_rows:
        row.setdefault("crashes", 0)

    return {
        "fail_pareto": {
            "rows": pareto,
            "open_urls_total": open_total,
            "note": "Bars = open URLs still carrying each FAIL tag (not strict PASS). Line = cumulative share.",
        },
        "attempt_pareto": {
            "rows": attempt_pareto,
            "fail_attempts_total": attempt_total,
            "note": "Ranked by FAIL attempt count (all runs), not just open URLs.",
        },
        "pareto_detail": {
            "rows": pareto_detail,
            "note": "Taxonomy table — open URLs vs attempts vs platforms.",
        },
        "platform_mix": {
            "rows": mix_rows,
            "total_urls": url_total,
            "note": "Share of unique URLs in the hub by ATS platform (best attempt per URL).",
        },
        "outcome_mix": {
            "rows": [r for r in outcome_rows if r["count"] > 0],
            "total_urls": sum(r["count"] for r in outcome_rows),
            "scored_urls": scored_urls,
            "note": "Best class per URL — strict PASS is the only booked tier.",
        },
        "crash_counts": {
            "rows": [r for r in crash_rows if r["count"] > 0],
            "total": sum(r["count"] for r in crash_rows),
            "no_report_with_flight": int(crash.get("no_report_with_flight") or 0),
            "no_report_log_only": int(crash.get("no_report_log_only") or 0),
            "examples": crash.get("no_report_examples") or [],
            "note": "Crash/kill signals — dirs that logged but never wrote report.json, plus browser-closed leftovers in reports.",
        },
        "daily_timeline": {
            "rows": tl_rows,
            "note": "ET days — stacked attempts; green tip = at least one strict PASS that day. Red overlay = crash dirs (no report).",
        },
    }


# --------------------------------------------------------------------------- aggregate


def aggregate(attempts: list[dict[str, Any]], no_report: list[dict[str, Any]]) -> dict[str, Any]:
    by_url: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in attempts:
        by_url[norm_url(rec["url"])].append(rec)

    attempt_classes = Counter(rec["class"] for rec in attempts)
    best_by_url: dict[str, dict[str, Any]] = {}
    for url, recs in by_url.items():
        best_by_url[url] = max(recs, key=lambda r: (_RANK.get(r["class"], -1), r["filled"], r["ts"]))
    best_classes = Counter(r["class"] for r in best_by_url.values())

    strict_urls = {u for u, r in best_by_url.items() if r["class"] == "PASS_STRICT"}
    substantial_urls = {u for u, r in best_by_url.items() if r["class"] == "SUBSTANTIAL_NOT_READY"}
    # Scored = a real attempt reached a form on a headed browser (blocked/no-form omitted).
    scored_urls = [u for u, r in best_by_url.items() if r["class"] in ("PASS_STRICT", "SUBSTANTIAL_NOT_READY", "FAIL")]
    scored_attempts = [r for r in attempts if r["class"] in ("PASS_STRICT", "SUBSTANTIAL_NOT_READY", "FAIL")]
    lo, hi = wilson_ci(len(strict_urls & set(scored_urls)), len(scored_urls))

    # Platform table (per-URL best + per-attempt).
    plat: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"attempts": 0, "urls": set(), "strict_urls": set(), "substantial_urls": set(), "fail_urls": set(),
                 "blocked_urls": set(), "elapsed": []}
    )
    for rec in attempts:
        row = plat[rec["platform"]]
        row["attempts"] += 1
        if rec["elapsed_s"] is not None and rec["class"] in ("PASS_STRICT", "SUBSTANTIAL_NOT_READY", "FAIL"):
            row["elapsed"].append(rec["elapsed_s"])
    for url, rec in best_by_url.items():
        row = plat[rec["platform"]]
        row["urls"].add(url)
        bucket = {
            "PASS_STRICT": "strict_urls",
            "SUBSTANTIAL_NOT_READY": "substantial_urls",
            "FAIL": "fail_urls",
        }.get(rec["class"], "blocked_urls")
        row[bucket].add(url)
    rfr_true_by_platform = Counter(r["platform"] for r in attempts if r["class"] == "PASS_STRICT")
    platforms = []
    for name, row in plat.items():
        scored_n = len(row["strict_urls"]) + len(row["substantial_urls"]) + len(row["fail_urls"])
        platforms.append(
            {
                "platform": name,
                "attempts": row["attempts"],
                "urls": len(row["urls"]),
                "strict": len(row["strict_urls"]),
                "substantial_not_ready": len(row["substantial_urls"]),
                "fail": len(row["fail_urls"]),
                "blocked_or_no_form": len(row["blocked_urls"]),
                "strict_rate_pct": _pct(len(row["strict_urls"]), scored_n),
                "substantial_or_better_rate_pct": _pct(
                    len(row["strict_urls"]) + len(row["substantial_urls"]), scored_n
                ),
                "ready_flag_ever_true": rfr_true_by_platform.get(name, 0) > 0,
                "attempts_per_url": round(row["attempts"] / max(1, len(row["urls"])), 1),
                "p50_s": percentile(row["elapsed"], 50),
                "p90_s": percentile(row["elapsed"], 90),
            }
        )
    platforms.sort(key=lambda r: (-r["urls"], r["platform"]))

    # FAIL taxonomy Pareto.
    tag_reports: Counter[str] = Counter()
    tag_primary: Counter[str] = Counter()
    tag_urls: dict[str, set[str]] = defaultdict(set)
    tag_examples: dict[str, list[str]] = defaultdict(list)
    tag_platforms: dict[str, Counter[str]] = defaultdict(Counter)
    failing = [r for r in attempts if r["class"] in ("FAIL", "NO_FORM")]
    for rec in failing:
        for tag in rec["tags"]:
            tag_reports[tag] += 1
            tag_urls[tag].add(norm_url(rec["url"]))
            tag_platforms[tag][rec["platform"]] += 1
        if rec["primary_tag"]:
            tag_primary[rec["primary_tag"]] += 1
            if len(tag_examples[rec["primary_tag"]]) < 3:
                tag_examples[rec["primary_tag"]].append(rec["run"])
    # URLs that are still unresolved (not strict) and carry each tag in their latest attempt.
    open_tag_urls: dict[str, set[str]] = defaultdict(set)
    for url, recs in by_url.items():
        if url in strict_urls:
            continue
        latest = max(recs, key=lambda r: r["ts"])
        for tag in latest["tags"]:
            open_tag_urls[tag].add(url)
    taxonomy = []
    for tag in TAG_PRIORITY:
        if not tag_reports.get(tag):
            continue
        taxonomy.append(
            {
                "tag": tag,
                "label": TAG_LABELS[tag],
                "fail_attempts": tag_reports[tag],
                "primary_attempts": tag_primary.get(tag, 0),
                "share_pct": _pct(tag_reports[tag], len(failing)),
                "urls_touched": len(tag_urls[tag]),
                "open_urls_now": len(open_tag_urls.get(tag, ())),
                "top_platforms": [{"platform": p, "n": n} for p, n in tag_platforms[tag].most_common(3)],
                "example_runs": tag_examples.get(tag, []),
            }
        )
    taxonomy.sort(key=lambda r: (-r["open_urls_now"], -r["fail_attempts"]))

    # Daily timeline (ET).
    days: dict[str, Counter[str]] = defaultdict(Counter)
    for rec in attempts:
        if not rec["ts"]:
            continue
        day = datetime.fromtimestamp(rec["ts"], tz=timezone.utc).astimezone(STATS_TZ).strftime("%Y-%m-%d")
        days[day]["attempts"] += 1
        if rec["class"] == "PASS_STRICT":
            days[day]["strict"] += 1
        elif rec["class"] == "SUBSTANTIAL_NOT_READY":
            days[day]["substantial"] += 1
        elif rec["class"] == "FAIL":
            days[day]["fail"] += 1
        else:
            days[day]["blocked_or_other"] += 1
    for nr in no_report:
        ts = float(nr.get("ts") or 0)
        if not ts:
            continue
        day = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(STATS_TZ).strftime("%Y-%m-%d")
        days[day]["crashes"] += 1
    timeline = [
        {
            "day": d,
            **{k: int(v) for k, v in c.items()},
            "strict_rate_pct": _pct(c["strict"], c["strict"] + c["substantial"] + c["fail"]),
        }
        for d, c in sorted(days.items())
    ][-14:]

    no_report_with_flight = sum(1 for nr in no_report if nr.get("flight"))
    no_report_log_only = sum(1 for nr in no_report if nr.get("log") and not nr.get("flight"))

    # Retry burn + regressions.
    burn = []
    regressions = []
    for url, recs in by_url.items():
        recs_sorted = sorted(recs, key=lambda r: r["ts"])
        seconds = sum(r["elapsed_s"] or 0.0 for r in recs_sorted)
        if len(recs_sorted) >= 3 and url not in strict_urls:
            burn.append(
                {
                    "url": url[:110],
                    "attempts": len(recs_sorted),
                    "best_class": best_by_url[url]["class"],
                    "chrome_minutes": round(seconds / 60.0, 1),
                    "last_tags": recs_sorted[-1]["tags"][:3],
                }
            )
        saw_pass = False
        for rec in recs_sorted:
            if rec["class"] == "PASS_STRICT":
                saw_pass = True
            elif saw_pass and rec["class"] in ("FAIL", "NO_FORM"):
                regressions.append({"url": url[:110], "run": rec["run"], "tags": rec["tags"][:3]})
                break
    burn.sort(key=lambda r: (-r["attempts"], -r["chrome_minutes"]))

    # Chrome-seconds spend.
    spend = Counter()
    for rec in attempts:
        sec = rec["elapsed_s"] or 0.0
        if rec["class"] == "PASS_STRICT":
            spend["pass"] += sec
        elif rec["class"] in ("FAIL", "SUBSTANTIAL_NOT_READY"):
            spend["fail_or_not_ready"] += sec
        else:
            spend["blocked_or_invalid"] += sec
    total_spend = sum(spend.values())

    browser_closed = sum(1 for r in attempts if "BROWSER_CLOSED" in r["tags"])
    latest = max(attempts, key=lambda r: r["ts"], default=None)
    now = time.time()
    strict_list = sorted(
        (
            {"url": best_by_url[u]["url"], "platform": best_by_url[u]["platform"], "run": best_by_url[u]["run"], "filled": best_by_url[u]["filled"]}
            for u in strict_urls
        ),
        key=lambda r: (r["platform"], r["url"]),
    )

    best_class_counts = {c: best_classes.get(c, 0) for c in CLASS_ORDER}
    crash_payload = {
        "runs_without_report": len(no_report),
        "reports_with_browser_closed": browser_closed,
        "no_report_with_flight": no_report_with_flight,
        "no_report_log_only": no_report_log_only,
        "no_report_examples": [str(nr.get("run") or "")[:120] for nr in no_report[:8]],
    }
    charts = build_charts(
        taxonomy=taxonomy,
        platforms=platforms,
        best_by_url_classes=best_class_counts,
        scored_urls=len(scored_urls),
        timeline=timeline,
        crashes=crash_payload,
    )

    return {
        "attempt_classes": {c: attempt_classes.get(c, 0) for c in CLASS_ORDER},
        "best_by_url_classes": {c: best_classes.get(c, 0) for c in CLASS_ORDER},
        "strict_urls": len(strict_urls),
        "substantial_not_ready_urls": len(substantial_urls),
        "scored_urls": len(scored_urls),
        "strict_rate_pct": _pct(len(strict_urls & set(scored_urls)), len(scored_urls)),
        "strict_rate_ci95": [lo, hi],
        "substantial_or_better_rate_pct": _pct(
            len((strict_urls | substantial_urls) & set(scored_urls)), len(scored_urls)
        ),
        "attempt_strict_rate_pct": _pct(
            sum(1 for r in scored_attempts if r["class"] == "PASS_STRICT"), len(scored_attempts)
        ),
        "unique_urls": len(by_url),
        "attempts": len(attempts),
        "attempts_per_url": round(len(attempts) / max(1, len(by_url)), 2),
        "platforms": platforms,
        "taxonomy": taxonomy,
        "timeline": timeline,
        "retry_burn": burn[:12],
        "regressions": regressions[:12],
        "chrome_spend_minutes": {k: round(v / 60.0, 1) for k, v in spend.items()},
        "chrome_wasted_pct": _pct(int(spend["fail_or_not_ready"] + spend["blocked_or_invalid"]), int(total_spend)),
        "crashes": crash_payload,
        "freshness": {
            "latest_report_age_s": int(now - latest["ts"]) if latest and latest["ts"] else None,
            "latest_run": latest["run"] if latest else None,
        },
        "strict_pass_list": strict_list,
        "charts": charts,
    }


def build_payload(hub: Path | None = None, *, hub_name: str | None = None) -> dict[str, Any]:
    t0 = time.time()
    hub = hub or resolve_hub(hub_name)
    if hub is None:
        return {"ok": False, "error": "hub_not_found", "hubs": list_hubs()}
    attempts, no_report = scan_hub(hub)
    agg = aggregate(attempts, no_report)
    claimed, updated = _claimed_absolute(hub)
    ledger = _ledger_contradictions(hub)
    strict = agg["strict_urls"]
    gap = (claimed - strict) if claimed is not None else None
    warnings: list[str] = []
    if claimed is not None and claimed > strict:
        warnings.append(
            f"SCOREBOARD claims {claimed} absolute passes; reports prove {strict} strict "
            f"(headed + ready_for_review). Gap {claimed - strict} is unproven."
        )
    if ledger["contradicted"]:
        warnings.append(
            f"{ledger['contradicted']}/{ledger['pass_rows']} runner-ledger 'PASS' rows carry "
            "empty_required / advance_blocked / blocker flags."
        )
    if agg["crashes"]["runs_without_report"]:
        warnings.append(f"{agg['crashes']['runs_without_report']} run dirs logged but wrote no report.json (crash / kill).")
    if agg["crashes"]["reports_with_browser_closed"]:
        warnings.append(
            f"{agg['crashes']['reports_with_browser_closed']} reports show 'browser/page closed' leftovers (Chrome clash)."
        )
    age = agg["freshness"]["latest_report_age_s"]
    if age is not None and age > 3600:
        warnings.append(f"No new report for {age // 3600}h {age % 3600 // 60}m - fill lanes may be idle.")
    if agg["regressions"]:
        warnings.append(f"{len(agg['regressions'])} URL(s) regressed after a strict PASS (flake or code regression).")
    return {
        "ok": True,
        "generated_at": datetime.now(STATS_TZ).isoformat(timespec="seconds"),
        "scan_ms": int((time.time() - t0) * 1000),
        "hub": hub.name,
        "hubs": list_hubs(),
        "rule": "PASS = headed + ready_for_review + never_submit + not submit_clicked. Nothing else is PASS.",
        "goal_pct": GOAL_PCT,
        "headline": {
            "strict_pass_urls": strict,
            "substantial_not_ready_urls": agg["substantial_not_ready_urls"],
            "scoreboard_claimed_absolute": claimed,
            "scoreboard_updated": updated,
            "claim_minus_proven": gap,
            "strict_rate_pct": agg["strict_rate_pct"],
            "strict_rate_ci95": agg["strict_rate_ci95"],
            "substantial_or_better_rate_pct": agg["substantial_or_better_rate_pct"],
            "bar_note": (
                "ready_for_review is only ever True on Workday reports; non-Workday platforms "
                "cannot reach the strict bar today. Read 'substantial_or_better' as the best "
                "honest upper bound there - it is still NOT a booked PASS."
            ),
            "scored_urls": agg["scored_urls"],
            "goal_gap_pp": round(GOAL_PCT - (agg["strict_rate_pct"] or 0.0), 1),
            "unique_urls": agg["unique_urls"],
            "attempts": agg["attempts"],
            "attempts_per_url": agg["attempts_per_url"],
            "chrome_wasted_pct": agg["chrome_wasted_pct"],
        },
        "ledger_check": ledger,
        "warnings": warnings,
        **{k: v for k, v in agg.items() if k not in ("strict_urls", "substantial_not_ready_urls")},
    }


def cached_payload(hub_name: str | None = None, *, force: bool = False) -> dict[str, Any]:
    key = hub_name or ""
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and not force and now - hit[0] < CACHE_TTL_S:
            return hit[1]
    payload = build_payload(hub_name=hub_name)
    with _cache_lock:
        _cache[key] = (now, payload)
    return payload


if __name__ == "__main__":  # quick CLI: python dashboard/hive_stats.py [hub]
    import sys

    out = build_payload(hub_name=sys.argv[1] if len(sys.argv) > 1 else None)
    print(json.dumps(out, indent=2)[:20000])
