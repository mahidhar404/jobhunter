"""Applicant tools hub + glossary (LLM-free).

GET /tools                              tools index (LLM-free link hub + widgets)
GET /tools/glossary                     glossary page
GET /api/tools/index                    catalog JSON (guest OK)
GET /api/tools/glossary[?q=]            glossary JSON (guest OK)
GET /api/tools/never-submit             fill safety card JSON (guest OK)
POST /api/tools/offer-compare           USD offer compare (compute only; guest OK)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

_PAGES = {
    ("tools",): "tools.html",
    ("tools", "glossary"): "tools_glossary.html",
}


def _qs(parsed: Any) -> dict[str, list[str]]:
    return parse_qs(getattr(parsed, "query", "") or "")


def _q1(qs: dict[str, list[str]], key: str, default: str = "") -> str:
    return (qs.get(key) or [default])[0].strip()


def try_handle_get(
    handler: Any,
    parts: list[str],
    parsed: Any,
    *,
    static_dir: Path,
) -> bool:
    page = _PAGES.get(tuple(parts))
    if page is not None:
        if handler._reject_if_unauthenticated():
            return True
        path = static_dir / page
        if path.is_file():
            handler._send_file(path, "text/html")
        else:
            handler._send_json({"error": "not found"}, 404)
        return True

    if parts == ["api", "tools", "glossary"]:
        if handler._reject_if_unauthenticated():
            return True
        import applicant_glossary as ag

        qs = _qs(parsed)
        handler._send_json(ag.build_payload(query=_q1(qs, "q")))
        return True

    if parts == ["api", "tools", "index"]:
        if handler._reject_if_unauthenticated():
            return True
        import tools_index as ti

        handler._send_json(ti.build_index_payload())
        return True

    if parts == ["api", "tools", "never-submit"]:
        if handler._reject_if_unauthenticated():
            return True
        import never_submit_card as nsc

        handler._send_json(nsc.build_card())
        return True

    return False


def try_handle_post(handler: Any, parts: list[str], payload: dict | None) -> bool:
    if parts != ["api", "tools", "offer-compare"]:
        return False
    if handler._reject_if_unauthenticated():
        return True
    import offer_compare as oc

    body = payload if isinstance(payload, dict) else {}
    offers = body.get("offers")
    if offers is None:
        handler._send_json({"ok": False, "error": "offers array required"}, 400)
        return True
    try:
        handler._send_json(oc.compare_offers(offers))
    except TypeError as exc:
        handler._send_json({"ok": False, "error": str(exc)}, 400)
    return True
