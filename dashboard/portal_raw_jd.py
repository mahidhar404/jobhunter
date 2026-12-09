"""GET /api/u/jobs/<id>/description/raw for the portal JD view toggle.

Untouched stored text. The sanitized description route stays in
``http_portal.py``. This module is separate so that route file, still listed
on the open portal-parity claim, is not edited.
"""

from __future__ import annotations

from typing import Any, Callable
from urllib.parse import unquote


def _bad_job_id(job_id: str) -> bool:
    return (
        not job_id
        or "/" in job_id
        or "\\" in job_id
        or ".." in job_id
        or "\x00" in job_id
    )


def try_handle_raw_description(
    handler: Any,
    parts: list[str],
    *,
    db_path: Any = None,
    fetch_description: Callable[[str], tuple[str | None, str]] | None = None,
    origin_allowed: Callable[[str | None, str | None], bool] | None = None,
    catalog_cache: Any = None,
) -> bool:
    """Serve untouched JD text. False when this request is not the raw route."""
    if not (
        len(parts) == 6
        and parts[0:3] == ["api", "u", "jobs"]
        and parts[4] == "description"
        and parts[5] == "raw"
    ):
        return False

    from http_portal import (  # local import: http_portal must not import this module
        _reject_if_origin_blocked,
        _send_portal_json,
        get_portal_user,
    )

    if _reject_if_origin_blocked(handler, origin_allowed):
        return True
    user = get_portal_user(handler, db_path=db_path)
    if user is None:
        _send_portal_json(handler, {"error": "authentication required"}, 401)
        return True

    job_id = unquote(parts[3] or "")
    if _bad_job_id(job_id):
        _send_portal_json(handler, {"error": "bad job id"}, 400)
        return True

    if catalog_cache is None:
        from portal_catalog import get_portal_catalog_cache

        catalog_cache = get_portal_catalog_cache()
    snap, _hit = catalog_cache.get_snapshot(region="all")
    if job_id not in getattr(snap, "job_ids", ()):
        _send_portal_json(handler, {"error": "job not found in shared catalog"}, 404)
        return True
    if fetch_description is None:
        _send_portal_json(
            handler,
            {"ok": True, "id": job_id, "raw": "", "source": "", "chars": 0},
        )
        return True
    raw, source = fetch_description(job_id)
    if raw is None:
        _send_portal_json(handler, {"error": "description not found"}, 404)
        return True
    text = raw if isinstance(raw, str) else str(raw)
    _send_portal_json(
        handler,
        {
            "ok": True,
            "id": job_id,
            "raw": text,
            "source": source or "",
            "chars": len(text),
        },
        prefer_gzip=True,
    )
    return True
