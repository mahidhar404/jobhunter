"""Hive analytics HTTP wiring (read-only). No fcntl, no writes.

GET /api/hive/stats      [?hub=<orch_dir>][&refresh=1]   honest hive scoreboard JSON
GET /api/hive/analytics  [?hub=<orch_dir>][&refresh=1]   alias of /api/hive/stats
GET /hive                                           standalone analytics page

Owner-only (guests rejected): payload names ATS employers and run paths.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

_HIVE_ASSETS = {
    "hive_viz.js": "application/javascript",
}


def _hive_json(handler: Any, parsed: Any) -> None:
    import hive_stats

    qs = parse_qs(getattr(parsed, "query", "") or "")
    hub = (qs.get("hub") or [None])[0]
    refresh = (qs.get("refresh") or ["0"])[0] in ("1", "true", "yes")
    if hub and hive_stats.resolve_hub(hub) is None:
        handler._send_json({"ok": False, "error": "unknown_hub", "hubs": hive_stats.list_hubs()}, 404)
        return
    payload = hive_stats.cached_payload(hub, force=refresh)
    handler._send_json(payload, 200 if payload.get("ok") else 404)


def try_handle_get(handler: Any, parts: list[str], parsed: Any, *, static_dir: Path) -> bool:
    if len(parts) == 3 and parts[:2] == ["hive", "assets"]:
        ctype = _HIVE_ASSETS.get(parts[2])
        path = static_dir / parts[2] if ctype else None
        if ctype and path is not None and path.is_file():
            handler._send_file(path, ctype)
        else:
            handler._send_json({"error": "not found"}, 404)
        return True
    if parts in (["api", "hive", "stats"], ["api", "hive", "analytics"]):
        if handler._reject_if_unauthenticated() or handler._reject_if_guest(action="read hive analytics"):
            return True
        _hive_json(handler, parsed)
        return True
    if parts == ["hive"]:
        if handler._reject_if_unauthenticated() or handler._reject_if_guest(action="read hive analytics"):
            return True
        page = static_dir / "hive.html"
        if page.is_file():
            handler._send_file(page, "text/html")
        else:
            handler._send_json({"error": "not found"}, 404)
        return True
    return False
