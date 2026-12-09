"""Applicant dashboard hub — checklist, ATS difficulty, aging, filter presets.

GET /applicant/dashboard              satellite HTML (authenticated)
GET /api/applicant/dashboard          JSON snapshot (owner; guest 403 — names pipeline jobs)
GET /api/applicant/filter-presets     preset store (owner; guest 403 — owner mirror)
POST /api/applicant/filter-presets    owner persist
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import applicant_dashboard as ad
import ops_filter_presets as ofp


def _qs(parsed: Any) -> dict[str, list[str]]:
    return parse_qs(getattr(parsed, "query", "") or "")


def _q1(qs: dict[str, list[str]], key: str, default: str = "") -> str:
    return (qs.get(key) or [default])[0].strip()


def _presets_public(store: dict[str, Any]) -> dict[str, Any]:
    return {
        **store,
        "ok": True,
        "source": "owner",
        "local_storage_key": ofp.STORAGE_KEY,
    }


def try_handle_get(
    handler: Any,
    parts: list[str],
    parsed: Any,
    *,
    static_dir: Path,
    read_jobs: Callable[[], dict] | None = None,
) -> bool:
    if parts == ["applicant", "dashboard"]:
        if handler._reject_if_unauthenticated():
            return True
        path = static_dir / "applicant_dashboard.html"
        if path.is_file():
            handler._send_file(path, "text/html")
        else:
            handler._send_json({"error": "not found"}, 404)
        return True

    if parts == ["api", "applicant", "dashboard"]:
        if handler._reject_if_unauthenticated():
            return True
        gate = getattr(handler, "_reject_if_guest", None)
        if callable(gate) and gate("read applicant dashboard"):
            return True
        qs = _qs(parsed)
        force = _q1(qs, "refresh") in ("1", "true", "yes")
        payload = ad.cached_payload(
            scope=_q1(qs, "scope", "pipeline") or "pipeline",
            force=force,
            read_jobs=read_jobs,
        )
        handler._send_json(payload, 200 if payload.get("ok") else 503)
        return True

    if parts == ["api", "applicant", "filter-presets"]:
        if handler._reject_if_unauthenticated():
            return True
        gate = getattr(handler, "_reject_if_guest", None)
        if callable(gate) and gate("read filter presets"):
            return True
        handler._send_json(_presets_public(ofp.load_presets()))
        return True

    return False


def try_handle_post(
    handler: Any,
    parts: list[str],
    payload: dict | None,
) -> bool:
    if parts != ["api", "applicant", "filter-presets"]:
        return False
    if handler._reject_if_not_owner("save ops filter presets"):
        return True
    if not isinstance(payload, dict):
        handler._send_json({"ok": False, "error": "expected JSON object"}, 400)
        return True
    try:
        saved = ofp.save_presets(payload)
    except ValueError as exc:
        handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True
    handler._send_json(_presets_public(saved))
    return True
