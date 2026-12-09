"""Detect bot-wall / challenge / suspicious-activity pages.

Used by JD backfill, HTML fetch helpers, and apply-URL resolve so block
interstitials are never treated as real job descriptions.

Hard rules: never solve CAPTCHA, never submit, never invent bypasses.
Classification is heuristic only — sites change; false positives are tuned
against cosmetic reCAPTCHA badges on real ATS boards.
"""
from __future__ import annotations

import re
from typing import Literal

BlockKind = Literal["ok", "empty", "challenge", "blocked"]

# Cloudflare / captcha / browser-check interstitials.
_CHALLENGE_RE = re.compile(
    r"(cf-browser-verification"
    r"|/cdn-cgi/challenge-platform/(?!scripts/jsd/)"
    r"|cf-turnstile\b"
    r"|challenges\.cloudflare"
    r"|awsWafCookieDomainList"
    r"|window\.gokuProps"
    r"|awswaf"
    r"|just\s+a\s+moment\.{0,3}\s*</title>"
    r"|checking\s+your\s+browser(\s+before\s+accessing)?"
    r"|enable\s+javascript\s+and\s+cookies\s+to\s+continue"
    r"|ddos-guard|sucuri\s+website\s+firewall"
    r"|please\s+verify\s+you\s+are\s+a\s+human"
    r"|complete\s+the\s+(?:security\s+)?(?:captcha|check)"
    r"|hcaptcha\s+challenge"
    r"|<title[^>]*>\s*robot\s+check"
    r"|attention\s+required\s*[!.]?\s*</title>)",
    re.I,
)

# Soft-block / rate-limit / "we think you're a bot" pages (not a CAPTCHA widget).
_BLOCKED_RE = re.compile(
    r"(suspicious\s+activity"
    r"|unusual\s+traffic"
    r"|automated\s+(?:queries|requests|traffic)"
    r"|access\s+denied"
    r"|request\s+(?:was\s+)?blocked"
    r"|you\s+have\s+been\s+blocked"
    r"|blocked\s+due\s+to"
    r"|too\s+many\s+requests"
    r"|rate\s+limit(?:ed|ing)?"
    r"|http\s+error\s+403"
    r"|<title[^>]*>\s*(?:403|access\s+denied|forbidden))",
    re.I,
)

# Cosmetic / widget noise that must not trip challenge detection.
_FALSE_POSITIVE_RE = re.compile(
    r"\.grecaptcha-badge\s*\{[^}]*\}"
    r"|grecaptcha-badge"
    r"|www\.google\.com/recaptcha/api\.js"
    r"|recaptcha/releases/"
    r"|/cdn-cgi/challenge-platform/scripts/jsd/"
    r"|wjb_acp_turnstile_captcha_enabled"
    r"|\"recaptcha\"\s*:\s*false",
    re.I,
)

# Section language a real posting has. Wall pages are short and lack this.
_JD_BODY_RE = re.compile(
    r"(responsibilit\w*|qualifications?|requirements?)",
    re.I,
)

# Signals that HTML/text is a usable jobs/careers page (not a wall).
_JOB_SIGNAL_RE = re.compile(
    r"(jobposting|job[_-]?listing|job[_-]?post"
    r"|current\s+openings|view\s+jobs|all\s+jobs"
    r"|boards\.greenhouse|jobs\.lever\.co|jobs\.ashbyhq"
    r"|apply\.workable|smartrecruiters|greenhouse\.io"
    r"|data-job|job-title|opening-title"
    r"|\"@type\"\s*:\s*\"JobPosting\""
    r"|responsibilit\w*|qualifications?|requirements?)",
    re.I,
)

# Short extracted text that is clearly a wall, not a JD blurb.
_BLOCK_TEXT_RE = re.compile(
    r"(suspicious\s+activity"
    r"|unusual\s+traffic"
    r"|access\s+denied"
    r"|verify\s+you\s+are\s+(?:a\s+)?human"
    r"|checking\s+your\s+browser"
    r"|just\s+a\s+moment"
    r"|please\s+complete\s+the\s+(?:security\s+)?(?:captcha|check)"
    r"|automated\s+(?:queries|requests|traffic)"
    r"|you\s+have\s+been\s+blocked"
    r"|cf-browser-verification"
    r"|attention\s+required)",
    re.I,
)

USER_MESSAGES: dict[str, str] = {
    "challenge": (
        "Bot check / challenge page — stopped (never solve CAPTCHA). "
        "Try later or open in browser."
    ),
    "blocked": (
        "Blocked / suspicious activity — try later or open in browser."
    ),
    "empty": "Empty or unreadable page.",
    "captcha": (
        "Bot check / CAPTCHA on page — stopped (never solve). "
        "Try later or open in browser."
    ),
}

# Machine reasons used on jobs.json / API payloads.
JD_FETCH_BLOCKED = "jd_fetch_blocked"
JD_FETCH_CHALLENGE = "jd_fetch_challenge"

# Default single-retry backoff when a fetch hits a soft block (seconds).
DEFAULT_BLOCK_RETRY_DELAY_S = 1.5


def looks_like_job_content(html_or_text: str | None) -> bool:
    """True when content has ATS/job-board signals worth keeping."""
    if not html_or_text or len(html_or_text) < 200:
        return False
    return bool(_JOB_SIGNAL_RE.search(html_or_text[:50000]))


def _cleaned_head(html_or_text: str, *, limit: int = 12000) -> str:
    return _FALSE_POSITIVE_RE.sub(" ", html_or_text)[:limit]


def classify_page_content(html_or_text: str | None) -> BlockKind:
    """Classify HTML or extracted text as ok / empty / challenge / blocked.

    ``challenge`` — CAPTCHA / Cloudflare interstitial (never solve).
    ``blocked`` — access denied / suspicious activity / unusual traffic.
    ``empty`` — missing or trivially short body (not a JD).
    ``ok`` — usable content (may still be a thin SPA; caller decides).
    """
    if not html_or_text or not str(html_or_text).strip():
        return "empty"
    raw = str(html_or_text)
    if len(raw.strip()) < 50:
        return "empty"

    head = _cleaned_head(raw)
    has_job = looks_like_job_content(raw)
    # Security and infra JDs say "access denied" / "rate limit" in the body.
    # A long posting with section language is not a wall. Interstitials are short.
    if len(raw) >= 2500 and _JD_BODY_RE.search(raw):
        return "ok"
    # Same postings often say "rate limit" or "suspicious activity" without
    # the three headings above (Greenhouse plain text). A real interstitial
    # is short. Challenge pages still match _CHALLENGE_RE and are not exempt.
    if (
        len(raw) >= 4000
        and len(raw.split()) >= 400
        and not _CHALLENGE_RE.search(head)
    ):
        return "ok"
    # Substantial job board with a widget → keep.
    if len(raw) >= 12000 and has_job:
        # Still flag hard walls that dominate the head with no job signal there.
        pass
    else:
        if _CHALLENGE_RE.search(head):
            return "challenge"
        if _BLOCKED_RE.search(head):
            return "blocked"

    # Short extracted plain text (no HTML markers) that is clearly a wall.
    if len(raw) < 2500 and _BLOCK_TEXT_RE.search(raw) and not has_job:
        if _CHALLENGE_RE.search(raw) or re.search(
            r"captcha|turnstile|just\s+a\s+moment|verify\s+you\s+are",
            raw,
            re.I,
        ):
            return "challenge"
        return "blocked"

    # Empty shell: tiny document with a hard title and no job signals.
    if len(raw) < 4000 and not has_job:
        title_m = re.search(r"<title[^>]*>([^<]{0,120})</title>", raw, re.I)
        title = (title_m.group(1) if title_m else "")[:120]
        blob = f"{title}\n{head[:2000]}"
        if _CHALLENGE_RE.search(blob):
            return "challenge"
        if _BLOCKED_RE.search(blob):
            return "blocked"

    return "ok"


def looks_like_challenge_page(html: str | None) -> bool:
    """True for bot walls / interstitials — not cosmetic reCAPTCHA badges.

    Kept for callers that only need a bool. Treats empty/short HTML as a
    challenge (unsafe to use) — same contract as the historical helper.
    """
    kind = classify_page_content(html)
    return kind in ("empty", "challenge", "blocked")


def looks_like_block_or_challenge_text(text: str | None) -> bool:
    """True when extracted JD/body text is a wall, not a real posting."""
    kind = classify_page_content(text)
    return kind in ("challenge", "blocked")


def is_usable_jd_text(text: str | None, *, min_chars: int = 80) -> bool:
    """False for empty, truncated-looking walls, or block/challenge bodies."""
    t = (text or "").strip()
    if len(t) < min_chars:
        return False
    if looks_like_block_or_challenge_text(t):
        return False
    return True


def user_message_for(kind: str | None) -> str:
    """Human-facing error for UI / status_detail (no secrets)."""
    k = (kind or "").strip().lower()
    if k in ("captcha", "blocked_captcha"):
        return USER_MESSAGES["captcha"]
    if k in USER_MESSAGES:
        return USER_MESSAGES[k]
    if k in (JD_FETCH_BLOCKED, "site_blocked", "suspicious"):
        return USER_MESSAGES["blocked"]
    if k in (JD_FETCH_CHALLENGE,):
        return USER_MESSAGES["challenge"]
    return USER_MESSAGES["blocked"]


def jd_fetch_reason_for(kind: BlockKind) -> str | None:
    """Machine reason stamped on jobs when JD fetch hits a wall."""
    if kind == "blocked":
        return JD_FETCH_BLOCKED
    if kind == "challenge":
        return JD_FETCH_CHALLENGE
    if kind == "empty":
        return None
    return None


def skip_method_for(kind: BlockKind) -> str | None:
    """backfill ``method`` string: skip:blocked / skip:challenge / skip:captcha."""
    if kind == "blocked":
        return "skip:blocked"
    if kind == "challenge":
        return "skip:challenge"
    return None
