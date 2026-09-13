"""Continuous-poll orchestrator: OFF → CATCHUP → POLLING (Discover merge).

Pure helpers + on-disk state. Dashboard server owns process start/stop and
Discover catch-up launch; continuous_poll owns yield + per-batch pipeline.
"""
from __future__ import annotations

import json
import math
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

_orch_lock = threading.Lock()

ORCHESTRATOR_VERSION = 1
STATES = frozenset({"off", "catchup", "polling"})

# Missing history must NOT invent Discover-max lookback (168h). Prefer a short
# lean window so first/ON-without-stamp catch-up stays cheap.
DEFAULT_NO_HISTORY_GAP_HOURS = 2.0

# Catch-up must not strand coverage forever.
# Soft/stale: no live Discover ownership → heal + lean poll (default 45m).
# Hard: even while Discover runs → force-finish + lean poll (default 360m).
DEFAULT_CATCHUP_STALE_MINUTES = 45.0
DEFAULT_CATCHUP_SOFT_TIMEOUT_MIN = DEFAULT_CATCHUP_STALE_MINUTES
DEFAULT_CATCHUP_HARD_TIMEOUT_MIN = 360.0


def merge_enabled() -> bool:
    """Feature flag — default ON for the merge branch."""
    raw = (os.environ.get("JOBHUNTER_POLL_DISCOVER_MERGE") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def independent_discover_allowed() -> bool:
    """When merge is on, independent Discover scrape is product-disabled."""
    if not merge_enabled():
        return True
    raw = (os.environ.get("JOBHUNTER_ALLOW_INDEPENDENT_DISCOVER") or "0").strip().lower()
    return raw in ("1", "true", "yes", "on")


def default_orchestrator() -> dict[str, Any]:
    return {
        "version": ORCHESTRATOR_VERSION,
        "intent": "off",
        "state": "off",
        "last_poll_stopped_at": None,
        "catchup_started_at": None,
        "catchup_completed_at": None,
        "gap_hours": None,
        "catchup_lookback_days": None,
        "catchup_run_id": None,
        "catchup_timeout_reason": None,
        "feature_flag": merge_enabled(),
        "updated_at": None,
    }


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_orchestrator(path: Path) -> dict[str, Any]:
    with _orch_lock:
        if not path.is_file():
            return default_orchestrator()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return default_orchestrator()
        if not isinstance(raw, dict):
            return default_orchestrator()
        out = default_orchestrator()
        out.update({k: raw.get(k, out.get(k)) for k in out})
        if out.get("state") not in STATES:
            out["state"] = "off"
        if out.get("intent") not in ("on", "off"):
            out["intent"] = "off"
        out["feature_flag"] = merge_enabled()
        return out


def write_orchestrator(path: Path, data: dict[str, Any]) -> dict[str, Any]:
    payload = default_orchestrator()
    payload.update(data or {})
    payload["version"] = ORCHESTRATOR_VERSION
    payload["feature_flag"] = merge_enabled()
    payload["updated_at"] = _now_iso()
    if payload.get("state") not in STATES:
        payload["state"] = "off"
    with _orch_lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
    return payload


def parse_iso(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def no_history_gap_hours() -> float:
    """Small default when no OFF/tick/discover stamp exists — never invent 168h."""
    raw = os.environ.get("JOBHUNTER_POLL_CATCHUP_NO_HISTORY_HOURS")
    if raw is None or not str(raw).strip():
        # Legacy env: keep honoring if set, else small default (not 7d).
        legacy = os.environ.get("JOBHUNTER_POLL_CATCHUP_FIRST_ON_HOURS")
        if legacy is not None and str(legacy).strip():
            try:
                return max(0.0, float(legacy))
            except ValueError:
                pass
        return float(DEFAULT_NO_HISTORY_GAP_HOURS)
    try:
        return max(0.0, float(raw))
    except ValueError:
        return float(DEFAULT_NO_HISTORY_GAP_HOURS)


def resolve_gap_anchor(
    *,
    last_poll_stopped_at: str | None = None,
    last_coverage_off_at: str | None = None,
    last_poll_tick_at: str | None = None,
    last_discover_finished_at: str | None = None,
) -> tuple[str | None, str]:
    """Pick the best coverage-off / last-activity stamp for catch-up gap.

    Preference order (first parseable wins):
      1. last_poll_stopped_at (orchestrator OFF stamp)
      2. last_coverage_off_at (alias / alternate OFF marker)
      3. last successful poll tick (continuous_poll_state)
      4. last discover finished_at (checkpoint / last_run)

    Returns ``(iso_stamp_or_None, source_label)``.
    """
    for label, stamp in (
        ("last_poll_stopped_at", last_poll_stopped_at),
        ("last_coverage_off_at", last_coverage_off_at),
        ("last_poll_tick_at", last_poll_tick_at),
        ("last_discover_finished_at", last_discover_finished_at),
    ):
        if parse_iso(stamp) is not None:
            return str(stamp), label
    return None, "none"


def latest_iso(*stamps: str | None) -> str | None:
    """Return the chronologically latest parseable ISO stamp (or None)."""
    best: datetime | None = None
    best_raw: str | None = None
    for stamp in stamps:
        dt = parse_iso(stamp)
        if dt is None:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if best is None or dt > best:
            best = dt
            best_raw = str(stamp)
    return best_raw


def gap_hours_since(
    last_stopped_at: str | None,
    *,
    now: datetime | None = None,
    fallback_hours: float | None = None,
) -> float:
    """Hours since last coverage activity stamp.

    Missing stamp → ``fallback_hours`` or ``no_history_gap_hours()`` (small),
    never an invented Discover-max 168h window.
    """
    now = now or datetime.now(timezone.utc)
    dt = parse_iso(last_stopped_at)
    if dt is None:
        if fallback_hours is not None:
            return float(fallback_hours)
        return float(no_history_gap_hours())
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    hours = max(0.0, (now - dt).total_seconds() / 3600.0)
    return hours


def catchup_lookback_days(
    gap_hours: float,
    *,
    cap_days: int | None = None,
    floor_days: int = 1,
) -> int:
    """Map off-duration to day lookback; cap at Discover adaptive ceiling."""
    if cap_days is None:
        try:
            cap_days = int(os.environ.get("JOBHUNTER_DISCOVERY_RECENCY_CAP_DAYS") or 10)
        except ValueError:
            cap_days = 10
    cap_days = max(7, min(10, int(cap_days)))  # Discover existing 7–10d band
    # Day-granularity scrapers: ceil hours/24, at least floor_days.
    days = max(floor_days, int(math.ceil(max(0.0, float(gap_hours)) / 24.0)))
    # Sub-day off still gets 1d (minimum practical for Built In / Adzuna days filters).
    if gap_hours > 0 and days < 1:
        days = 1
    return int(min(days, cap_days))


def plan_start(
    orch: dict[str, Any],
    *,
    now: datetime | None = None,
    incomplete_checkpoint: bool = False,
    history: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Decide CATCHUP vs POLLING when user turns coverage ON.

    ``history`` may supply alternate stamps when orch lacks ``last_poll_stopped_at``:
      - last_coverage_off_at
      - last_poll_tick_at
      - last_discover_finished_at
    """
    now = now or datetime.now(timezone.utc)
    if not merge_enabled():
        return {
            "action": "polling",
            "reason": "merge_flag_off",
            "gap_hours": None,
            "catchup_lookback_days": None,
            "gap_anchor": None,
        }
    hist = history if isinstance(history, dict) else {}
    stamp, anchor = resolve_gap_anchor(
        last_poll_stopped_at=orch.get("last_poll_stopped_at"),
        last_coverage_off_at=hist.get("last_coverage_off_at") or orch.get("last_coverage_off_at"),
        last_poll_tick_at=hist.get("last_poll_tick_at"),
        last_discover_finished_at=hist.get("last_discover_finished_at"),
    )
    gap = gap_hours_since(stamp, now=now)
    lookback = catchup_lookback_days(gap)
    try:
        from poll_units import auto_catchup_allowed

        allowed, why = auto_catchup_allowed(now)
    except Exception:
        allowed, why = True, "off_duration"
    if not allowed:
        return {
            "action": "polling",
            "reason": f"catchup_deferred_{why}",
            "gap_hours": round(gap, 3),
            "catchup_lookback_days": lookback,
            "gap_anchor": anchor,
        }
    return {
        "action": "catchup",
        "reason": "incomplete_checkpoint" if incomplete_checkpoint else "off_duration",
        "gap_hours": round(gap, 3),
        "catchup_lookback_days": lookback,
        "gap_anchor": anchor,
    }


def mark_intent_on_catchup(
    path: Path,
    *,
    gap_hours: float,
    lookback_days: int,
    run_id: str | None = None,
) -> dict[str, Any]:
    orch = read_orchestrator(path)
    orch.update({
        "intent": "on",
        "state": "catchup",
        "gap_hours": gap_hours,
        "catchup_lookback_days": lookback_days,
        "catchup_started_at": _now_iso(),
        "catchup_run_id": run_id,
    })
    return write_orchestrator(path, orch)


def mark_catchup_done_polling(path: Path) -> dict[str, Any]:
    orch = read_orchestrator(path)
    orch.update({
        "intent": "on",
        "state": "polling",
        "catchup_completed_at": _now_iso(),
    })
    return write_orchestrator(path, orch)


def catchup_soft_timeout_minutes() -> float:
    """Alias of ``catchup_stale_minutes`` (stranded catch-up soft heal)."""
    return catchup_stale_minutes()


def catchup_hard_timeout_minutes() -> float:
    raw = os.environ.get("JOBHUNTER_CATCHUP_HARD_TIMEOUT_MIN")
    if raw is None or not str(raw).strip():
        return float(DEFAULT_CATCHUP_HARD_TIMEOUT_MIN)
    try:
        soft = catchup_stale_minutes()
        # 0 soft = timer disabled → still allow explicit hard ceiling.
        return max(float(soft) if soft > 0 else 0.0, float(raw))
    except ValueError:
        return float(DEFAULT_CATCHUP_HARD_TIMEOUT_MIN)


def catchup_elapsed_minutes(
    orch: dict[str, Any],
    *,
    now: datetime | None = None,
) -> float | None:
    """Minutes since catchup_started_at, or None if not in catch-up / unstamped."""
    if (orch.get("state") or "") != "catchup":
        return None
    return _age_minutes(orch.get("catchup_started_at"), now=now)


def catchup_should_timeout(
    orch: dict[str, Any],
    *,
    discovery_live: bool = False,
    checkpoint: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> tuple[bool, str | None]:
    """Thin wrapper around ``should_force_polling_heal`` (+ hard live timeout)."""
    should, reason = should_force_polling_heal(
        orch,
        checkpoint,
        discovery_running=discovery_live,
        now=now,
    )
    if should:
        return True, reason
    return False, None


def mark_catchup_timed_out_polling(
    path: Path,
    *,
    reason: str | None = None,
) -> dict[str, Any]:
    """Force CATCHUP → POLLING after timeout/heal (intent stays on)."""
    orch = read_orchestrator(path)
    orch.update({
        "intent": "on",
        "state": "polling",
        "catchup_completed_at": _now_iso(),
        "catchup_timeout_reason": reason,
        "catchup_run_id": None,
    })
    return write_orchestrator(path, orch)


def mark_polling(path: Path) -> dict[str, Any]:
    orch = read_orchestrator(path)
    orch.update({"intent": "on", "state": "polling"})
    return write_orchestrator(path, orch)


def mark_off(path: Path, *, stopped_at: str | None = None) -> dict[str, Any]:
    orch = read_orchestrator(path)
    orch.update({
        "intent": "off",
        "state": "off",
        "last_poll_stopped_at": stopped_at or _now_iso(),
        "catchup_run_id": None,
    })
    return write_orchestrator(path, orch)


def catchup_stale_minutes() -> float:
    """Minutes before stranded catch-up / incomplete merge forces polling.

    ``JOBHUNTER_CATCHUP_STALE_MINUTES=0`` disables the timer heal.
    """
    raw = os.environ.get("JOBHUNTER_CATCHUP_STALE_MINUTES")
    if raw is None or not str(raw).strip():
        return float(DEFAULT_CATCHUP_STALE_MINUTES)
    try:
        return max(0.0, float(raw))
    except ValueError:
        return float(DEFAULT_CATCHUP_STALE_MINUTES)


def _age_minutes(stamp: str | None, *, now: datetime | None = None) -> float | None:
    dt = parse_iso(stamp)
    if dt is None:
        return None
    now = now or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max(0.0, (now - dt).total_seconds() / 60.0)


def incomplete_checkpoint_age_minutes(
    checkpoint: dict[str, Any] | None,
    *,
    now: datetime | None = None,
) -> float | None:
    """Age of an incomplete/completing/running checkpoint (updated_at preferred)."""
    if not isinstance(checkpoint, dict):
        return None
    if checkpoint.get("status") not in ("incomplete", "completing", "running"):
        return None
    for key in ("updated_at", "started_at", "run_id"):
        age = _age_minutes(checkpoint.get(key), now=now)
        if age is not None:
            return age
    return None


def should_force_polling_heal(
    orch: dict[str, Any],
    checkpoint: dict[str, Any] | None = None,
    *,
    discovery_running: bool = False,
    now: datetime | None = None,
    stale_minutes: float | None = None,
) -> tuple[bool, str]:
    """Whether stranded catch-up / incomplete merge must force lean polling.

    Soft timer (``catchup_stale_minutes``, 0=disabled): only when Discover is
    *not* live-owning. Hard timer (``catchup_hard_timeout_minutes``): also
    fires while Discover is live so a hung catch-up cannot strand forever.
    """
    if not merge_enabled():
        return False, "merge_flag_off"
    now = now or datetime.now(timezone.utc)
    orch = orch if isinstance(orch, dict) else {}
    intent_on = (orch.get("intent") == "on") or (orch.get("state") == "catchup")
    if not intent_on:
        return False, "intent_off"

    # Hard ceiling applies even while Discover is live (force-finish path).
    if orch.get("state") == "catchup" and discovery_running:
        hard = catchup_hard_timeout_minutes()
        age = _age_minutes(orch.get("catchup_started_at"), now=now)
        if hard > 0 and age is not None and age >= hard:
            return True, "hard_timeout_live_catchup"
        return False, "discovery_running"

    if discovery_running:
        return False, "discovery_running"

    limit = catchup_stale_minutes() if stale_minutes is None else float(stale_minutes)
    if limit <= 0:
        return False, "timer_disabled"

    if orch.get("state") == "catchup":
        age = _age_minutes(orch.get("catchup_started_at"), now=now)
        # Missing start stamp still heals when an incomplete ck is also stale,
        # or when catch-up has no stamp (corrupt / crashed mid-flight).
        if age is not None and age >= limit:
            return True, "stale_catchup_state"
        if age is None:
            ck_age = incomplete_checkpoint_age_minutes(checkpoint, now=now)
            if ck_age is None or ck_age >= limit:
                return True, "catchup_missing_start"

    ck_age = incomplete_checkpoint_age_minutes(checkpoint, now=now)
    if ck_age is not None and ck_age >= limit:
        # Incomplete merge / stranded scrape left on disk while intent stays ON.
        return True, "stale_incomplete_checkpoint"

    return False, "ok"


def status_fields(orch: dict[str, Any]) -> dict[str, Any]:
    elapsed = catchup_elapsed_minutes(orch)
    return {
        "orchestrator_state": orch.get("state") or "off",
        "orchestrator_intent": orch.get("intent") or "off",
        "catchup": (orch.get("state") == "catchup"),
        "gap_hours": orch.get("gap_hours"),
        "catchup_lookback_days": orch.get("catchup_lookback_days"),
        "catchup_started_at": orch.get("catchup_started_at"),
        "catchup_completed_at": orch.get("catchup_completed_at"),
        "catchup_run_id": orch.get("catchup_run_id"),
        "catchup_elapsed_min": None if elapsed is None else round(elapsed, 1),
        "catchup_soft_timeout_min": catchup_soft_timeout_minutes(),
        "catchup_hard_timeout_min": catchup_hard_timeout_minutes(),
        "catchup_timeout_reason": orch.get("catchup_timeout_reason"),
        "merge_enabled": merge_enabled(),
        "independent_discover_allowed": independent_discover_allowed(),
    }
