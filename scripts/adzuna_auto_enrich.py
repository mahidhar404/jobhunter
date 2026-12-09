#!/usr/bin/env python3
"""Last-stage Adzuna Resolve & Fetch for newly written Open candidates.

After dedup / merge / prune (not earlier): if a *new* Adzuna job still needs
JD or an ATS/external apply URL, run ``run_enrich`` once (Adzuna unwrap →
ATS, then JD). Existing Open Adzuna rows are never selected — only jobs
stamped ``adzuna_auto_enrich_pending`` at write time.

On-demand Resolve & Fetch uses ``extract_adzuna_listing`` (HTML-first):
  1. GET Adzuna details/land HTML (cookie jar) → parse JobPosting JD
  2. Detect Adzuna Easy Apply badge → ``reason=easy_apply`` (tag and keep)
  3. Extract Apply /land/ad/ hrefs and follow HTTP redirects to employer ATS
  4. Employer careers HTML recovery (req ID / title) when land/ad is WAF'd
  5. Free ATS board APIs (Ashby/Greenhouse/Lever) — same as resolve_apply_urls
  6. Playwright click-through only as last resort (optional)

Adzuna Easy Apply is a website badge (not in the search API). Tag and keep via
``_prune_easy_apply_job`` — same ``easy_apply`` category as LinkedIn.
ApplyIQ chrome alone is not Easy Apply.

Never submits, never CAPTCHA, never applicant PII.
"""
from __future__ import annotations

import html as html_lib
import json
import os
import re
from datetime import datetime, timezone
from typing import Any


PENDING_KEY = "adzuna_auto_enrich_pending"
AT_KEY = "adzuna_auto_enrich_at"

_ADZUNA_SOURCE_NAMES = frozenset({"adzuna", "adzuna_us"})
_ADZUNA_DESC_MIN_CHARS = 80
# Appcast affiliate hops need headroom beyond a single land/ad GET.
_ADZUNA_PW_UNWRAP_TIMEOUT_MS = 28_000
_ADZUNA_HTML_FETCH_TIMEOUT_S = 12
_REQ_ID_RE = re.compile(
    r"(?:requisition|req(?:uisition)?)\s*(?:id|#)?\s*[:#]?\s*(\d{5,})",
    re.I,
)

# Adzuna website Easy Apply badge (details / SERP). Exact element text only —
# avoids JD prose like "Easy Apply now by clicking the Apply Now button".
_ADZUNA_EASY_APPLY_TEXT_RE = re.compile(
    r"(?is)<(?:span|div|li|em|strong|i|b|a|label|button|p|small)[^>]*>"
    r"\s*Easy\s+Apply\s*"
    r"</(?:span|div|li|em|strong|i|b|a|label|button|p|small)>"
)
_ADZUNA_EASY_APPLY_UPPER_RE = re.compile(
    r"(?is)<(?:span|div|li|em|strong|i|b|a|label|button|p|small)[^>]*>"
    r"\s*EASY\s*APPLY\s*"
    r"</(?:span|div|li|em|strong|i|b|a|label|button|p|small)>"
)
# class / data-* / aria / title carrying easy-apply (not applyiq).
_ADZUNA_EASY_APPLY_ATTR_RE = re.compile(
    r"(?is)\b(?:class|id|data-[\w-]+|aria-label|title)\s*=\s*[\"'][^\"']*"
    r"\beasy[_-]?apply\b[^\"']*[\"']"
)
_ADZUNA_EASY_APPLY_JSON_RE = re.compile(
    r"[\"'](?:easy_apply|easyApply|is_easy_apply|isEasyApply|has_easy_apply|"
    r"hasEasyApply)[\"']\s*:\s*(?:true|1|[\"'](?:true|1|yes)[\"'])",
    re.I,
)
_ADZUNA_EASY_APPLY_MESSAGE = "Adzuna Easy Apply — kept in Open."


def html_has_adzuna_easy_apply_markers(html: str | None) -> bool:
    """True when Adzuna details/SERP HTML shows an Easy Apply badge.

    Matches badge element text (``Easy Apply`` / ``EASY APPLY``), class/data
    attrs with ``easy_apply`` / ``easy-apply``, or bootstrap JSON flags.
    Does **not** treat ApplyIQ / Apply IQ site chrome alone as Easy Apply.
    """
    blob = str(html or "")
    if not blob:
        return False
    # JSON / attr flags first — short blobs are valid and must not hit WAF gates.
    if _ADZUNA_EASY_APPLY_JSON_RE.search(blob):
        return True
    if _ADZUNA_EASY_APPLY_ATTR_RE.search(blob):
        return True
    if len(blob) < 40:
        return False
    try:
        from block_page import looks_like_challenge_page

        # AWS WAF shells have no badge; avoid false structure matches.
        if looks_like_challenge_page(blob) and len(blob) < 12_000:
            return False
    except ImportError:
        pass
    if _ADZUNA_EASY_APPLY_TEXT_RE.search(blob):
        return True
    if _ADZUNA_EASY_APPLY_UPPER_RE.search(blob):
        return True
    return False


def adzuna_auto_enrich_enabled() -> bool:
    """Default on. Opt out with ``JOBHUNTER_ADZUNA_AUTO_ENRICH=0``."""
    v = (os.environ.get("JOBHUNTER_ADZUNA_AUTO_ENRICH") or "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def is_adzuna_job(job: dict | None) -> bool:
    if not isinstance(job, dict):
        return False
    site = str(job.get("site") or "").strip().lower()
    if site in _ADZUNA_SOURCE_NAMES:
        return True
    for name in job.get("source_names") or []:
        if str(name or "").strip().lower() in _ADZUNA_SOURCE_NAMES:
            return True
    source = str(job.get("source") or "").strip().lower()
    if source in _ADZUNA_SOURCE_NAMES:
        return True
    try:
        from resolve_apply_urls import is_adzuna_landing_url
    except ImportError:
        apply = str(job.get("apply_url") or job.get("job_url") or "").lower()
        return "adzuna.com" in apply or "adzuna.in" in apply
    apply = str(job.get("apply_url") or "").strip()
    job_url = str(job.get("job_url") or "").strip()
    return bool(is_adzuna_landing_url(apply) or is_adzuna_landing_url(job_url))


def adzuna_missing_jd(job: dict) -> bool:
    if job.get("jd_incomplete"):
        return True
    try:
        from backfill_missing_jds import needs_jd
    except ImportError:
        text = str(job.get("job_description") or "").strip()
        return len(text) < 200
    return bool(needs_jd(job))


def adzuna_unresolved_external_url(job: dict) -> bool:
    """True when apply URL is still on Adzuna (needs Apply hop / Resolve)."""
    if job.get("unresolved_apply_url"):
        # Chip may be stale after a hop; re-check URL below.
        pass
    try:
        import resolve_apply_urls as rau
    except ImportError:
        apply = str(job.get("apply_url") or "").strip().lower()
        return "adzuna.com" in apply or "adzuna.in" in apply
    apply = str(job.get("apply_url") or "").strip()
    if rau.is_adzuna_landing_url(apply):
        return True
    # Left Adzuna via Apply hop (even to LinkedIn/Jooble) → resolved for Adzuna.
    if rau.is_adzuna_apply_hop_destination_url(apply):
        return False
    return bool(rau.needs_apply_resolution(job))


def adzuna_job_needs_enrich(job: dict | None) -> bool:
    """Missing JD or unresolved ATS/external apply URL."""
    if not isinstance(job, dict):
        return False
    if not is_adzuna_job(job):
        return False
    return adzuna_missing_jd(job) or adzuna_unresolved_external_url(job)


def job_adzuna_url(job: dict | None) -> str | None:
    """Primary Adzuna land/details URL on the job record."""
    if not isinstance(job, dict):
        return None
    try:
        from resolve_apply_urls import is_adzuna_landing_url
    except ImportError:
        def is_adzuna_landing_url(url: str) -> bool:  # type: ignore[misc]
            host = str(url or "").lower()
            return "adzuna.com" in host or "adzuna.in" in host

    for key in ("apply_url", "job_url", "source_url"):
        u = str(job.get(key) or "").strip()
        if u and is_adzuna_landing_url(u):
            return u
    return None


def _listing_payload(
    *,
    jd_text: str = "",
    jd_method: str | None = None,
    apply_url: str | None = None,
    confidence: str = "low",
    reason: str | None = None,
    method: str | None = None,
    message: str | None = None,
    score: float = 0.0,
    captcha: bool = False,
) -> dict[str, Any]:
    conf = str(confidence or ("high" if apply_url else "low"))
    return {
        "ok": bool(jd_text or apply_url),
        "jd_text": jd_text or "",
        "jd_method": jd_method,
        "apply_url": apply_url,
        "confidence": conf,
        "reason": reason or ("adzuna_jd" if jd_text else "none"),
        "method": method or jd_method or "adzuna_listing",
        "captcha": bool(captcha),
        "followed_ats": False,
        "message": message,
        "score": float(score or (1.0 if apply_url else 0.0)),
    }


def _clean_listing_text(raw: str | None) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    # Adzuna often double-encodes entities (&amp;#39; → &#39; → ').
    for _ in range(3):
        prev = text
        text = html_lib.unescape(text)
        if text == prev:
            break
    if "<" in text and ">" in text:
        text = re.sub(r"(?is)<script[^>]*>.*?</script>", " ", text)
        text = re.sub(r"(?is)<style[^>]*>.*?</style>", " ", text)
        text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _jd_from_job_record(job: dict) -> tuple[str, str | None]:
    """Best-available Adzuna API / stored listing / on-disk jd_full."""
    best = ""
    method: str | None = None
    for key in ("job_description", "description", "description_full"):
        text = _clean_listing_text(job.get(key))
        if len(text) > len(best):
            best = text
            method = "adzuna_listing"
    # Prefer on-disk jd_full when longer (often has Requisition ID at the end).
    job_id = str(job.get("id") or "").strip()
    if job_id:
        try:
            from backfill_missing_jds import stored_jd_text

            disk = _clean_listing_text(stored_jd_text({"id": job_id}))
            if len(disk) > len(best):
                best = disk
                method = "adzuna_listing"
        except Exception:
            pass
    if len(best) >= _ADZUNA_DESC_MIN_CHARS:
        return best, method
    return "", None


def _jd_from_jobposting_ldjson(html: str) -> str:
    """Extract JobPosting.description from application/ld+json blocks."""
    for m in re.finditer(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html or "",
        re.I | re.S,
    ):
        raw = (m.group(1) or "").strip()
        if not raw or "JobPosting" not in raw:
            continue
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            if str(item.get("@type") or "") != "JobPosting":
                # Some pages nest JobPosting under @graph.
                graph = item.get("@graph")
                if isinstance(graph, list):
                    for g in graph:
                        if isinstance(g, dict) and str(g.get("@type") or "") == "JobPosting":
                            item = g
                            break
                    else:
                        continue
                else:
                    continue
            desc = item.get("description")
            cleaned = _clean_listing_text(desc if isinstance(desc, str) else "")
            if len(cleaned) >= _ADZUNA_DESC_MIN_CHARS:
                return cleaned
    return ""


def _jd_from_adzuna_html(html: str | None, *, page_url: str = "") -> str:
    """Pull description text from Adzuna / mirror HTML when present."""
    raw = str(html or "")
    if not raw or len(raw) < 200:
        return ""
    try:
        from block_page import looks_like_challenge_page

        # Thin AWS WAF shells have no JD; full details pages must still parse.
        if looks_like_challenge_page(raw) and len(raw) < 12_000:
            return ""
    except ImportError:
        pass

    ld = _jd_from_jobposting_ldjson(raw)
    if ld:
        return ld

    # Prefer structured jobPosting / og description when present.
    for pattern in (
        r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
        r'"description"\s*:\s*"((?:\\.|[^"\\]){80,})"',
    ):
        m = re.search(pattern, raw, re.I)
        if m:
            cleaned = _clean_listing_text(
                m.group(1).replace("\\n", "\n").replace('\\"', '"')
            )
            if len(cleaned) >= _ADZUNA_DESC_MIN_CHARS:
                return cleaned
    try:
        from extract_job_posting import _parse_html_tiers

        parsed = _parse_html_tiers(page_url or "https://www.adzuna.com/", raw)
        desc = _clean_listing_text((parsed or {}).get("description"))
        if len(desc) >= _ADZUNA_DESC_MIN_CHARS:
            return desc
    except Exception:
        pass
    return ""


def _requisition_ids_from_text(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for m in _REQ_ID_RE.finditer(text or ""):
        rid = m.group(1)
        if rid not in seen:
            seen.add(rid)
            found.append(rid)
    return found


def _jobs_host_candidates(company: str) -> list[str]:
    """Likely employer careers hosts derived from the company name (HTML only)."""
    slug = re.sub(r"[^a-z0-9]+", "", (company or "").lower())
    if not slug or len(slug) < 2:
        return []
    # Common Phenom / SuccessFactors style hosts.
    out = [f"jobs.{slug}.com", f"careers.{slug}.com", f"{slug}.jobs"]
    # Also try .org (Mayo Clinic Phenom is jobs.mayoclinic.org).
    out.append(f"jobs.{slug}.org")
    # Well-known short aliases / Phenom hosts that differ from slug.com.
    aliases = {
        "sap": ["jobs.sap.com"],
        "ibm": ["careers.ibm.com"],
        "microsoft": ["jobs.careers.microsoft.com"],
        "mayoclinic": ["jobs.mayoclinic.org"],
        "mayo": ["jobs.mayoclinic.org"],
    }
    for host in aliases.get(slug, []):
        if host not in out:
            out.insert(0, host)
    return out


def _careers_search_urls(host: str, query: str) -> list[str]:
    """Employer careers search URL shapes (Phenom /search-jobs/ + /search/?q=)."""
    from urllib.parse import quote

    host = str(host or "").strip().lower()
    q = str(query or "").strip()
    if not host or not q:
        return []
    encoded = quote(q)
    # Phenom (Mayo): /search-jobs/Title%20Here
    # SAP-style: /search/?q=Title
    return [
        f"https://{host}/search-jobs/{encoded}",
        f"https://{host}/search/?q={encoded}",
    ]


def _pick_careers_job_path(
    html: str,
    *,
    title: str,
    location: str = "",
    require_title_match: bool = True,
) -> str | None:
    """Pick best /job/... path from a careers search HTML page.

    Prefer paths that cover the title tokens (incl. short ones like ``ai``),
    match location, and add the fewest extra role words (avoids picking
    ``…-Application-ML-Principal-Engineer…`` for ``Forward Deployed AI Engineer``).
    """
    paths = re.findall(r"/job/[A-Za-z0-9%._\-()/]+", html or "")
    if not paths:
        return None
    # Dedup while preserving order (Phenom search pages repeat cards).
    seen: set[str] = set()
    uniq: list[str] = []
    for p in paths:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    paths = uniq

    title_n = re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()
    # Keep 2-char tokens (ai, ml, qa) — they disambiguate SAP-style slugs.
    title_tokens = [t for t in title_n.split() if len(t) >= 2]
    title_set = set(title_tokens)
    loc_n = re.sub(r"[^a-z0-9]+", " ", (location or "").lower()).strip()
    loc_tokens = [t for t in loc_n.split() if len(t) >= 2][:4]
    loc_set = set(loc_tokens) | {"ny", "nyc", "us", "usa"}

    def score(path: str) -> tuple:
        low = path.lower()
        # Skip search stubs like /job/?locale=
        if "?" in path or path.rstrip("/").endswith("/job"):
            return (-1, -999, -999, -999, path)
        t_hits = sum(1 for t in title_tokens if t in low)
        l_hits = sum(1 for t in loc_tokens if t in low)
        m = re.search(r"/job/([^/]+)/", low)
        slug = m.group(1) if m else ""
        slug_tokens = [
            t
            for t in re.split(r"[-_+]+", slug)
            if len(t) >= 2 and not t.isdigit()
        ]
        extras = sum(
            1
            for t in slug_tokens
            if t not in title_set and t not in loc_set
        )
        missing = len(title_tokens) - t_hits
        # Higher is better: title hits, fewer missing, fewer extras, location.
        return (t_hits, -missing, -extras, l_hits, path)

    ranked = sorted((score(p) for p in paths), reverse=True)
    if not ranked or ranked[0][0] <= 0:
        return None
    # Pure requisition-ID search often returns a single posting — accept it.
    if not require_title_match and len(paths) == 1 and ranked[0][0] >= 0:
        return ranked[0][4].replace("&amp;", "&")
    best = ranked[0]
    if require_title_match:
        # Need nearly all title tokens and no flood of extra role words.
        min_hits = max(2, len(title_tokens) - 1) if title_tokens else 1
        if best[0] < min_hits:
            return None
        # Reject when many extras and a tighter alternative exists, or when
        # extras dominate a short title (wrong sibling role).
        if best[2] <= -3 and len(title_tokens) <= 5:
            return None
        if best[1] < -1:  # missing > 1
            return None
    return best[4].replace("&amp;", "&")


def employer_apply_from_jd_html(
    *,
    company: str,
    title: str,
    location: str = "",
    jd_text: str = "",
    fetch_fn=None,
) -> str | None:
    """HTML-only employer careers recovery when Adzuna /land/ad/ is bot-walled.

    Uses requisition IDs mined from the Adzuna JobPosting JD (when present) and
    title/location against ``jobs.{company}.com`` search pages. Never Playwright.
    """
    company = str(company or "").strip()
    title = str(title or "").strip()
    if not company or not title:
        return None
    hosts = _jobs_host_candidates(company)
    if not hosts:
        return None
    queries: list[str] = []
    for rid in _requisition_ids_from_text(jd_text):
        queries.append(rid)
    queries.append(title)
    if location:
        queries.append(f"{title} {location.split(',')[0].strip()}")

    if fetch_fn is None:
        try:
            import resolve_apply_urls as rau

            fetch_fn = rau._make_http_get_follow()  # noqa: SLF001
        except ImportError:
            return None

    seen_url: set[str] = set()
    for host in hosts[:4]:
        for q in queries:
            q = str(q or "").strip()
            if not q:
                continue
            for url in _careers_search_urls(host, q):
                if url in seen_url:
                    continue
                seen_url.add(url)
                try:
                    final, html = fetch_fn(url)
                except Exception:
                    continue
                # Thin search shells still count when they embed /job/ paths
                # (unit fixtures and Phenom JSON stubs can be <<500 chars).
                if not html or (len(html) < 80 and "/job/" not in html):
                    continue
                # Numeric requisition queries: accept the single hit even if the
                # path slug is sparse; title queries stay strict.
                req_query = bool(re.fullmatch(r"\d{5,}", q))
                path = _pick_careers_job_path(
                    html,
                    title=title,
                    location=location,
                    require_title_match=not req_query,
                )
                if not path:
                    continue
                if path.startswith("http"):
                    cand = path
                else:
                    cand = f"https://{host}{path}"
                try:
                    import resolve_apply_urls as rau

                    if rau.is_unwrap_destination_url(cand) and (
                        rau.company_matches_url(company, cand)
                        or rau.looks_like_job_apply_url(cand)
                    ):
                        return cand
                except ImportError:
                    if "jobs." in cand or "/job/" in cand:
                        return cand
    return None


def extract_adzuna_listing(
    job: dict | None,
    *,
    allow_playwright: bool = False,
    playwright_unwrap_fn=None,
    fetch_follow_fn=None,
    board_search_fn=None,
    skip_tracker: bool = False,
) -> dict[str, Any]:
    """One Adzuna listing pass: HTML JD + HTTP unwrap (Playwright last resort).

    Happy path:
      GET details HTML → JobPosting JD + Apply /land/ad/ href → follow redirects
      to employer careers (jobs.sap.com, Greenhouse, …).

    When Adzuna Apply is bot-walled (common), recover via careers HTML and/or
    free ATS board APIs (Ashby/GH/Lever) — no public SERP. Playwright is
    opt-in last resort only (``allow_playwright``). Never submits, never CAPTCHA.
    """
    if not isinstance(job, dict):
        return _listing_payload(reason="not_adzuna", message="not an Adzuna job")
    if not is_adzuna_job(job):
        return _listing_payload(reason="not_adzuna", message="not an Adzuna job")
    url = job_adzuna_url(job)
    if not url:
        jd_text, jd_method = _jd_from_job_record(job)
        return _listing_payload(
            jd_text=jd_text,
            jd_method=jd_method,
            reason="adzuna_jd" if jd_text else "no_adzuna_url",
            message=None if jd_text else "No Adzuna land/details URL on job",
        )

    apply_url: str | None = None
    conf = "low"
    reason = "no_ats_host"
    method = "adzuna_listing"
    score = 0.0
    message: str | None = None
    page_html = ""

    try:
        import resolve_apply_urls as rau
    except ImportError as exc:
        jd_text, jd_method = _jd_from_job_record(job)
        return _listing_payload(
            jd_text=jd_text,
            jd_method=jd_method,
            reason="resolver_unavailable",
            message=str(exc)[:200],
        )

    company = str(job.get("company") or "").strip()
    # Prefer /details/{id} for JD + Apply UI; land/ad is often an Appcast shell.
    details_url = rau.adzuna_details_url(url)
    fetch_url = details_url or url
    # Cookie-jar HTTP session so details → /land/ad/ hops share cookies.
    fetch = fetch_follow_fn
    if fetch is None and not skip_tracker:
        fetch = rau._make_http_get_follow(referer=fetch_url)  # noqa: SLF001

    # Host backoff: do not GET Adzuna / Appcast again. ATS and careers still run.
    if skip_tracker or fetch is None:
        final_url, page_html = "", ""
    else:
        try:
            final_url, page_html = fetch(fetch_url)
        except Exception:
            final_url, page_html = "", ""

    def _board_html_usable(html: str) -> bool:
        if not html:
            return False
        if not rau._html_looks_like_challenge(html):
            return True
        # WAF shells sometimes still carry the Apply tracker.
        low = html.lower()
        return "click.appcast.io" in low or "/land/ad/" in low

    # Details is often WAF'd. Also try the stored URL and /land/ad/{id}
    # even when the stored URL is already /details/ (then fetch_url == url).
    if fetch is not None and not skip_tracker and not _board_html_usable(page_html):
        land_url = rau.adzuna_land_url(url)
        for alt in (url, land_url):
            if not alt or alt == fetch_url:
                continue
            try:
                alt_final, alt_html = fetch(alt)
            except Exception:
                continue
            if _board_html_usable(alt_html):
                final_url, page_html = alt_final, alt_html
                break
            if alt_html and not page_html:
                final_url, page_html = alt_final, alt_html

    # Easy Apply badge → tag and keep (same category as LinkedIn).
    if page_html and html_has_adzuna_easy_apply_markers(page_html):
        jd_text = _jd_from_adzuna_html(page_html, page_url=final_url or fetch_url)
        jd_method: str | None = "adzuna_html" if jd_text else None
        if not jd_text:
            jd_text, jd_method = _jd_from_job_record(job)
        return _listing_payload(
            jd_text=jd_text,
            jd_method=jd_method,
            reason="easy_apply",
            method="adzuna_easy_apply",
            message=_ADZUNA_EASY_APPLY_MESSAGE,
            confidence="low",
            score=0.0,
        )

    def _acceptable_employer_dest(u: str | None) -> str | None:
        """Strict ATS/company careers (HTML mining, careers search, board API)."""
        s = rau._sanitize_unwrap_url(u or "")  # noqa: SLF001
        if not s or not rau.is_unwrap_destination_url(s):
            return None
        return s

    def _acceptable_hop_dest(u: str | None) -> str | None:
        """Post-Apply landing — aggregators OK (LinkedIn/Jooble/Indeed/…)."""
        s = rau._sanitize_unwrap_url(u or "")  # noqa: SLF001
        if not s or not rau.is_adzuna_apply_hop_destination_url(s):
            return None
        return s

    dest = None
    hop_notes: dict[str, Any] = {}
    # HTTP redirect that already left Adzuna (may be aggregator).
    if final_url:
        dest = _acceptable_hop_dest(final_url)
    # HTML mining: prefer real ATS only (ignore Adzuna-page LinkedIn chrome).
    if not dest and page_html:
        dest = _acceptable_employer_dest(
            rau.pick_unwrap_destination(
                rau.extract_apply_destinations_from_board_html(
                    page_html, final_url or fetch_url
                ),
                company=company,
                board_url=url,
                accept_aggregators=False,
            )
        )
    if not dest and fetch is not None and not skip_tracker:
        # Shared unwrap: Apply hrefs + /land/ad/ redirect hops (aggregators OK).
        dest = _acceptable_hop_dest(
            rau.unwrap_intermediate_board_url(
                url,
                company=company,
                fetch_follow_fn=fetch,
                notes=hop_notes,
                prefetched=(final_url, page_html)
                if page_html and (url == fetch_url or url == final_url)
                else None,
            )
        )
        if not dest and details_url and details_url != url:
            dest = _acceptable_hop_dest(
                rau.unwrap_intermediate_board_url(
                    details_url,
                    company=company,
                    fetch_follow_fn=fetch,
                    notes=hop_notes,
                    prefetched=(final_url, page_html)
                    if page_html and details_url == fetch_url
                    else None,
                )
            )

    # JD early — needed for requisition-ID careers recovery when land/ad is WAF'd.
    jd_text = _jd_from_adzuna_html(page_html, page_url=final_url or fetch_url)
    jd_method: str | None = "adzuna_html" if jd_text else None
    if not jd_text:
        jd_text, jd_method = _jd_from_job_record(job)

    if not dest:
        careers = employer_apply_from_jd_html(
            company=company,
            title=str(job.get("title") or "").strip(),
            location=str(job.get("location") or "").strip(),
            jd_text=jd_text,
            fetch_fn=fetch,
        )
        dest = _acceptable_employer_dest(careers)
        if dest:
            reason = "careers_search"
            method = "adzuna_careers_html"

    # Free ATS board APIs (Ashby/GH/Lever) when Adzuna Apply href is WAF'd /
    # only points at /land/ad/. Same path resolve_apply_urls uses — no SERP.
    if not dest:
        title = str(job.get("title") or "").strip()
        search = board_search_fn
        if search is None:
            search = rau.search_ats_boards
        try:
            board_hits = search(company, title) if company and title else []
        except Exception:
            board_hits = []
        for hit in board_hits or []:
            cand = _acceptable_employer_dest(hit)
            if not cand:
                continue
            # Prefer hits that match the employer name on the ATS host/slug.
            if company and not (
                rau.company_matches_url(company, cand)
                or rau.companies_match(
                    company, rau._host(cand).split(".")[0] if rau._host(cand) else ""
                )
            ):
                # Still accept known ATS job URLs with title-matched board API
                # (registry slug may be horizon3ai for company Horizon3).
                if not rau.is_known_ats_url(cand):
                    continue
            dest = cand
            reason = "ats_board_api"
            method = "ats_board_api"
            break

    # Employer URL already written in the Adzuna/API description.
    if not dest and jd_text:
        try:
            from apply_urls import extract_ats_urls_from_text
        except ImportError:
            extract_ats_urls_from_text = None  # type: ignore[assignment]
        if extract_ats_urls_from_text is not None:
            for cand_url in extract_ats_urls_from_text(jd_text):
                cand = _acceptable_employer_dest(cand_url)
                if not cand:
                    continue
                dest = cand
                reason = "ats_in_jd"
                method = "jd_text"
                break

    # Playwright last resort after HTML+HTTP+careers+board miss.
    # When the Apply hop was a WAF page, this click is what stores the dest.
    if not dest and allow_playwright and not skip_tracker:
        pw_fn = playwright_unwrap_fn
        if pw_fn is None:
            def pw_fn(u: str) -> str | None:
                return rau.unwrap_adzuna_playwright(
                    u, timeout_ms=_ADZUNA_PW_UNWRAP_TIMEOUT_MS
                )

        try:
            dest = _acceptable_hop_dest(pw_fn(url))
        except Exception:
            dest = None
        if dest:
            reason = "board_unwrap"
            method = "playwright_unwrap"

    if dest:
        scored = rau._unwrap_result(dest, company=company, board_url=url)  # noqa: SLF001
        if scored and scored.get("url"):
            candidate = str(scored.get("url") or "").strip() or None
            conf = str(scored.get("confidence") or "high")
            if method == "adzuna_careers_html":
                reason = "careers_search"
            elif method == "ats_board_api":
                reason = "ats_board_api"
            elif method == "jd_text":
                reason = "ats_in_jd"
            elif method == "playwright_unwrap":
                reason = "board_unwrap"
            else:
                reason = str(scored.get("reason") or "board_unwrap")
                method = str(scored.get("method") or "board_unwrap")
            score = float(scored.get("score") or 1.0)
            # Promote company careers hosts that match the employer.
            if (
                conf != "high"
                and candidate
                and rau.company_matches_url(company, candidate)
                and rau.looks_like_job_apply_url(candidate)
            ):
                conf = "high"
                score = 1.0
            # Board API already title-matched; product brands (Fin → Intercom)
            # won't match the ATS host — still accept known ATS job URLs.
            if (
                conf != "high"
                and candidate
                and method in ("ats_board_api", "jd_text")
                and rau.is_known_ats_url(candidate)
            ):
                conf = "high"
                score = 1.0
            # Apply→ATS hop (HTTP or Playwright) is authoritative even when
            # Adzuna mangles company ("Pty"); do not drop medium unwraps.
            if (
                conf != "high"
                and candidate
                and method in ("board_unwrap", "playwright_unwrap")
                and (
                    rau.is_unwrap_destination_url(candidate)
                    or rau.is_adzuna_apply_hop_destination_url(candidate)
                )
            ):
                conf = "high"
                score = 1.0
            if conf == "high" and candidate:
                apply_url = candidate
                message = None
            else:
                apply_url = None
                conf = "low"
                reason = "no_ats_host"
                method = "adzuna_listing"
                score = 0.0
                message = "No company/ATS apply URL on Adzuna — kept listing JD."

    # Tracker host is in backoff. Do not relabel the earlier wall as "no ATS",
    # and do not fetch Adzuna/Appcast again on this pass.
    if skip_tracker and not apply_url:
        return _listing_payload(
            jd_text=jd_text,
            jd_method=jd_method,
            reason="tracker_backed_off",
            method="adzuna_offhost",
            message="Apply tracker is backed off — no ATS or careers match yet.",
            confidence="low",
            score=0.0,
        )
    if apply_url:
        return _listing_payload(
            jd_text=jd_text,
            jd_method=jd_method,
            apply_url=apply_url,
            confidence=conf,
            reason=reason,
            method=method,
            message=message,
            score=score,
        )
    # Apply href existed but the hop was a WAF / bot check. Do not call that
    # "no ATS found" — we never saw a destination to accept or reject.
    if hop_notes.get("apply_hop_challenge"):
        challenge_msg = "Bot check / challenge page — stopped (never solve CAPTCHA)."
        try:
            challenge_msg = rau._DEFAULT_RESOLVE_MESSAGES["challenge"]  # noqa: SLF001
        except Exception:
            pass
        payload = _listing_payload(
            jd_text=jd_text,
            jd_method=jd_method,
            reason="challenge",
            method="adzuna_listing",
            message=challenge_msg,
            confidence="low",
            score=0.0,
        )
        wall = str(hop_notes.get("wall_host") or "").strip()
        if wall:
            payload["wall_host"] = wall
        return payload
    if jd_text:
        return _listing_payload(
            jd_text=jd_text,
            jd_method=jd_method,
            reason="adzuna_jd",
            method="adzuna_listing",
            message="No company/ATS apply URL on Adzuna — kept listing JD.",
        )
    return _listing_payload(
        reason="no_ats_host",
        message="Search did not find a company/ATS apply URL.",
    )

def should_stamp_pending_on_write(job: dict | None) -> bool:
    """Stamp only brand-new Adzuna rows that still need enrich."""
    if not adzuna_auto_enrich_enabled():
        return False
    if not isinstance(job, dict):
        return False
    if str(job.get("status") or "").strip().lower() != "discovered":
        return False
    return adzuna_job_needs_enrich(job)


def should_auto_enrich_adzuna_job(job: dict | None) -> bool:
    """Gate for last-stage auto Resolve & Fetch (new pending jobs only)."""
    if not adzuna_auto_enrich_enabled():
        return False
    if not isinstance(job, dict):
        return False
    if not job.get(PENDING_KEY):
        return False
    if job.get(AT_KEY):
        return False
    status = str(job.get("status") or "").strip().lower()
    if status in ("deleted", "merged", "applied", "blocked_captcha"):
        return False
    if status and status != "discovered":
        return False
    return adzuna_job_needs_enrich(job)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def mark_enrich_attempted(job_id: str, *, result: dict | None = None) -> None:
    """Clear pending and stamp once — never auto-retry / never backfill."""
    from jobs_lock import locked_job_for_write

    now = _now_iso()
    with locked_job_for_write(str(job_id)) as job:
        if not job:
            return
        job.pop(PENDING_KEY, None)
        job[AT_KEY] = now
        if isinstance(result, dict):
            reason = str(result.get("reason") or result.get("deleted_reason") or "")
            if reason:
                job["adzuna_auto_enrich_reason"] = reason[:120]
        job["updated_at"] = now


def enrich_adzuna_job_once(job_id: str) -> dict[str, Any]:
    """Run Resolve & Fetch once; Easy Apply prune lives inside run_enrich."""
    from jobhunter import tasks

    snap = tasks._read_job(str(job_id))  # noqa: SLF001
    if snap is None:
        return {"ok": False, "error": "not found", "skipped": True}
    if not should_auto_enrich_adzuna_job(snap):
        if snap.get(PENDING_KEY) and not snap.get(AT_KEY):
            mark_enrich_attempted(str(job_id), result={"reason": "not_needed"})
        return {"ok": True, "skipped": True, "reason": "gate"}

    code, body = tasks.run_enrich(str(job_id), {"force": False, "write": True})
    out = dict(body) if isinstance(body, dict) else {"ok": code == 200}
    out.setdefault("ok", code == 200 and not out.get("error"))
    out["http_status"] = code
    mark_enrich_attempted(str(job_id), result=out)
    return out


def _jobs_for_ids(ids: list[str]) -> list[dict]:
    """Rows for these ids only. Never hydrates the full jobs store."""
    try:
        from linkedin_auto_enrich import _jobs_for_ids as _shared
    except Exception:
        _shared = None
    if _shared is not None:
        return _shared(ids)
    from jobs_lock import locked_jobs_for_read

    want = {str(x) for x in ids if x}
    with locked_jobs_for_read() as data:
        return [
            j
            for j in (data.get("jobs") or [])
            if isinstance(j, dict) and str(j.get("id") or "") in want
        ]


def enrich_adzuna_ids(job_ids: list[str]) -> dict[str, Any]:
    """Last-stage enrich for a batch of newly added ids (poll / completion)."""
    ids = [str(x) for x in job_ids if x]
    summary: dict[str, Any] = {
        "ok": True,
        "attempted": 0,
        "enriched": 0,
        "pruned_easy_apply": 0,
        "skipped": 0,
        "errors": [],
    }
    if not adzuna_auto_enrich_enabled() or not ids:
        summary["skipped"] = len(ids)
        return summary

    candidates: list[str] = []
    for job in _jobs_for_ids(ids):
        jid = str(job.get("id") or "")
        if jid and should_auto_enrich_adzuna_job(job):
            candidates.append(jid)

    summary["skipped"] = len(ids) - len(candidates)
    for jid in candidates:
        summary["attempted"] += 1
        try:
            out = enrich_adzuna_job_once(jid)
        except Exception as exc:  # pragma: no cover
            summary["errors"].append(f"{jid}:{exc}")
            summary["ok"] = False
            continue
        if out.get("skipped"):
            summary["skipped"] += 1
            continue
        if out.get("pruned") or out.get("deleted_reason") == "easy_apply":
            summary["pruned_easy_apply"] += 1
            continue
        if out.get("captcha") or out.get("reason") == "blocked_captcha":
            summary["errors"].append(f"{jid}:blocked_captcha")
            continue
        if out.get("ok"):
            summary["enriched"] += 1
        elif out.get("error"):
            summary["errors"].append(f"{jid}:{out.get('error')}")
    if summary["errors"]:
        summary["errors"] = summary["errors"][:8]
    return summary
