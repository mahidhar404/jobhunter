"""Discovery source catalog + script path maps (shared by dashboard server).

Kept out of server.py so catalog/id tests and scrapers stay import-light.
Does not invent secrets — Adzuna key presence is a boolean probe only.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Listing sources discovery actually scrapes (JobSpy sites + ATS boards + Built In).
DISCOVERY_SOURCE_DEFS: list[tuple[str, str]] = [
    ("indeed", "Indeed"),
    ("linkedin", "LinkedIn"),
    ("greenhouse", "Greenhouse"),
    ("lever", "Lever"),
    ("ashby", "Ashby"),
    ("recruitee", "Recruitee"),
    ("personio", "Personio"),
    ("smartrecruiters", "SmartRecruiters"),
    ("workable", "Workable"),
    ("rippling", "Rippling"),
    ("breezy", "Breezy"),
    ("bamboohr", "BambooHR"),
    ("teamtailor", "Teamtailor"),
    ("jazzhr", "JazzHR"),
    ("pinpoint", "Pinpoint"),
    ("builtin", "Built In"),
    ("remoteok", "RemoteOK"),
    ("remotive", "Remotive"),
    ("himalayas", "Himalayas"),
    ("jobicy", "Jobicy"),
    ("jobright", "Jobright"),
    ("rss_feeds", "RSS feeds"),
    ("startupjobs", "Startup Jobs"),
    ("fourdayweek", "4dayweek"),
    ("hackernews", "Hacker News"),
    ("expresskaam", "Expresskaam"),
    ("adzuna_us", "Adzuna (US)"),
    # India-only sources — only run when the India region is enabled.
    ("internshala", "Internshala"),
    ("adzuna", "Adzuna (IN)"),
    ("expresskaam_in", "Expresskaam (IN)"),
]

SCOUT_SOURCE_IDS = ("indeed", "linkedin")
ATS_SOURCE_IDS = (
    "greenhouse", "lever", "ashby", "recruitee", "personio",
    "smartrecruiters", "workable", "rippling", "breezy", "bamboohr",
    "teamtailor", "jazzhr", "pinpoint",
)
US_FEED_SOURCE_IDS = (
    "remoteok", "remotive", "himalayas", "jobicy", "jobright", "rss_feeds",
    "startupjobs", "fourdayweek", "hackernews", "adzuna_us",
)
INDIA_ONLY_SOURCE_IDS = ("internshala", "adzuna", "expresskaam_in")
RECENCY_SOURCE_IDS = (
    "indeed", "linkedin", "builtin", "expresskaam", "expresskaam_in", "adzuna_us", "adzuna",
)
PRE_ATS_SOURCE_IDS = (
    *SCOUT_SOURCE_IDS,
    "builtin",
    "expresskaam",
    *US_FEED_SOURCE_IDS,
    *INDIA_ONLY_SOURCE_IDS,
)

INDIA_SOURCE_SCRIPTS = {
    "internshala": ROOT / "scripts" / "scrape_internshala.py",
    "adzuna": ROOT / "scripts" / "scrape_adzuna.py",
    "expresskaam_in": ROOT / "scripts" / "scrape_expresskaam.py",
}
EXPRESSKAAM_SCRIPT = ROOT / "scripts" / "scrape_expresskaam.py"

US_FEED_SOURCE_SCRIPTS = {
    "remoteok": ROOT / "scripts" / "scrape_remoteok.py",
    "remotive": ROOT / "scripts" / "scrape_remotive.py",
    "himalayas": ROOT / "scripts" / "scrape_himalayas.py",
    "jobicy": ROOT / "scripts" / "scrape_jobicy.py",
    "jobright": ROOT / "scripts" / "scrape_jobright.py",
    "rss_feeds": ROOT / "scripts" / "scrape_rss_feeds.py",
    "startupjobs": ROOT / "scripts" / "scrape_startupjobs.py",
    "fourdayweek": ROOT / "scripts" / "scrape_4dayweek.py",
    "hackernews": ROOT / "scripts" / "scrape_hackernews.py",
    "adzuna_us": ROOT / "scripts" / "scrape_adzuna.py",
}

DISCOVERY_SOURCE_IDS = tuple(sid for sid, _ in DISCOVERY_SOURCE_DEFS)
US_FEED_LOG_LABEL_TO_ID = {sid.replace("_", "-"): sid for sid in US_FEED_SOURCE_IDS}

ADZUNA_MISSING_KEYS_DETAIL = (
    "Missing Adzuna API keys (set ADZUNA_APP_ID/ADZUNA_APP_KEY or web_keys.json)"
)

# Soft-disabled sources: public APIs are dead / gated. Empty after hirist/cutshort delete.
BROKEN_SOURCE_DETAIL: dict[str, str] = {}
BROKEN_SOURCE_IDS = frozenset(BROKEN_SOURCE_DETAIL)


def adzuna_api_keys_present(*, web_keys_path: Path | None = None) -> bool:
    """True when Adzuna can run. Never returns secret values."""
    import json

    if os.environ.get("ADZUNA_APP_ID") and os.environ.get("ADZUNA_APP_KEY"):
        return True
    path = web_keys_path or (ROOT / "web_keys.json")
    try:
        if not path.is_file():
            return False
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    app_id = data.get("adzuna_app_id") or data.get("ADZUNA_APP_ID")
    app_key = data.get("adzuna_app_key") or data.get("ADZUNA_APP_KEY")
    return bool(app_id and app_key)


def adzuna_source_health() -> dict[str, dict]:
    """Per-Adzuna-source health for discovery status (no secret values)."""
    ok = adzuna_api_keys_present()
    row = {
        "keys_configured": ok,
        "fail_reason": None if ok else ADZUNA_MISSING_KEYS_DETAIL,
    }
    return {"adzuna_us": dict(row), "adzuna": dict(row)}


def broken_source_health() -> dict[str, dict]:
    """Static health for soft-disabled scrapers (no secrets)."""
    return {
        sid: {
            "broken": True,
            "fail_reason": detail,
        }
        for sid, detail in BROKEN_SOURCE_DETAIL.items()
    }


def discovery_source_health() -> dict[str, dict]:
    """Merged per-source health hints for discovery status UI."""
    out: dict[str, dict] = {}
    out.update(adzuna_source_health())
    out.update(broken_source_health())
    return out
