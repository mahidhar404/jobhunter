"""Cover-letter outline HTTP wiring (LLM-free, deterministic, read-only)."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import parse_qs


def _qs(parsed: Any) -> dict[str, list[str]]:
    return parse_qs(getattr(parsed, "query", "") or "")


def _send_txt(handler: Any, text: str, filename: str, *, status: int = 200) -> None:
    raw = text.encode("utf-8")
    handler.send_response(status)
    flush = getattr(handler, "_flush_session_cookie_header", None)
    if callable(flush):
        flush()
    handler.send_header("Content-Type", "text/plain; charset=utf-8")
    handler.send_header("Content-Disposition", f'attachment; filename="{filename}"')
    handler.send_header("Content-Length", str(len(raw)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(raw)


def _title_and_company(parsed: Any) -> tuple[str, str]:
    qs = _qs(parsed)
    title = (qs.get("title") or [""])[0].strip()
    company = (qs.get("company") or [""])[0].strip()
    return title, company


def try_handle_get(handler: Any, parts: list[str], parsed: Any, *, static_dir: Path) -> bool:
    if parts == ["cover-letter"]:
        if handler._reject_if_unauthenticated():
            return True
        page = static_dir / "cover_letter.html"
        if page.is_file():
            handler._send_file(page, "text/html")
        else:
            handler._send_json({"error": "not found"}, 404)
        return True

    if parts in (["api", "cover-letter", "outline"], ["api", "cover-letter", "outline.txt"]):
        if handler._reject_if_unauthenticated():
            return True
        import cover_letter_outline as clo

        title, company = _title_and_company(parsed)
        if not title:
            handler._send_json({"ok": False, "error": "title is required"}, 400)
            return True
        payload = clo.outline_payload(title, company=company)
        if parts[-1] == "outline.txt":
            _send_txt(handler, payload["outline_text"], clo.export_filename(payload["title"]))
        else:
            handler._send_json(payload, 200)
        return True
    return False
