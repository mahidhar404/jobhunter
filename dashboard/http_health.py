"""HEAD/GET /api/build and /api/health. No auth. No fcntl.

Probes (curl -I, Tailscale Serve, portproxy) expect the same resource as GET
and a JSON Content-Length with an empty HEAD body.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any


def _head_json(handler: Any, body: bytes) -> None:
    handler.send_response(200)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()


def build_probe_bytes(dashboard_build_info: Callable[[], dict]) -> bytes:
    return json.dumps(dashboard_build_info()).encode()


def health_probe_bytes() -> bytes:
    from jobhunter.health import health_payload

    return json.dumps(health_payload(role="web")).encode()


def handle_head_probe(
    handler: Any,
    parts: list[str],
    dashboard_build_info: Callable[[], dict],
) -> bool:
    """Serve HEAD /api/build or /api/health. True when handled."""
    if parts == ["api", "build"]:
        _head_json(handler, build_probe_bytes(dashboard_build_info))
        return True
    if parts == ["api", "health"]:
        _head_json(handler, health_probe_bytes())
        return True
    return False


def handle_get_build(handler: Any, dashboard_build_info: Callable[[], dict]) -> None:
    handler._send_json(dashboard_build_info())


def handle_get_health(handler: Any) -> None:
    from jobhunter import roles as _jh_roles
    from jobhunter.health import health_payload

    try:
        _jh_roles.write_heartbeat("web")
    except Exception:
        pass
    handler._send_json(health_payload(role="web"))
