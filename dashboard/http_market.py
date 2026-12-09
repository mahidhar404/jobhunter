"""Market-intel HTTP wiring (read-only). No fcntl, no writes, no outbound.

GET /market                    -> static/market.html (shell only; any authenticated session, guests included)
GET /api/market/intel[?refresh=1]

Intel JSON is owner-only (guest 403). No outbound network. Cross-link: Market Explorer
is ``/market/explore`` (optional RSS when ``JH_MARKET_NEWS=1``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import parse_qs


def try_handle_get(handler: Any, parts: list[str], parsed: Any, *, static_dir: Path) -> bool:
    if parts == ["market"]:
        if handler._reject_if_unauthenticated():
            return True
        page = static_dir / "market.html"
        if page.is_file():
            handler._send_file(page, "text/html")
        else:
            handler._send_json({"error": "not found"}, 404)
        return True
    if parts == ["api", "market", "intel"]:
        if handler._reject_if_unauthenticated() or handler._reject_if_guest(action="read market intel"):
            return True
        import market_intel

        qs = parse_qs(getattr(parsed, "query", "") or "")
        force = (qs.get("refresh") or ["0"])[0] in ("1", "true", "yes")
        payload = market_intel.cached_payload(force=force)
        handler._send_json(payload, 200 if payload.get("ok") else 503)
        return True
    return False
