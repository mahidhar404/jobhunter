#!/usr/bin/env python3
"""Extract company/title/location/description from a job posting URL,
programmatically, no agent/LLM involved - backs the dashboard's
"paste an apply link" manual-add feature.

Three tiers, tried in order, each one only reached if the previous one
doesn't apply or doesn't have an answer:

1. Known-unreachable platforms - detected up front and skipped
   immediately, not attempted: iCIMS is Akamai-protected (see PLAYBOOK.md
   Hard Rules - this project never tries to bypass that), and LinkedIn
   requires the authenticated browser session this script doesn't have
   (verified live: an unauthenticated fetch gets a stripped page with no
   job data at all). Workday HTML is also Akamai-protected, but Workday
   posting URLs are fetched via the public ``/wday/cxs/…`` JSON API (tier 2).
2. Known ATS platforms (Greenhouse/Lever/Ashby/Recruitee/Personio/
   SmartRecruiters/Rippling/Breezy) - each has a public API or board
   page already used by scrape_ats.py for bulk board scraping. This
   calls the same APIs for just the one job in the URL, verified live
   against real postings. Deliberately does NOT reuse scrape_ats.py's
   scrape_*() wrapper functions directly - those filter by
   RELEVANT_KEYWORDS, which would wrongly hide a manually-pasted job
   whose title happens not to match that list (the user already made the
   relevance call by pasting it).
3. Generic fallback for everything else - schema.org JobPosting ld+json
   first (verified: not present on Greenhouse/LinkedIn/this Panasonic
   career page in live testing, but a real, common pattern many direct
   company career sites use for Google for Jobs indexing), then
   trafilatura's general-purpose content extraction with a minimum
   length floor (verified live: a JS-rendered career page returns only
   ~180 chars of nav-menu junk when fetched with a plain HTTP request -
   below the floor, this is correctly treated as "nothing useful found"
   rather than accepted as a real but tiny description).
4. Headless Playwright render - only if HTTP HTML was missing or too
   thin. Re-runs schema.org + trafilatura on the rendered DOM. Never
   used for iCIMS/LinkedIn (tier 1). Never solves CAPTCHA.

Usage:
  python3 extract_job_posting.py URL
    Prints {"company", "title", "location", "description", "apply_url"}
    as JSON to stdout on success. Exits 1 with nothing on stdout if
    nothing usable could be extracted (including tier-1 skips) - the
    caller should fall back to the agent's own browser tool, exactly the
    behavior that already existed before this script did.
"""
import argparse
import html as html_module
import json
import re
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit, urlparse
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).parent))
from scrape_ats import (  # noqa: E402
    fetch_json,
    fetch_xml,
    TransientFetchError,
    clean_html_content,
    lever_compose_description,
    smartrecruiters_api_posting_id,
    smartrecruiters_description_from_detail,
    rippling_description_from_detail,
    description_from_jobposting_ldjson,
    description_from_job_html,
)
from apply_urls import (  # noqa: E402
    extract_ats_urls_from_text,
    is_aggregator_url,
    normalize_url,
    prefer_apply_url,
)
from jd_quality import (  # noqa: E402
    classify_jd_text,
    looks_like_heading_only_shell,
    looks_like_unrendered_template,
)

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
MIN_DESCRIPTION_CHARS = 200  # below this, treat a generic-fallback extraction as noise, not a real JD

UNREACHABLE_PATTERNS = {
    "icims (Akamai-protected)": re.compile(r"icims\.com"),
    "linkedin (needs authenticated session)": re.compile(r"linkedin\.com"),
    # Indeed viewjob/rc URLs return HTTP 401 to this worker. Do not spend
    # a Playwright launch on them.
    "indeed (HTTP 401)": re.compile(r"(?:^|[./])indeed\.com", re.I),
}

WORKDAY_HOST_RE = re.compile(
    r"https?://(?P<tenant>[\w-]+)\.wd(?P<dc>\d+)\.myworkdayjobs\.com",
    re.I,
)
WORKDAY_SITE_JOB_RE = re.compile(
    r"(?:/(?P<locale>[a-z]{2}-[A-Z]{2}))?"
    r"/(?P<site>[^/]+)"
    r"(?P<job_path>/job/.+)",
    re.I,
)

GREENHOUSE_RE = re.compile(r"(?:boards|job-boards)\.greenhouse\.io/([^/]+)/jobs/(\d+)")
LEVER_RE = re.compile(r"jobs\.lever\.co/([^/]+)/([0-9a-f-]+)")
ASHBY_RE = re.compile(r"jobs\.ashbyhq\.com/([^/]+)/([0-9a-f-]+)")


def is_json_board_job_url(url: str) -> bool:
    """True when the URL is a Greenhouse / Lever / Ashby posting we can fetch as JSON."""
    u = url or ""
    return bool(GREENHOUSE_RE.search(u) or LEVER_RE.search(u) or ASHBY_RE.search(u))


RECRUITEE_RE = re.compile(r"([a-z0-9-]+)\.recruitee\.com/o/([^/?]+)")
PERSONIO_RE = re.compile(r"([a-z0-9-]+)\.jobs\.personio\.(?:com|de)")
SMARTRECRUITERS_RE = re.compile(r"jobs\.smartrecruiters\.com/([^/?#]+)/([^/?#]+)")
RIPPLING_RE = re.compile(r"ats\.rippling\.com/([^/?#]+)/jobs/([^/?#]+)")
BREEZY_RE = re.compile(r"([a-z0-9-]+)\.breezy\.hr/p/([^/?#]+)")
JAZZHR_RE = re.compile(r"applytojob\.com", re.I)
_APPLY_PATH_SUFFIXES = ("/apply", "/application", "/applications")

# Aggregator landing pages (Adzuna / Indeed / …) often JS-redirect to a second
# board (ZipRecruiter /kn/, Indeed viewjob, …) where the full JD lives.
_AGGREGATOR_JS_REDIRECT_RE = re.compile(
    r'window\.location(?:\.replace)?\s*\(\s*["\'](https?://[^"\']+)["\']',
    re.I,
)
_META_REFRESH_RE = re.compile(
    r'http-equiv=["\']refresh["\'][^>]*content=["\'][^"\']*url=(https?://[^"\']+)',
    re.I,
)
ADZUNA_LAND_RE = re.compile(
    r"https?://(?:www\.)?adzuna\.(?:com|in)/land/ad/(\d+)",
    re.I,
)

_LANDING_DEST_PATTERNS = (
    re.compile(r"https?://(?:www\.)?ziprecruiter\.com/(?:kn/|jobs/v2/)[^\s\"'<>]+", re.I),
    re.compile(
        r"https?://(?:www\.)?indeed\.com/(?:viewjob|pagead/clk|rc/clk)[^\s\"'<>]+",
        re.I,
    ),
    re.compile(r"https?://(?:www\.)?glassdoor\.com/job-listing/[^\s\"'<>]+", re.I),
    re.compile(r"https?://(?:www\.)?simplyhired\.com/[^\s\"'<>]+", re.I),
    re.compile(r"https?://(?:www\.)?talent\.com/[^\s\"'<>]+", re.I),
)


def posting_url(url: str) -> str:
    """Job posting page for ATS apply URLs (strip trailing /apply, /application).

    JazzHR listings live at ``{slug}.applytojob.com/apply/{id}/...`` — that
    ``/apply/`` is the posting, not a suffix, so those URLs are left intact.
    """
    raw = (url or "").strip()
    if not raw:
        return raw
    parts = urlsplit(raw)
    if "applytojob.com" in (parts.netloc or "").lower():
        return raw
    path = parts.path.rstrip("/")
    lowered = path.lower()
    for suffix in _APPLY_PATH_SUFFIXES:
        if lowered.endswith(suffix):
            path = path[: -len(suffix)]
            return urlunsplit((parts.scheme, parts.netloc, path, "", ""))
    return raw


def _adzuna_details_url(url: str) -> str | None:
    """Adzuna ``/land/ad/{id}`` is a click-tracker shell; ``/details/{id}`` has the JD."""
    m = ADZUNA_LAND_RE.search(url or "")
    if not m:
        return None
    parts = urlparse(url or "")
    host = parts.netloc or "www.adzuna.com"
    return f"https://{host}/details/{m.group(1)}"


def jd_fetch_urls(*urls: str) -> list[str]:
    """Posting URL first, then the original (apply) URL.

    Adzuna ``/land/ad/{id}`` is a click-tracker shell. Historically
    ``/details/{id}`` held the JD, but that path is often 404 now — try the
    land/posting URL first and only fall back to details afterward.
    """
    out: list[str] = []
    for url in urls:
        if not (url or "").strip():
            continue
        raw = url.strip()
        candidates: list[str] = []
        for candidate in (posting_url(raw), raw):
            if candidate and candidate not in candidates:
                candidates.append(candidate)
        details = _adzuna_details_url(raw)
        if details and details not in candidates:
            candidates.append(details)
        for candidate in candidates:
            if candidate not in out:
                out.append(candidate)
    return out


def _is_lever_apply_url(url: str) -> bool:
    return bool(LEVER_RE.search(url or "")) and posting_url(url) != (url or "").strip()


def fetch_html(url: str) -> str | None:
    """HTTP fetch: Scrapling chrome-TLS when available, else urllib.

    Returns thin SPA shells so the browser tier can hydrate them. Hard
    challenge walls / 4xx return None (or fall through to urllib).
    """
    try:
        from scrapling_fetch import fetch_http_scrapling, scrapling_available

        if scrapling_available():
            result = fetch_http_scrapling(url, timeout=20.0)
            if result.status in (404, 410):
                return None
            if result.usable and result.html:
                return result.html
            if result.challenge or (result.status is not None and result.status >= 400):
                pass  # fall through to urllib
    except ImportError:
        pass
    req = Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Encoding": "gzip, deflate",
    })
    try:
        with urlopen(req, timeout=20) as resp:
            from http_decode import decode_http_body

            raw = decode_http_body(resp.read(), resp.headers.get("Content-Encoding"))
            return raw.decode("utf-8", errors="replace")
    except (URLError, HTTPError):
        return None


def try_greenhouse(url: str) -> dict | None:
    m = GREENHOUSE_RE.search(url)
    if not m:
        return None
    slug, job_id = m.groups()
    try:
        data = fetch_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{job_id}?content=true", enable_404_circuit=True)
    except TransientFetchError:
        return None
    if not data:
        return None
    return {
        "company": data.get("company_name") or slug,
        "title": data.get("title") or "",
        "location": (data.get("location") or {}).get("name"),
        "description": clean_html_content(data.get("content") or ""),
    }


def try_lever(url: str) -> dict | None:
    m = LEVER_RE.search(url)
    if not m:
        return None
    slug, posting_id = m.groups()
    try:
        data = fetch_json(f"https://api.lever.co/v0/postings/{slug}/{posting_id}?mode=json", enable_404_circuit=True)
    except TransientFetchError:
        return None
    if not data or not isinstance(data, dict):
        return None
    cat = data.get("categories") or {}
    return {
        "company": slug,
        "title": data.get("text") or "",
        "location": cat.get("location"),
        "description": lever_compose_description(data),
    }


def parse_workday_job_url(url: str) -> dict | None:
    """Parse tenant/site/job_path from a Workday posting or apply URL."""
    raw = (url or "").strip()
    if not raw:
        return None
    parts = urlsplit(raw)
    host_m = WORKDAY_HOST_RE.match(f"{parts.scheme}://{parts.netloc}")
    if not host_m:
        return None
    path = parts.path.rstrip("/")
    lowered = path.lower()
    for suffix in _APPLY_PATH_SUFFIXES:
        if lowered.endswith(suffix):
            path = path[: -len(suffix)]
            break
    path_m = WORKDAY_SITE_JOB_RE.match(path)
    if not path_m:
        return None
    return {
        "tenant": host_m.group("tenant"),
        "site": path_m.group("site"),
        "job_path": path_m.group("job_path"),
        "base": f"{parts.scheme}://{parts.netloc}",
    }


def try_workday(url: str) -> dict | None:
    """Fetch one Workday posting via the public CXS JSON API."""
    parsed = parse_workday_job_url(url)
    if not parsed:
        return None
    detail_url = (
        f"{parsed['base']}/wday/cxs/{parsed['tenant']}/{parsed['site']}"
        f"{parsed['job_path']}"
    )
    try:
        data = fetch_json(detail_url, enable_404_circuit=True)
    except TransientFetchError:
        return None
    if not isinstance(data, dict):
        return None
    info = data.get("jobPostingInfo") or {}
    desc = clean_html_content(info.get("jobDescription") or "")
    if len(desc) < MIN_DESCRIPTION_CHARS:
        return None
    title = info.get("title") or info.get("jobPostingTitle") or ""
    location = info.get("location") or info.get("jobRequisitionLocation") or ""
    if isinstance(location, dict):
        location = location.get("descriptor") or location.get("name") or ""
    org = data.get("hiringOrganization") or {}
    company = org.get("name") if isinstance(org, dict) else parsed["tenant"]
    return {
        "company": company or parsed["tenant"],
        "title": title or "",
        "location": location or None,
        "description": desc,
    }


def try_ashby(url: str) -> dict | None:
    m = ASHBY_RE.search(url)
    if not m:
        return None
    slug, job_id = m.groups()
    try:
        data = fetch_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    except TransientFetchError:
        return None
    if not data:
        return None
    for job in data.get("jobs", []):
        if job_id in (job.get("jobUrl") or "") or job_id in (job.get("applyUrl") or ""):
            return {
                "company": slug,
                "title": job.get("title") or "",
                "location": job.get("location"),
                "description": job.get("descriptionPlain") or "",
            }
    return None


def try_recruitee(url: str) -> dict | None:
    m = RECRUITEE_RE.search(url)
    if not m:
        return None
    slug, offer_slug = m.groups()
    try:
        data = fetch_json(f"https://{slug}.recruitee.com/api/offers/")
    except TransientFetchError:
        return None
    if not data:
        return None
    for job in data.get("offers", []):
        careers_url = job.get("careers_url") or ""
        if offer_slug in careers_url:
            return {
                "company": job.get("company_name") or slug,
                "title": job.get("title") or "",
                "location": job.get("location"),
                "description": job.get("description") or "",
            }
    return None


def try_personio(url: str) -> dict | None:
    m = PERSONIO_RE.search(url)
    if not m:
        return None
    slug = m.group(1)
    try:
        root = fetch_xml(f"https://{slug}.jobs.personio.de/xml?language=en")
    except TransientFetchError:
        return None
    if root is None:
        return None
    # Personio has no per-job URL (see scrape_builtin.py/scrape_ats.py's
    # own notes on this) - match by position id fragment if present in
    # the pasted URL, otherwise this can't disambiguate and bails out.
    frag_match = re.search(r"#(\d+)", url)
    for pos in root.findall("position"):
        pos_id = pos.findtext("id") or ""
        if frag_match and frag_match.group(1) != pos_id:
            continue
        descriptions = []
        for jd in pos.findall("jobDescriptions/jobDescription"):
            name = jd.findtext("name") or ""
            value = jd.findtext("value") or ""
            descriptions.append(f"{name}\n{value}" if name else value)
        return {
            "company": pos.findtext("subcompany") or slug,
            "title": pos.findtext("name") or "",
            "location": pos.findtext("office"),
            "description": "\n\n".join(d for d in descriptions if d),
        }
    return None


def try_smartrecruiters(url: str) -> dict | None:
    m = SMARTRECRUITERS_RE.search(url)
    if not m:
        return None
    slug, job_id = m.groups()
    api_id = smartrecruiters_api_posting_id(job_id)
    if not api_id:
        return None
    try:
        data = fetch_json(
            f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{api_id}",
            enable_404_circuit=True,
        )
    except TransientFetchError:
        return None
    if not data or not isinstance(data, dict):
        return None
    loc = data.get("location") or {}
    location = ", ".join(
        p for p in (loc.get("city"), loc.get("region"), loc.get("country")) if p
    ) or None
    company = data.get("company") or {}
    company_name = company.get("name") if isinstance(company, dict) else None
    return {
        "company": company_name or slug,
        "title": data.get("name") or "",
        "location": location,
        "description": smartrecruiters_description_from_detail(data),
    }


def try_rippling(url: str) -> dict | None:
    m = RIPPLING_RE.search(url)
    if not m:
        return None
    slug, uuid = m.groups()
    try:
        data = fetch_json(f"https://ats.rippling.com/api/v1/board/{slug}/jobs/{uuid}", enable_404_circuit=True)
    except TransientFetchError:
        return None
    if not data or not isinstance(data, dict):
        return None
    locs = data.get("workLocations") or []
    location = None
    if isinstance(locs, list) and locs:
        first = locs[0]
        if isinstance(first, dict):
            location = first.get("label") or first.get("name")
    return {
        "company": data.get("companyName") or slug,
        "title": data.get("name") or "",
        "location": location,
        "description": rippling_description_from_detail(data),
    }


def try_breezy(url: str) -> dict | None:
    m = BREEZY_RE.search(url)
    if not m:
        return None
    slug, _fid = m.groups()
    html = fetch_html(url)
    if not html:
        return None
    description = description_from_job_html(html)
    if not description:
        return None
    # Prefer ld+json metadata when present
    title = None
    company = slug
    location = None
    for block in re.findall(
        r'<script type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S | re.I
    ):
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        candidates = data if isinstance(data, list) else [data]
        for item in candidates:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                title = item.get("title") or title
                org = item.get("hiringOrganization") or {}
                if isinstance(org, dict) and org.get("name"):
                    company = org["name"]
                loc = item.get("jobLocation") or {}
                address = loc.get("address") if isinstance(loc, dict) else None
                if isinstance(address, dict):
                    location = ", ".join(
                        v for v in (address.get("addressLocality"), address.get("addressRegion")) if v
                    ) or location
    return {
        "company": company,
        "title": title or "",
        "location": location,
        "description": description,
    }


def try_jazzhr(url: str) -> dict | None:
    """JazzHR / applytojob.com — SSR JD in #job-description, often no JobPosting."""
    if not JAZZHR_RE.search(url or ""):
        return None
    html = fetch_html(url)
    if not html:
        return None
    description = description_from_job_html(html)
    if not (description or "").strip():
        return None
    title = None
    m = re.search(r"<title>([^<]*)</title>", html, re.I)
    if m:
        title = m.group(1).strip()
        title = re.sub(r"\s+-\s+.*$", "", title).strip() or title
    company = None
    loc = None
    soup_m = re.search(
        r'<meta property="og:description" content="Apply to ([^"]+) at ([^"]+) in ([^".]+)',
        html,
    )
    if soup_m:
        title = title or soup_m.group(1).strip()
        company = soup_m.group(2).strip()
        loc = soup_m.group(3).strip()
    return {
        "company": company,
        "title": title or "",
        "location": loc,
        "description": description,
    }


KNOWN_ATS_TRIERS = [
    try_greenhouse,
    try_lever,
    try_ashby,
    try_workday,
    try_recruitee,
    try_personio,
    try_smartrecruiters,
    try_rippling,
    try_breezy,
    try_jazzhr,
]


def _usable_extracted_description(text: str | None, *, min_chars: int) -> str:
    """Return description text only when it is a usable posting, not a wall/shell."""
    desc = (text or "").strip()
    if not desc or len(desc) < min_chars:
        return ""
    if looks_like_unrendered_template(desc):
        return ""
    kind = classify_jd_text(desc)
    if kind in ("template", "blocked"):
        return ""
    if looks_like_heading_only_shell(desc):
        return ""
    return desc


def try_schema_org_jsonld(html: str) -> dict | None:
    for block in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S):
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        candidates = data if isinstance(data, list) else [data]
        for item in candidates:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                org = item.get("hiringOrganization") or {}
                loc = item.get("jobLocation") or {}
                address = loc.get("address") if isinstance(loc, dict) else None
                location = None
                if isinstance(address, dict):
                    location = ", ".join(
                        v for v in (address.get("addressLocality"), address.get("addressRegion")) if v
                    ) or None
                return {
                    "company": org.get("name") if isinstance(org, dict) else None,
                    "title": item.get("title"),
                    "location": location,
                    "description": clean_html_content(item.get("description") or ""),
                }
    return None


def try_generic_fallback(url: str, html: str) -> dict | None:
    import trafilatura

    text = trafilatura.extract(html, include_comments=False, include_tables=False)
    text = _usable_extracted_description(text, min_chars=MIN_DESCRIPTION_CHARS)
    if not text:
        return None  # nav junk, SPA shell, or unrendered template — not a real JD

    title = None
    m = re.search(r"<title>([^<]*)</title>", html)
    if m:
        title = m.group(1).strip()

    return {
        "company": None,  # not confidently extractable without a known pattern - left for the agent/user to fill in
        "title": title,
        "location": None,
        "description": text,
    }


def _attach_apply_url(result: dict, page_url: str) -> dict:
    """Prefer an ATS/company link found in the JD over an aggregator page URL.

    Never clears apply_url — if nothing better is found, keep page_url.
    """
    desc = result.get("description") or ""
    ats_hits = extract_ats_urls_from_text(desc)
    best = prefer_apply_url(*(ats_hits + [result.get("apply_url"), page_url]))
    result["apply_url"] = best or page_url
    if is_aggregator_url(page_url) and best and not is_aggregator_url(best):
        result["source_url"] = page_url
    return result


def _parse_html_tiers(url: str, html: str) -> dict | None:
    """schema.org then trafilatura on already-fetched HTML."""
    html_ats = extract_ats_urls_from_text(html)
    result = try_schema_org_jsonld(html)
    schema_desc = _usable_extracted_description(
        (result or {}).get("description"), min_chars=MIN_DESCRIPTION_CHARS
    )
    if result and schema_desc:
        result["description"] = schema_desc
        if html_ats:
            result["apply_url"] = prefer_apply_url(*(html_ats + [url]))
        return _attach_apply_url(result, url)

    # HTTP body JD (JazzHR #job-description and similar) when schema.org is Organization-only.
    html_desc = _usable_extracted_description(
        description_from_job_html(html),
        min_chars=min(MIN_DESCRIPTION_CHARS, 80),
    )
    if html_desc:
        title = None
        m = re.search(r"<title>([^<]*)</title>", html, re.I)
        if m:
            title = m.group(1).strip()
        result = {
            "company": None,
            "title": title,
            "location": None,
            "description": html_desc,
        }
        if html_ats:
            result["apply_url"] = prefer_apply_url(*(html_ats + [url]))
        return _attach_apply_url(result, url)

    result = try_generic_fallback(url, html)
    if result:
        if html_ats:
            result["apply_url"] = prefer_apply_url(*html_ats, url)
        return _attach_apply_url(result, url)
    return None


def _url_unreachable(url: str) -> str | None:
    for platform, pattern in UNREACHABLE_PATTERNS.items():
        if pattern.search(url or ""):
            return platform
    return None


def aggregator_landing_destinations(html: str, page_url: str) -> list[str]:
    """Pull offsite apply/redirect targets from aggregator landing HTML."""
    blob = html_module.unescape(html or "")
    if not blob.strip():
        return []
    seen: set[str] = set()
    out: list[str] = []

    def _add(raw: str) -> None:
        u = (raw or "").strip().rstrip(".,;:!?)")
        if not u.startswith("http"):
            return
        # Appcast click-tracking links 403 for bots — not a JD source.
        if "appcast.io" in u.lower():
            return
        key = u.lower()
        if key in seen:
            return
        seen.add(key)
        out.append(u)

    for m in _AGGREGATOR_JS_REDIRECT_RE.finditer(blob):
        _add(m.group(1))
    for m in _META_REFRESH_RE.finditer(blob):
        _add(m.group(1))
    for pattern in _LANDING_DEST_PATTERNS:
        for m in pattern.finditer(blob):
            _add(m.group(0))
    for u in extract_ats_urls_from_text(blob):
        _add(u)
    return out


def jd_extract_candidates(url: str, *, prefetched_html: str | None = None) -> list[str]:
    """Primary posting URL(s) plus aggregator redirect unwrap targets."""
    primary = jd_fetch_urls(url)
    if not is_aggregator_url(url):
        return primary
    html = prefetched_html
    if html is None:
        html = fetch_html(url)
    expanded: list[str] = list(primary)
    for dest in aggregator_landing_destinations(html or "", url):
        if _url_unreachable(dest):
            continue
        for cand in jd_fetch_urls(dest):
            if cand not in expanded:
                expanded.append(cand)
    return expanded


def _browser_candidate_order(candidates: list[str], source_url: str) -> list[str]:
    """Prefer unwrapped board/ATS URLs before re-fetching the aggregator shell."""
    if not is_aggregator_url(source_url):
        return candidates
    source = (source_url or "").strip()
    source_key = normalize_url(source) or source.lower()
    offsite: list[str] = []
    onsite: list[str] = []
    for cand in candidates:
        key = normalize_url(cand) or (cand or "").strip().lower()
        if key and key != source_key:
            offsite.append(cand)
        else:
            onsite.append(cand)
    return offsite + onsite


def extract(url: str, *, allow_playwright: bool = True) -> dict | None:
    skip = _url_unreachable(url)
    if skip:
        print(f"skipping: {skip} can't be fetched programmatically", file=sys.stderr)
        return None

    candidates = jd_extract_candidates(url)
    for cand in candidates:
        if _url_unreachable(cand):
            continue
        for trier in KNOWN_ATS_TRIERS:
            result = trier(cand)
            desc = (result or {}).get("description") or ""
            if looks_like_unrendered_template(desc):
                continue
            if result and desc.strip():
                return _attach_apply_url(result, url)

    for cand in candidates:
        if _url_unreachable(cand):
            continue
        html = fetch_html(cand)
        if html:
            parsed = _parse_html_tiers(cand, html)
            if parsed:
                return _attach_apply_url(parsed, url)

    # Tier 4: Scrapling browser (optional) then headless Chromium.
    # Never iCIMS/LinkedIn. Never Lever /apply (JS challenge blob);
    # posting URL is tried instead. CAPTCHA solving stays off by default.
    if not allow_playwright:
        return None
    pw_fetch = None
    try:
        from pw_fetch_html import fetch_html_playwright as pw_fetch
    except ImportError:
        pw_fetch = None
    scrapling_browser = None
    try:
        from scrapling_fetch import fetch_browser_scrapling, scrapling_available

        if scrapling_available():
            scrapling_browser = fetch_browser_scrapling
    except ImportError:
        scrapling_browser = None
    if pw_fetch is None and scrapling_browser is None:
        print("browser fetch unavailable", file=sys.stderr)
        return None
    for cand in _browser_candidate_order(candidates, url):
        if _url_unreachable(cand) or _is_lever_apply_url(cand):
            continue
        html = None
        if scrapling_browser is not None:
            print(f"scrapling extract fallback: {cand}", file=sys.stderr)
            result = scrapling_browser(cand)
            if result.usable and result.html:
                html = result.html
        if not html and pw_fetch is not None:
            print(f"playwright extract fallback: {cand}", file=sys.stderr)
            html = pw_fetch(cand)
        if not html:
            continue
        parsed = _parse_html_tiers(cand, html)
        if parsed:
            return _attach_apply_url(parsed, url)
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    args = parser.parse_args()

    result = extract(args.url)
    if result is None:
        print("could not extract job details programmatically", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
