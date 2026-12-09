"""GET /api/system-health — owner-or-guest reject; no fcntl."""

from __future__ import annotations

import hashlib
import json
from typing import Any
from urllib.parse import parse_qs

_PRIVATE_REVALIDATE = "private, max-age=0, must-revalidate"
_VARY_ENCODING_COOKIE = "Accept-Encoding, Cookie"


def revalidate_headers(etag: str) -> dict[str, str]:
    return {
        "ETag": etag,
        "Cache-Control": _PRIVATE_REVALIDATE,
        "Vary": _VARY_ENCODING_COOKIE,
    }


def etag_matches(handler: Any, etag: str) -> bool:
    """True when If-None-Match lists this validator (strong or weak)."""
    hdrs = getattr(handler, "headers", None)
    if hdrs is None or not etag:
        return False
    try:
        inm = str(hdrs.get("If-None-Match") or "").strip()
    except Exception:
        return False
    if not inm:
        return False
    if inm == "*":
        return True
    target = etag.strip()
    target_weak = target[2:] if target.startswith("W/") else target
    for part in inm.split(","):
        token = part.strip()
        if not token:
            continue
        token_weak = token[2:] if token.startswith("W/") else token
        if token == target or token_weak == target_weak:
            return True
    return False


def entity_etag(payload: Any) -> tuple[bytes, str]:
    body = json.dumps(payload, sort_keys=True).encode()
    digest = hashlib.blake2s(body, digest_size=16).hexdigest()
    return body, f'"{digest}"'


def send_revalidated_json(handler: Any, payload: Any, status: int = 200) -> None:
    """Send JSON with an ETag. A matching If-None-Match on 200 is 304, no body.

    ``fresh`` callers must compute ``payload`` before this runs. A handler whose
    ``_send_json`` does not accept cache kwargs still receives the payload.
    """
    body, etag = entity_etag(payload)
    headers = revalidate_headers(etag)
    code = 304 if status == 200 and etag_matches(handler, etag) else status
    out_body = b"" if code == 304 else body
    out_obj = None if code == 304 else payload
    try:
        handler._send_json(out_obj, code, headers=headers, body_bytes=out_body)
    except TypeError:
        handler._send_json(payload, status)


def try_handle_get(handler: Any, parts: list[str], parsed: Any = None) -> bool:
    if parts != ["api", "system-health"]:
        return False
    if handler._reject_if_unauthenticated() or handler._reject_if_guest():
        return True
    qs = parse_qs(getattr(parsed, "query", None) or "")
    fresh = (qs.get("fresh") or ["0"])[0].strip().lower() in ("1", "true", "yes")
    try:
        from system_health import collect_system_health

        payload = collect_system_health(use_cache=not fresh)
    except Exception as e:
        send_revalidated_json(
            handler, {"ok": False, "error": str(e)[:300]}, 500
        )
        return True
    send_revalidated_json(handler, payload)
    return True
