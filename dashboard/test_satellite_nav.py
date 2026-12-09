"""Satellite nav + applicant pages stay aligned with satellite_nav.py."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest import mock

import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import http_applicant  # noqa: E402
import http_static  # noqa: E402
import satellite_nav as sn  # noqa: E402
import applicant_tools as at  # noqa: E402


def test_satellite_nav_registry_covers_applicant_routes():
    hrefs = sn.satellite_nav_hrefs()
    assert "/applicant/checklist" in hrefs
    assert "/applicant/prep" in hrefs
    assert "/applicant/gap" in hrefs


def test_all_satellite_pages_share_nav_and_theme():
    static = HERE / "static"
    for href, fname in sn.SATELLITE_PAGE_FILES.items():
        html = (static / fname).read_text(encoding="utf-8")
        sn.assert_page_satellite_shell(html, active_href=href)
    explore = (static / "market_explore.html").read_text(encoding="utf-8")
    assert 'href="/satellite.css"' in explore and 'class="panels-grid"' in explore


def test_index_brand_popover_links_applicant_tools():
    html = (HERE / "static" / "index.html").read_text(encoding="utf-8")
    pop = html.split('id="brand-popover"', 1)[1].split("</div>", 1)[0]
    for link in sn.BRAND_POPOVER_APP_LINKS:
        assert f'id="{link.popover_id}"' in html
        assert link.href in pop


def test_applicant_api_payloads_are_local_only():
    ck = at.checklist_payload()
    assert ck["ok"] and len(ck["items"]) >= 4
    prep = at.prep_payload(title="Senior Machine Learning Engineer")
    assert prep["family"] == "ml" and prep["questions"]
    gap = at.gap_payload(title="Data Engineer Python SQL")
    assert "fixture" in gap["note"].lower()
    assert "python" in gap["matched"]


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


def test_http_applicant_serves_pages_and_json():
    static = HERE / "static"
    h = _H()
    assert http_applicant.try_handle_get(h, ["applicant", "checklist"], mock.Mock(), static_dir=static)
    assert h.files[0][0].name == "applicant_checklist.html"
    h2 = _H()
    assert http_applicant.try_handle_get(h2, ["api", "applicant", "gap"], mock.Mock(query="title=ML"), static_dir=static)
    assert h2.json_calls[0][1]["ok"] is True


def test_satellite_css_routable():
    path, ctype = http_static.resolve_static(["satellite.css"], HERE / "static")
    assert ctype == "text/css" and path.is_file()
    css = path.read_text(encoding="utf-8")
    for needle in (
        "satellite-skip-link",
        "satellite-empty",
        "satellite-skeleton",
        "chip.btn:focus-visible",
    ):
        assert needle in css


def test_satellite_nav_js_routable_and_local():
    path, ctype = http_static.resolve_static(["satellite_nav.js"], HERE / "static")
    assert ctype == "application/javascript" and path.is_file()
    js = path.read_text(encoding="utf-8")
    assert "wirePressables" in js and "fetch(" not in js


def test_index_skip_link_and_focus_ring():
    html = (HERE / "static" / "index.html").read_text(encoding="utf-8")
    assert 'class="satellite-skip-link"' in html
    assert 'href="#ops-body"' in html
    assert "--focus-ring:" in html
    assert 'id="ops-body"' in html and 'tabindex="-1"' in html.split('id="ops-body"', 1)[1][:80]


def test_tools_index_matches_satellite_chrome():
    html = (HERE / "static" / "tools.html").read_text(encoding="utf-8")
    assert 'href="/satellite.css"' in html
    assert 'class="satellite-skip-link"' in html
    assert 'id="satellite-main"' in html
    assert 'name="theme-color" content="#000000"' in html
    assert "Orbitron" in html
    assert "/satellite_nav.js" in html
    for href in sn.satellite_nav_hrefs():
        assert f'href="{href}"' in html, href
    assert "LLM-free" in html
    assert "/api/tools/index" in html


def test_market_hive_explore_shell_polish():
    static = HERE / "static"
    for fname in ("market.html", "market_explore.html", "hive.html", "applicant_funnel.html"):
        html = (static / fname).read_text(encoding="utf-8")
        assert "satellite-skeleton" in html or "cardsSkeletonHTML" in html
        assert "aria-busy" in html


def test_market_hive_use_shared_empty_and_loading_helpers():
    static = HERE / "static"
    for fname in ("market.html", "market_explore.html"):
        sn.assert_market_hive_loading_shell((static / fname).read_text(encoding="utf-8"))
    hive = (static / "hive.html").read_text(encoding="utf-8")
    sn.assert_market_hive_loading_shell(hive)
    assert "hiveEmpty" in hive
    assert 'role="status"' in sn.empty_state_html("x")
    explore = (static / "market_explore.html").read_text(encoding="utf-8")
    assert "hivePanelSkeleton" in explore
    assert "listSkeletonHTML" in explore
    assert 'role="status"' in explore and "newsmeta" in explore
    intel = (static / "market.html").read_text(encoding="utf-8")
    assert 'class="satellite-btn"' in intel and 'id="refresh"' in intel


def test_empty_state_html_escapes_markup():
    out = sn.empty_state_html("<bad>", 'detail "q"')
    assert "&lt;bad&gt;" in out
    assert "satellite-empty" in out and 'role="status"' in out


def test_applicant_checklist_page_wires_jobs_db_api():
    html = (HERE / "static" / "applicant_checklist.html").read_text(encoding="utf-8")
    assert "/api/applicant/checklist" in html
    assert "Discovered" in html
    assert 'href="/satellite.css"' in html


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-q"]))

