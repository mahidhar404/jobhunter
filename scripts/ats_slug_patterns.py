"""ATS URL slug regexes — import without pulling scrape_ats (bs4, threads, etc.)."""
from __future__ import annotations

import re

SLUG_PATTERNS: dict[str, re.Pattern[str]] = {
    "greenhouse": re.compile(r"(?:boards|job-boards)\.greenhouse\.io/([^/]+)/"),
    "lever": re.compile(r"jobs\.lever\.co/([^/]+)/"),
    "ashby": re.compile(r"jobs\.ashbyhq\.com/([^/]+)/"),
    "recruitee": re.compile(r"([a-z0-9-]+)\.recruitee\.com/"),
    "personio": re.compile(r"([a-z0-9-]+)\.jobs\.personio\.(?:com|de)/"),
    "workable": re.compile(r"apply\.workable\.com/(?!j(?:/|$))([a-z0-9-]+)(?:/|$)"),
    "smartrecruiters": re.compile(r"jobs\.smartrecruiters\.com/([^/?#]+)/"),
    "rippling": re.compile(r"ats\.rippling\.com/([^/?#]+)(?:/|$)"),
    "breezy": re.compile(r"([a-z0-9-]+)\.breezy\.hr(?:/|$)"),
    "bamboohr": re.compile(r"([a-z0-9-]+)\.bamboohr\.com/"),
    "teamtailor": re.compile(
        r"([a-z0-9-]+(?:\.[a-z0-9-]+)*\.teamtailor\.com)/",
    ),
    "jazzhr": re.compile(r"([a-z0-9-]+)\.applytojob\.com/"),
    "pinpoint": re.compile(r"([a-z0-9-]+)\.pinpointhq\.com/"),
}