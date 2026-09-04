"""ATS platform detection from apply URLs (extracted from fast_fill.py).

``fast_fill`` re-exports ``PLATFORM_PATTERNS``, ``PACK_PLATFORMS``, and
``detect_platform`` so existing imports stay stable.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

# Order matters: more-specific hosts before broad tokens.
# "unknown" is NOT a dead end — it uses GENERIC_SELECTOR_PACK + extract/classify.

PLATFORM_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("greenhouse", re.compile(
        r"(?:boards|job-boards)(?:\.[a-z]+)?\.greenhouse\.io|greenhouse\.io/"
        r"|grnh\.se/",
        re.I,
    )),
    ("workday", re.compile(r"myworkdayjobs\.com|myworkdaysite\.com", re.I)),
    ("lever", re.compile(r"jobs\.lever\.co|lever\.co/", re.I)),
    ("ashby", re.compile(r"(?:jobs|app)\.ashbyhq\.com", re.I)),
    ("icims", re.compile(r"icims\.com", re.I)),
    ("smartrecruiters", re.compile(
        r"(?:jobs\.)?smartrecruiters\.com|smartrecruiters\.com/",
        re.I,
    )),
    ("workable", re.compile(
        r"(?:apply|jobs)\.workable\.com|workable\.com/(?:j|jobs|apply)/",
        re.I,
    )),
    ("bamboohr", re.compile(r"(?:[\w-]+\.)?bamboohr\.com", re.I)),
    ("recruitee", re.compile(r"recruitee\.com", re.I)),
    # company.jobs.personio.de / .com (not bare personio.com marketing)
    ("personio", re.compile(r"(?:[\w-]+\.)?jobs\.personio\.(?:com|de)", re.I)),
    ("jobvite", re.compile(
        r"(?:app|jobs|careers)\.jobvite\.com|jobvite\.com/(?:company|hire|jobs)",
        re.I,
    )),
    ("taleo", re.compile(
        r"(?:[\w-]+\.)?taleo\.(?:net|com)|tbe\.taleo\.net",
        re.I,
    )),
    ("successfactors", re.compile(
        r"successfactors\.(?:com|eu)|sapsf\.(?:com|eu)|"
        r"career[s]?\d*\.sapsf|hcm\d*\.sapsf|"
        r"sap\.com/.*successfactors",
        re.I,
    )),
    ("dayforce", re.compile(
        r"(?:jobs\.)?dayforcehcm\.com|dayforce\.com|"
        r"csg\.ceridian\.com",
        re.I,
    )),
    ("ukg", re.compile(
        r"recruiting\d*\.ultipro\.com|ultipro\.com|"
        r"ukg\.com/|ukgready\.com",
        re.I,
    )),
    ("oracle", re.compile(r"oraclecloud\.com", re.I)),
    ("rippling", re.compile(r"(?:ats|app)\.rippling\.com|rippling\.com/(?:ats|jobs)/", re.I)),
    ("applytojob", re.compile(r"applytojob\.com", re.I)),
    ("breezy", re.compile(r"breezy\.hr", re.I)),
    ("jobscore", re.compile(r"jobscore\.com", re.I)),
    ("gem", re.compile(r"jobs\.gem\.com", re.I)),
    ("dover", re.compile(r"app\.dover\.com", re.I)),
    # Hosted phenompeople + white-label careers (utm / apply jobSeqNo / EXTERNAL* req ids).
    ("phenom", re.compile(
        r"phenompeople\.com|phenom\.com/|phncdn\.com|phenomprod\.com|"
        r"utm_medium=phenom|phenom-feeds|phenomtrack|"
        r"jobSeqNo=|stepname=personalInformation|"
        r"EXTERNALEN(?:US|GLOBAL|CA|GB|AU|IN|DE|FR|ES|JP)?(?:/|\?|$)",
        re.I,
    )),
]

# Platforms with dedicated multipage / pack logic vs generic DOM path.
PACK_PLATFORMS = frozenset(name for name, _ in PLATFORM_PATTERNS)


def detect_platform(url: str) -> str:
    """Return ATS id from URL host/path, or 'unknown' for company career pages.

    unknown is first-class: entry_prepass → generic pack → extract → classify →
    custom widgets → learned → leftovers (Flash opt-in only).
    """
    raw = url or ""
    for name, pat in PLATFORM_PATTERNS:
        if pat.search(raw):
            return name
    host = urlparse(raw).netloc.lower()
    # Conservative host-token fallback (avoid short tokens like gem/ukg alone)
    host_fallbacks = (
        ("greenhouse", "greenhouse"),
        ("myworkdayjobs", "workday"),
        ("myworkdaysite", "workday"),
        ("lever.co", "lever"),
        ("ashbyhq", "ashby"),
        ("icims", "icims"),
        ("smartrecruiters", "smartrecruiters"),
        ("workable.com", "workable"),
        ("bamboohr.com", "bamboohr"),
        ("recruitee", "recruitee"),
        ("jobs.personio", "personio"),
        ("jobvite.com", "jobvite"),
        ("taleo.net", "taleo"),
        ("taleo.com", "taleo"),
        ("successfactors", "successfactors"),
        ("sapsf.", "successfactors"),
        ("dayforcehcm", "dayforce"),
        ("dayforce.com", "dayforce"),
        ("csg.ceridian", "dayforce"),
        ("ultipro.com", "ukg"),
        ("ukgready", "ukg"),
        ("oraclecloud", "oracle"),
        ("rippling.com", "rippling"),
        ("applytojob", "applytojob"),
        ("breezy.hr", "breezy"),
        ("jobscore", "jobscore"),
        ("jobs.gem.com", "gem"),
        ("app.dover.com", "dover"),
        ("phenompeople", "phenom"),
        ("phenomprod", "phenom"),
        ("phncdn", "phenom"),
    )
    for token, name in host_fallbacks:
        if token in host:
            return name
    return "unknown"
