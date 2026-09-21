#!/usr/bin/env python3
"""Apply live Adzuna-safe fixes: redact gate secrets, unstick term idx, respawn poll.

Keeps continuous_poll_enabled sticky On. Does not touch PartyRock / credentials.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
STATE = LOGS / "continuous_poll_state.json"
GATE = LOGS / "adzuna_us_fetch_gate.json"
ENABLED = LOGS / "continuous_poll_enabled.json"
WATCH = LOGS / "adzuna_watch_20260914.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def redact_gate() -> dict:
    from continuous_poll import _redact_adzuna_circuit_reason

    raw = json.loads(GATE.read_text(encoding="utf-8")) if GATE.is_file() else {}
    if not isinstance(raw, dict):
        raw = {}
    before = str(raw.get("circuit_reason") or "")
    raw["circuit_reason"] = _redact_adzuna_circuit_reason(before or None)
    # Drop expired circuit stamp noise; keep claimed_at / min_gap for rate limit.
    until = raw.get("circuit_open_until")
    # leave until as-is (already expired)
    GATE.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    return {
        "had_raw_secret": ("app_key=" in before and "REDACTED" not in before.upper()),
        "reason_sample": str(raw.get("circuit_reason") or "")[:160],
        "circuit_open_until": until,
        "claimed_at": raw.get("claimed_at"),
        "min_gap_s": raw.get("min_gap_s"),
    }


def unstick_term_idx() -> dict:
    """Stuck live idx=5 (applied scientist). Advance to 6 so K=12 resumes."""
    import continuous_poll as cp

    before_holder = {"v": None}
    after_holder = {"v": None}

    def _mutate(state: dict) -> None:
        before = int(state.get("adzuna_term_idx") or 0)
        after = 6 if before == 5 else before
        state["adzuna_term_idx"] = after
        before_holder["v"] = before
        after_holder["v"] = after

    cp._with_state_lock(STATE, save=True, fn=_mutate)
    return {
        "adzuna_term_idx_before": before_holder["v"],
        "adzuna_term_idx_after": after_holder["v"],
    }


def ensure_poll_on() -> bool:
    payload = {"enabled": True, "updated_at": _now()}
    if ENABLED.is_file():
        try:
            cur = json.loads(ENABLED.read_text(encoding="utf-8"))
            if isinstance(cur, dict) and cur.get("enabled") is True:
                return True
        except json.JSONDecodeError:
            pass
    ENABLED.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return True


def respawn_poll() -> dict:
    from jobhunter.platform.spawn import terminate_pid
    from jobhunter.roles import read_role, is_alive

    ensure_poll_on()
    role = read_role("poll") or {}
    pid = int(role.get("pid") or 0)
    killed = False
    if pid > 0:
        killed = bool(terminate_pid(pid, graceful_s=8.0))
    # Supervisor should respawn; wait for a live heartbeat.
    alive = False
    new_pid = None
    for _ in range(40):
        time.sleep(1.0)
        if is_alive("poll"):
            alive = True
            new_pid = (read_role("poll") or {}).get("pid")
            break
    return {
        "old_pid": pid,
        "killed": killed,
        "alive_after": alive,
        "new_pid": new_pid,
        "poll_enabled": json.loads(ENABLED.read_text(encoding="utf-8")).get("enabled"),
    }


def write_watch(gate_info: dict, term_info: dict, respawn: dict) -> None:
    from poll_units import ADZUNA_CONTINUOUS_TERMS, INTERVAL_ADZUNA_TERM_S

    next_term = ADZUNA_CONTINUOUS_TERMS[int(term_info["adzuna_term_idx_after"]) % len(ADZUNA_CONTINUOUS_TERMS)]
    payload = {
        "created_at": _now(),
        "goal": "Adzuna K=12 term rotation resumes; 45m gate; 60m 503 circuit; no secret leak",
        "expect_next_term": next_term,
        "expect_not_stuck_on": "applied scientist",
        "interval_s": INTERVAL_ADZUNA_TERM_S,
        "gate": gate_info,
        "term": term_info,
        "respawn": respawn,
        "watch_checks": [
            "adzuna_term_idx advances after each successful claim",
            "listing search_term rotates across ADZUNA_CONTINUOUS_TERMS",
            "circuit_reason never contains raw app_id/app_key",
            "poll enabled stays true",
            "calls/day stay near budget (~45 poll + discover headroom)",
        ],
    }
    WATCH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    sys.path.insert(0, str(ROOT))
    gate_info = redact_gate()
    term_info = unstick_term_idx()
    respawn = respawn_poll()
    write_watch(gate_info, term_info, respawn)
    print(json.dumps({
        "gate": gate_info,
        "term": term_info,
        "respawn": respawn,
        "watch": str(WATCH),
    }, indent=2))
    return 0 if respawn.get("alive_after") and respawn.get("poll_enabled") else 1


if __name__ == "__main__":
    raise SystemExit(main())
