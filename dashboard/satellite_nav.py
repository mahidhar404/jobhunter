"""Canonical OmniDex satellite navigation."""
from __future__ import annotations
from dataclasses import dataclass

@dataclass(frozen=True, slots=True)
class NavLink:
    href: str
    label: str
    popover_id: str | None = None
    popover_title: str | None = None

SATELLITE_NAV_LINKS: tuple[NavLink, ...] = (
    NavLink("/", "Dashboard"),
    NavLink("/market", "Intel"),
    NavLink("/market/explore", "Explorer"),
    NavLink("/hive", "Hive"),
    NavLink("/cover-letter", "Cover letter"),
    NavLink("/applicant/funnel", "Funnel"),
    NavLink("/applicant/checklist", "Checklist"),
    NavLink("/applicant/prep", "Prep"),
    NavLink("/applicant/gap", "Gap"),
    NavLink("/applicant/signals", "Signals"),
    NavLink("/applicant/dashboard", "Hub"),
    NavLink("/tools/glossary", "Glossary"),
)

BRAND_POPOVER_APP_LINKS: tuple[NavLink, ...] = (
    NavLink("/market/explore", "Market explorer", popover_id="market-explorer-link"),
    NavLink("/market", "Market intel", popover_id="market-intel-link"),
    NavLink("/hive", "Hive analytics", popover_id="hive-analytics-link"),
    NavLink("/cover-letter", "Cover letter outline", popover_id="cover-letter-link"),
    NavLink("/applicant/funnel", "Application funnel", popover_id="applicant-funnel-link"),
    NavLink("/applicant/checklist", "Application checklist", popover_id="applicant-checklist-link"),
    NavLink("/applicant/prep", "Interview prep", popover_id="applicant-prep-link"),
    NavLink("/applicant/gap", "Resume keyword gap", popover_id="applicant-gap-link"),
    NavLink("/applicant/signals", "Applicant signals", popover_id="applicant-signals-link"),
    NavLink("/applicant/dashboard", "Applicant hub", popover_id="applicant-dashboard-link"),
    NavLink("/tools/glossary", "Applicant glossary", popover_id="tools-glossary-link"),
)

SATELLITE_SKIP_LINK = (
    '<a class="satellite-skip-link" href="#satellite-main">Skip to main content</a>'
)
SATELLITE_MAIN_ID = "satellite-main"
SATELLITE_UI_SCRIPT = "/satellite_nav.js"

SATELLITE_PAGE_FILES: dict[str, str] = {
    "/market": "market.html",
    "/market/explore": "market_explore.html",
    "/hive": "hive.html",
    "/cover-letter": "cover_letter.html",
    "/applicant/checklist": "applicant_checklist.html",
    "/applicant/prep": "applicant_prep.html",
    "/applicant/gap": "applicant_gap.html",
    "/applicant/signals": "applicant_signals.html",
    "/applicant/funnel": "applicant_funnel.html",
    "/applicant/dashboard": "applicant_dashboard.html",
    "/tools/glossary": "tools_glossary.html",
}

def satellite_nav_hrefs() -> tuple[str, ...]:
    return tuple(link.href for link in SATELLITE_NAV_LINKS)

def assert_page_has_satellite_nav(html: str, *, active_href: str) -> None:
    assert 'href="/satellite.css"' in html
    assert 'class="satellite-nav"' in html
    assert 'class="satellite-brand"' in html
    for href in satellite_nav_hrefs():
        assert f'href="{href}"' in html, f"missing nav href {href}"
    assert f'href="{active_href}" aria-current="page"' in html


def assert_page_satellite_shell(html: str, *, active_href: str) -> None:
    """Nav + shared a11y shell (skip link, main landmark, UI helper script)."""
    assert_page_has_satellite_nav(html, active_href=active_href)
    assert 'class="satellite-skip-link"' in html
    assert f'id="{SATELLITE_MAIN_ID}"' in html
    assert SATELLITE_UI_SCRIPT in html


def empty_state_html(message: str, detail: str | None = None) -> str:
    """Match ``SatelliteNav.emptyStateHTML`` in ``static/satellite_nav.js``."""
    import html as html_mod

    msg = html_mod.escape(message or "Nothing here yet.")
    extra = f'<p class="mute">{html_mod.escape(detail)}</p>' if detail else ""
    return f'<div class="satellite-empty" role="status"><p>{msg}</p>{extra}</div>'


def assert_market_hive_loading_shell(html: str) -> None:
    """Market Intel / Explorer / Hive: skeleton loaders + shared empty helper."""
    assert f'id="{SATELLITE_MAIN_ID}"' in html
    assert "aria-busy" in html
    assert "satellite-skeleton" in html or "cardsSkeletonHTML" in html
    assert "emptyStateHTML" in html or "hiveEmpty" in html
    assert SATELLITE_UI_SCRIPT in html
