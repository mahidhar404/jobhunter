"""Applicant signals HTTP wiring (read-only). No fcntl, no job-store writes, no LLM.

GET /applicant/signals                                page shell (satellite theme)
GET /api/applicant/signals[/summary]                  counts for all three tools
GET /api/applicant/signals/ghost[?scope=open|active&limit=&min_score=]
GET /api/applicant/signals/skill-calendar[?basis=posted|ingested&weeks=&top=&skill=&scope=]
GET /api/applicant/signals/duplicates[?focus=open|all&limit=]

Data comes from the Market Explorer's cached ``active`` snapshot pool (read-only
``jobs.db`` handle, TTL + stale-while-revalidate), so these pages never take the
write lock and add no extra DB pass.

Auth: authenticated session required. Per-listing rows (ghost, duplicates) are
**owner only** (guest 403, like the Explorer's ``kind=jobs`` export); the skill
calendar and summary are aggregates and guests may read them.
``refresh=1`` is owner-only.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

_PAGE = ("applicant", "signals")
_API = ("api", "applicant", "signals")
_ROUTES = {"summary", "ghost", "skill-calendar", "duplicates"}
_MEMO_KEY = "applicant_signals"


def _qs(parsed: Any) -> dict[str, list[str]]:
    return parse_qs(getattr(parsed, "query", "") or "")


def _first(qs: dict[str, list[str]], key: str, default: str = "") -> str:
    return (qs.get(key) or [default])[0].strip()


def _int(qs: dict[str, list[str]], key: str, default: int, lo: int, hi: int) -> int:
    try:
        v = int(_first(qs, key, str(default)))
    except ValueError:
        v = default
    return max(lo, min(hi, v))


def _pool(handler: Any, qs: dict[str, list[str]], load_data: Callable[[], dict] | None):
    """(snapshot, pool, memo) from the shared Explorer cache, or ``None`` after a 503."""
    import market_stats

    force = _first(qs, "refresh") in ("1", "true", "yes") and not handler._request_is_guest()
    try:
        loader = load_data or market_stats.load_market_data
        return market_stats.cached_entry("active", loader, force=force)
    except Exception as exc:  # noqa: BLE001 - never 500 with a traceback
        handler._send_json({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}, 503)
        return None


def _memoised(memo: dict, key: tuple, build: Callable[[], dict]) -> dict:
    bucket = memo.setdefault(_MEMO_KEY, {})
    if key not in bucket:
        if len(bucket) > 48:  # bound growth from odd query combos
            bucket.clear()
        bucket[key] = build()
    return bucket[key]


def try_handle_get(
    handler: Any,
    parts: list[str],
    parsed: Any,
    *,
    static_dir: Path,
    load_data: Callable[[], dict] | None = None,
) -> bool:
    """True when the path was handled (including auth rejects and errors)."""
    if tuple(parts) == _PAGE:
        if handler._reject_if_unauthenticated():
            return True
        page = static_dir / "applicant_signals.html"
        if page.is_file():
            handler._send_file(page, "text/html")
        else:
            handler._send_json({"error": "not found"}, 404)
        return True

    if tuple(parts[:3]) != _API or len(parts) > 4:
        return False
    route = parts[3] if len(parts) == 4 else "summary"
    if route not in _ROUTES:
        return False
    if handler._reject_if_unauthenticated():
        return True
    if route in ("ghost", "duplicates") and handler._request_is_guest():
        handler._send_json({"error": "forbidden", "role": "guest", "action": "read per-listing signals"}, 403)
        return True

    import applicant_signals as sig

    qs = _qs(parsed)
    got = _pool(handler, qs, load_data)
    if got is None:
        return True
    snap, pool, memo = got
    gen = snap.get("generated_at")
    env = {"ok": True, "generated_at": gen, "stale": bool(snap.get("stale")), "rows_in_pool": len(pool)}

    try:
        if route == "summary":
            body = _memoised(memo, ("summary",), lambda: sig.build_summary(pool))
        elif route == "ghost":
            scope = _first(qs, "scope", "open")
            scope = scope if scope in sig.SCOPES else "open"
            limit = _int(qs, "limit", 50, 1, 200)
            min_score = _int(qs, "min_score", 0, 0, 100)
            body = _memoised(
                memo, ("ghost", scope, limit, min_score),
                lambda: sig.build_ghost_jobs(pool, scope=scope, limit=limit, min_score=min_score),
            )
        elif route == "skill-calendar":
            basis = _first(qs, "basis", "posted")
            basis = basis if basis in ("posted", "ingested") else "posted"
            scope = _first(qs, "scope", "active")
            scope = scope if scope in sig.SCOPES else "active"
            weeks = _int(qs, "weeks", 26, 4, 52)
            top = _int(qs, "top", 12, 1, 40)
            skill = _first(qs, "skill")[:60] or None
            body = _memoised(
                memo, ("cal", basis, scope, weeks, top, skill),
                lambda: sig.build_skill_calendar(
                    pool, weeks=weeks, top=top, basis=basis, skill=skill, scope=scope
                ),
            )
        else:  # duplicates
            focus = _first(qs, "focus", "open")
            focus = focus if focus in ("open", "all") else "open"
            limit = _int(qs, "limit", 150, 1, 400)
            body = _memoised(
                memo, ("dups", focus, limit), lambda: sig.build_duplicates(pool, focus=focus, limit=limit)
            )
    except Exception as exc:  # noqa: BLE001
        handler._send_json({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}, 503)
        return True
    handler._send_json({**env, route.replace("-", "_"): body})
    return True
