"""Tools hub routes, APIs, and page contracts (LLM-free)."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import applicant_glossary as ag  # noqa: E402
import http_applicant  # noqa: E402
import http_tools  # noqa: E402
import tools_index as ti  # noqa: E402


class _H:
    def __init__(self, authed=True):
        self.authed = authed
        self.files = []
        self.json_calls = []

    def _reject_if_unauthenticated(self):
        if not self.authed:
            self._send_json({"error": "login required"}, 401)
            return True
        return False

    def _send_json(self, body, status=200):
        self.json_calls.append((status, body))

    def _send_file(self, path, ctype):
        self.files.append((path, ctype))


def test_tools_index_payload_lists_applicant_surfaces():
    payload = ti.build_index_payload()
    assert payload["ok"] and payload["llm_free"]
    hrefs = {r["href"] for r in payload["applicant_pages"]}
    assert "/kit" in hrefs and "/applicant/signals" in hrefs
    api_hrefs = {r["href"] for r in payload["read_apis"]}
    assert "/api/tools/index" in api_hrefs
    assert "/api/applicant/follow-up-plan?applied_on=" in api_hrefs


def test_glossary_group_slugs_and_anchors():
    payload = ag.build_payload()
    slugs = {a["slug"] for a in payload["group_anchors"]}
    assert "follow-ups" in slugs
    assert all(e["group_slug"] for e in payload["entries"])


def test_http_tools_index_page_and_apis():
    static = HERE / "static"
    h = _H()
    assert http_tools.try_handle_get(h, ["tools"], mock.Mock(), static_dir=static)
    assert h.files[0][0].name == "tools.html"

    h2 = _H()
    assert http_tools.try_handle_get(h2, ["api", "tools", "index"], mock.Mock(), static_dir=static)
    assert h2.json_calls[0][1]["applicant_pages"]

    h3 = _H()
    assert http_tools.try_handle_get(h3, ["api", "tools", "never-submit"], mock.Mock(), static_dir=static)
    assert h3.json_calls[0][1]["rules"]


def test_http_tools_offer_compare_post():
    h = _H()
    ok = http_tools.try_handle_post(
        h,
        ["api", "tools", "offer-compare"],
        {
            "offers": [
                {"label": "A", "base_usd": "100000", "bonus_percent": "10"},
                {"label": "B", "base_usd": "120000"},
            ]
        },
    )
    assert ok
    body = h.json_calls[0][1]
    assert body["ok"] and body["ranked_labels"][0] == "B"

    h2 = _H()
    http_tools.try_handle_post(h2, ["api", "tools", "offer-compare"], {})
    assert h2.json_calls[0][1]["error"] == "offers array required"


def test_http_applicant_follow_up_plan():
    h = _H()
    assert http_applicant.try_handle_get(
        h,
        ["api", "applicant", "follow-up-plan"],
        mock.Mock(query="applied_on=2026-10-16&now=2026-10-30"),
        static_dir=HERE / "static",
    )
    plan = h.json_calls[0][1]
    assert plan["ok"] and plan["llm_free"] and len(plan["checkpoints"]) == 3

    h2 = _H()
    http_applicant.try_handle_get(
        h2, ["api", "applicant", "follow-up-plan"], mock.Mock(query=""), static_dir=HERE / "static"
    )
    assert h2.json_calls[0][0] == 400


def test_tools_page_wires_hub_apis():
    html = (HERE / "static" / "tools.html").read_text(encoding="utf-8")
    assert "/api/tools/index" in html
    assert "/api/tools/never-submit" in html
    assert "/api/applicant/follow-up-plan" in html
    assert "/api/tools/offer-compare" in html
    assert "LLM-free" in html
    assert 'href="/kit"' not in html  # loaded from index JSON, not hard-coded dupes
