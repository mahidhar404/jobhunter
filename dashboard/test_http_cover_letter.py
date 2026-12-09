"""HTTP wiring tests for cover-letter outline routes."""

from __future__ import annotations

import io
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import http_cover_letter  # noqa: E402


class _RouteHandler:
    def __init__(self, *, authed: bool = True):
        self.authed = authed
        self.json_calls: list[tuple] = []
        self.files: list[tuple] = []
        self.code: int | None = None
        self.headers: dict[str, str] = {}
        self.wfile = io.BytesIO()

    def _reject_if_unauthenticated(self) -> bool:
        if not self.authed:
            self._send_json({"error": "login required"}, 401)
            return True
        return False

    def _send_json(self, body, status=200, headers=None):
        self.json_calls.append((status, body, headers or {}))

    def _send_file(self, path, content_type):
        self.files.append((path, content_type))

    def send_response(self, code):
        self.code = code

    def _flush_session_cookie_header(self):
        return None

    def send_header(self, key, value):
        self.headers[key.lower()] = value

    def end_headers(self):
        return None


def _parsed(query: str = "") -> SimpleNamespace:
    return SimpleNamespace(query=query)


def test_cover_letter_page_serves_static_html():
    h = _RouteHandler()
    static = HERE / "static"
    assert http_cover_letter.try_handle_get(h, ["cover-letter"], _parsed(), static_dir=static)
    assert h.files[0][0].name == "cover_letter.html"
    assert h.files[0][1] == "text/html"


def test_cover_letter_page_requires_auth():
    h = _RouteHandler(authed=False)
    assert http_cover_letter.try_handle_get(h, ["cover-letter"], _parsed(), static_dir=HERE / "static")
    assert h.json_calls[0][0] == 401


def test_outline_json_requires_title():
    h = _RouteHandler()
    assert http_cover_letter.try_handle_get(
        h, ["api", "cover-letter", "outline"], _parsed("company=Acme"), static_dir=HERE / "static"
    )
    assert h.json_calls[0][0] == 400
    assert h.json_calls[0][1]["error"] == "title is required"


def test_outline_json_and_txt_export():
    static = HERE / "static"

    h = _RouteHandler()
    assert http_cover_letter.try_handle_get(
        h, ["api", "cover-letter", "outline"], _parsed("title=Data%20Engineer&company=Acme"), static_dir=static
    )
    status, body, _ = h.json_calls[0]
    assert status == 200 and body["ok"] is True
    assert body["keywords"]
    assert "[DUMMY_METRIC]" in body["outline_text"]

    txt = _RouteHandler()
    assert http_cover_letter.try_handle_get(
        txt, ["api", "cover-letter", "outline.txt"], _parsed("title=Data%20Engineer"), static_dir=static
    )
    assert txt.code == 200
    assert txt.headers["content-type"].startswith("text/plain")
    assert "attachment; filename=" in txt.headers["content-disposition"]
    assert "COVER LETTER OUTLINE" in txt.wfile.getvalue().decode("utf-8")
