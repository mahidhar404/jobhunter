"""HTTP wiring for /hive and /api/hive/* (read-only analytics)."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest import mock

import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import http_hive  # noqa: E402


class _RouteHandler:
    def __init__(self, *, guest: bool = False, authed: bool = True):
        self.guest = guest
        self.authed = authed
        self.json_calls: list[tuple] = []
        self.files: list[tuple] = []

    def _reject_if_unauthenticated(self) -> bool:
        if not self.authed:
            self._send_json({"error": "login required"}, 401)
            return True
        return False

    def _reject_if_guest(self, action: str = "") -> bool:
        if self.guest:
            self._send_json({"error": "forbidden", "role": "guest", "action": action}, 403)
            return True
        return False

    def _send_json(self, body, status=200, headers=None):
        self.json_calls.append((status, body, headers or {}))

    def _send_file(self, path, content_type):
        self.files.append((path, content_type))


def test_hive_page_serves_static_html():
    h = _RouteHandler()
    static = HERE / "static"
    assert http_hive.try_handle_get(h, ["hive"], mock.Mock(), static_dir=static)
    assert h.files[0][0].name == "hive.html"
    assert h.files[0][1] == "text/html"


def test_hive_page_requires_auth():
    h = _RouteHandler(authed=False)
    assert http_hive.try_handle_get(h, ["hive"], mock.Mock(), static_dir=HERE / "static")
    assert h.json_calls[0][0] == 401


def test_hive_stats_and_analytics_same_payload():
    fake = {"ok": True, "headline": {"strict_pass_urls": 2}, "hubs": ["orch_a"]}
    hub_path = HERE / "static"

    with mock.patch("hive_stats.resolve_hub", return_value=hub_path), mock.patch(
        "hive_stats.cached_payload", return_value=fake
    ) as cp:
        for parts in (["api", "hive", "stats"], ["api", "hive", "analytics"]):
            h = _RouteHandler()
            parsed = mock.Mock(query="hub=orch_a&refresh=1")
            assert http_hive.try_handle_get(h, parts, parsed, static_dir=HERE / "static")
            assert h.json_calls[-1][1] == fake
        assert cp.call_count == 2
        assert cp.call_args[0] == ("orch_a",)
        assert cp.call_args[1]["force"] is True


def test_hive_stats_unknown_hub():
    with mock.patch("hive_stats.resolve_hub", return_value=None), mock.patch(
        "hive_stats.list_hubs", return_value=["orch_a"]
    ):
        h = _RouteHandler()
        parsed = mock.Mock(query="hub=bad")
        assert http_hive.try_handle_get(
            h, ["api", "hive", "stats"], parsed, static_dir=HERE / "static"
        )
        assert h.json_calls[0][0] == 404
        assert h.json_calls[0][1]["error"] == "unknown_hub"


def test_hive_stats_guest_forbidden():
    h = _RouteHandler(guest=True)
    assert http_hive.try_handle_get(
        h, ["api", "hive", "stats"], mock.Mock(), static_dir=HERE / "static"
    )
    assert h.json_calls[0][0] == 403
    assert h.json_calls[0][1]["action"] == "read hive analytics"
    assert h.json_calls[0][1]["role"] == "guest"


def test_hive_html_uses_stats_api_and_omnidex_theme():
    html = (HERE / "static" / "hive.html").read_text(encoding="utf-8-sig")
    assert "/api/hive/stats" in html
    assert "/hive/assets/hive_viz.js" in html
    assert 'id="hive-charts"' in html
    assert "HiveViz.render" in html
    assert 'href="/satellite.css"' in html
    assert 'class="satellite-nav"' in html
    assert 'class="satellite-brand"' in html
    assert "OmniDex" in html
    assert "setInterval" in html
    assert 'class="satellite-btn"' in html
    assert "continuous refresh" in html
    assert 'id="satellite-main"' in html
    assert "hiveEmpty" in html
    assert "cardsSkeletonHTML" in html
    assert "aria-busy" in html
    css = (HERE / "static" / "satellite.css").read_text(encoding="utf-8")
    assert "--bg: #000000" in css


def test_hive_asset_serves_viz_js():
    h = _RouteHandler()
    static = HERE / "static"
    assert http_hive.try_handle_get(h, ["hive", "assets", "hive_viz.js"], mock.Mock(), static_dir=static)
    assert h.files[0][0].name == "hive_viz.js"
    assert h.files[0][1] == "application/javascript"


def test_hive_viz_js_has_no_network():
    js = (HERE / "static" / "hive_viz.js").read_text(encoding="utf-8")
    assert "fetch(" not in js and "eval(" not in js
    assert "failPareto" in js and "attemptPareto" in js and "paretoDetailTable" in js and "platform mix" in js.lower()
    assert "crashCounts" in js and "dailyTimeline" in js and "ch.crash_counts" in js
