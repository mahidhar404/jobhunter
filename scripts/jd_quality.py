"""Heuristics for empty/truncated job descriptions.

Kept separate from write_discovered_jobs so the dashboard can classify JDs
without importing the ATS scrape stack.

Kinds (reuse existing job fields; no migration):
  ok          — usable posting
  incomplete  — empty, tiny, or heading-only (``jd_incomplete``)
  blocked     — bot/login/cookie wall (``jd_fetch_status=blocked``)
  template    — unrendered SPA shell (``jd_fetch_status=template``)
  fetch_failed is a fetch outcome, not a text class (``jd_fetch_status``).
"""
from __future__ import annotations

import re
from typing import Literal

try:
    from block_page import looks_like_block_or_challenge_text
except ImportError:  # pragma: no cover

    def looks_like_block_or_challenge_text(text: str | None) -> bool:  # type: ignore[misc]
        return False


JdKind = Literal["ok", "incomplete", "blocked", "template"]

# Line-start headings only. Mid-sentence "mission requirements" is not a JD section.
_JD_SECTION_RE = re.compile(
    r"(?im)^[ \t>#*\-]{0,4}(?:\d+[.)]\s*)?(responsibilit\w*|requirements?|qualifications?|"
    r"what you.?ll do|what we.?re looking|about the role|duties|must have|"
    r"preferred|desired skills?|position requirements?|minimum qualifications?|"
    r"how to apply|benefits)\b",
)
_JD_PREVIEW_SUFFIX_RE = re.compile(
    r"\s*… \[full text in resumes/<id>/jd_full\.txt\]\s*$"
)
# Unrendered Mustache/Angular/Vue/Jinja shells (TCS iBegin and similar SPAs).
_UNRENDERED_TOKEN_RE = re.compile(
    r"savedJobsList|newIndex|dateApplyBy"
    r"|ng-(?:if|repeat|bind|show)\b"
    r"|v-(?:if|for|bind|show)="
    r"|data-bind="
    r"|__NEXT_DATA__",
)
_MUSTACHE_PAIR_RE = re.compile(r"\{\{[^{}]+\}\}")
_JINJA_PAIR_RE = re.compile(r"\{%[^%]+%\}")

_LOGIN_WALL_RE = re.compile(
    r"(sign\s*in\s+to\s+(?:view|continue|apply|see|access)"
    r"|log\s*in\s+to\s+(?:view|continue|apply|see|access)"
    r"|please\s+(?:sign|log)\s*in\s+to"
    r"|create\s+an\s+account\s+to\s+(?:view|apply|continue)"
    r"|you\s+must\s+(?:sign|log)\s*in"
    r"|authentication\s+required"
    r"|member\s+login)",
    re.I,
)

_COOKIE_WALL_RE = re.compile(
    r"(accept\s+(?:all\s+)?cookies"
    r"|cookie\s+consent"
    r"|manage\s+cookie\s+preferences"
    r"|this\s+site\s+uses\s+cookies"
    r"|agree\s+to\s+(?:our\s+)?(?:cookies|privacy)"
    r"|we\s+use\s+cookies\s+to\s+(?:improve|enhance|personalize|continue))",
    re.I,
)

# Heading-only: section title with little/no body after it.
_HEADING_LINE_RE = re.compile(
    r"(?im)^[ \t>#*\-]{0,4}(?:\d+[.)]\s*)?(responsibilit\w*|requirements?|qualifications?|"
    r"what you.?ll do|what we.?re looking|about the role|duties|must have|"
    r"preferred|desired skills?|position requirements?|minimum qualifications?|"
    r"how to apply|benefits|overview|description)\s*$"
)

# Real JDs that mention a portal/cookie footer after substantial body.
_SUBSTANTIAL_BODY_CHARS = 900


def _strip_preview(text: str | None) -> str:
    return _JD_PREVIEW_SUFFIX_RE.sub("", text or "").strip()


def _has_substantial_jd_body(text: str) -> bool:
    """True when text looks like a real posting, not a wall/shell."""
    t = (text or "").strip()
    if len(t) < _SUBSTANTIAL_BODY_CHARS:
        return False
    if not _JD_SECTION_RE.search(t):
        return False
    body = _HEADING_LINE_RE.sub("", t)
    words = [w for w in re.split(r"\s+", body) if w and not w.startswith(("{{", "{%"))]
    return len(words) >= 80


def looks_like_unrendered_template(text: str | None) -> bool:
    """True when extracted text is an SPA template shell, not a job posting."""
    t = text or ""
    if not t.strip():
        return False
    if _MUSTACHE_PAIR_RE.search(t) or _JINJA_PAIR_RE.search(t):
        return True
    if "{{" in t and "}}" in t:
        return True
    return bool(_UNRENDERED_TOKEN_RE.search(t))


def looks_like_login_wall(text: str | None) -> bool:
    """True when the page is a sign-in gate, not a job posting."""
    t = _strip_preview(text)
    if not t or not _LOGIN_WALL_RE.search(t):
        return False
    if _has_substantial_jd_body(t):
        return False
    return True


def looks_like_cookie_wall(text: str | None) -> bool:
    """True when the page is a cookie-consent gate, not a job posting."""
    t = _strip_preview(text)
    if not t or not _COOKIE_WALL_RE.search(t):
        return False
    if _has_substantial_jd_body(t):
        return False
    return True


def looks_like_heading_only_shell(text: str | None) -> bool:
    """True when text is titles/headings with almost no body copy."""
    t = _strip_preview(text)
    if not t:
        return False
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    if not lines:
        return False
    heading_n = sum(1 for ln in lines if _HEADING_LINE_RE.match(ln) or _JD_SECTION_RE.match(ln))
    if heading_n < 2:
        return False
    body_lines = [
        ln
        for ln in lines
        if not _HEADING_LINE_RE.match(ln) and not _JD_SECTION_RE.match(ln)
    ]
    body_words = [w for ln in body_lines for w in ln.split() if w]
    unique_body = {w.lower().strip(".,;:()") for w in body_words if w}
    # Title + leftover tokens, or the same title padded to 1800+ chars.
    if heading_n >= 3 and len(unique_body) < 20:
        return True
    if heading_n >= 2 and len(body_words) < 12:
        return True
    return False


def preview_points_to_jd_full(text: str) -> bool:
    """True when jobs.json preview is intentionally trimmed (full body on disk)."""
    return bool(_JD_PREVIEW_SUFFIX_RE.search(text or ""))


def classify_jd_text(text: str | None) -> JdKind:
    """Classify extracted text: ok | incomplete | blocked | template."""
    t = _strip_preview(text)
    if not t:
        return "incomplete"
    if looks_like_block_or_challenge_text(t):
        return "blocked"
    if looks_like_login_wall(t) or looks_like_cookie_wall(t):
        return "blocked"
    if looks_like_unrendered_template(t):
        return "template"
    if looks_like_heading_only_shell(t):
        return "incomplete"
    if len(t) < 200:
        return "incomplete"
    if len(t) >= 1800:
        return "ok"
    has_section = bool(_JD_SECTION_RE.search(t))
    if not has_section:
        return "incomplete"
    ends_mid = not t.rstrip().endswith((".", "!", "?", '"', "'", ")", "]"))
    if len(t) < 1200 and ends_mid:
        return "incomplete"
    return "ok"


def looks_truncated_jd(text: str) -> bool:
    """True when stored/listing text looks like an intro-only posting.

    Typical full JDs run 1,500–3,000+ chars with requirements lists. Lever
    descriptionPlain is often a single paragraph (~400–800 chars) with no
    section headings. Empty is truncated; long complete text is not.

    Bot-wall / suspicious-activity pages are never a complete JD.
    Login walls, cookie walls, SPA templates, and heading-only shells
    are also incomplete.

    List previews that end with the jd_full pointer are *not* evaluated as
    the full body — callers should trust ``jd_incomplete`` stamps for those.
    """
    return classify_jd_text(text) != "ok"
