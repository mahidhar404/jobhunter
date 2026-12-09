#!/usr/bin/env python3
"""Classify and prefer job Application URLs (ATS/company over aggregators).

Additive / enrich semantics only:
- Prefer Greenhouse/Lever/Ashby/Workday/iCIMS/etc. (and non-aggregator https)
  over LinkedIn/Indeed/Glassdoor/etc.
- Never return None when at least one input URL was present.
- Never overwrite a good ATS/company URL with an aggregator URL.
- On failed resolution, keep the aggregator URL so the job stays visible.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse, urlunparse

# Host substrings — matched against netloc (lowercased, www. stripped).
AGGREGATOR_HOST_HINTS = (
    "linkedin.com",
    "indeed.com",
    "glassdoor.com",
    "ziprecruiter.com",
    "simplyhired.com",
    "monster.com",
    "dice.com",
    "careerbuilder.com",
    "builtin.com",
    "wellfound.com",
    "angel.co",
    "jooble.org",
    "snagajob.com",
    "talent.com",
    "remoteok.com",
    "remotive.com",
    "jobicy.com",
    "startup.jobs",
    "4dayweek.io",
    "news.ycombinator.com",
    "adzuna.com",
    "adzuna.in",
    "adzuna.co.uk",
    "adzuna.",  # any Adzuna TLD / subdomain (never final employer ATS)
    "weworkremotely.com",
    "authenticjobs.com",
    "jobspresso.co",
    "workingnomads.com",
    "workingnomads.co",
    # Job-mirror / scrape sites that mint path-token false positives in SERP score.
    "tryjeremy.com",
    "theladders.com",
    "opentalent.in",
    "opentalent.com",
    "himalayas.app",
    "shine.com",
    "jobright.ai",
    "tealhq.com",
    "jobleads.com",
)

# Intermediate job-board mirrors: look like careers pages but are not final
# apply destinations. Resolve must unwrap Apply href / HTTP redirects to a real
# ATS (Workday / Greenhouse / Ashby / Lever / company careers) before treating
# them as apply_url. Also counted as aggregators for preference / resolved checks.
INTERMEDIATE_BOARD_HOST_HINTS = (
    "pulsjob.com",
    "nodeflair.com",
    "gamesjobsdirect.com",
    "agenticcareers.com",
    "agenticcareers.io",
    # Sterling-style apply portals / mirrors that front Workday (not final ATS).
    "sterlingapply.com",
    "apply.sterling",
    # Adzuna Apply often meta-refresh / JS-redirects through Appcast click trackers
    # before the employer ATS (HTTP often 403; Playwright follows the hop).
    "appcast.io",
    "click.appcast.io",
)

# Known ATS / hosted apply platforms (prefer these over bare company career pages).
ATS_HOST_HINTS = (
    "greenhouse.io",
    "lever.co",
    "ashbyhq.com",
    "myworkdayjobs.com",
    "myworkdaysite.com",
    "icims.com",
    "smartrecruiters.com",
    "workable.com",
    "bamboohr.com",
    "recruitee.com",
    "personio.com",
    "personio.de",
    "jobvite.com",
    "taleo.net",
    "successfactors.com",
    "dayforcehcm.com",
    "ultipro.com",
    "ukg.net",
    "oraclecloud.com",
    "rippling.com",
    "teamtailor.com",
    "pinpointhq.com",
    "applytojob.com",
    "breezy.hr",
    "jobscore.com",
    "gem.com",
    "dover.io",
    "phenom.com",
    "sprockets.ai",
    "greenhouse.com",
    "jobs.lever.co",
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    # Bullhorn CATS One (common Adzuna → Appcast employer ATS).
    "catsone.com",
)

# Rank: lower = better Application link.
RANK_KNOWN_ATS = 0
RANK_COMPANY = 1
RANK_AGGREGATOR = 2
RANK_OTHER = 3
RANK_EMPTY = 99

_HTTP_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)

# Personio boards have no per-job URL; scrape_ats mints distinct job URLs by
# appending a "#<positionId>" fragment to the shared careers-page URL. The
# fragment is the ONLY thing separating sibling roles, so identity/dedup
# normalization must keep it for these hosts (stripped everywhere else).
PERSONIO_FRAGMENT_HOST_SUFFIXES = (
    ".jobs.personio.de",
    ".jobs.personio.com",
)


def _clean_url(url) -> str:
    if url is None:
        return ""
    s = str(url).strip()
    if not s or s.lower() in ("nan", "none", "null"):
        return ""
    return s


def normalize_url(url) -> str:
    """Light normalize for equality / dedup: scheme+host+path, no fragment, strip trailing slash."""
    s = _clean_url(url)
    if not s:
        return ""
    try:
        p = urlparse(s)
    except ValueError:
        return s.rstrip("/").lower()
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    # Casefold path so Ashby org-slug twins (Jerry.ai vs jerry.ai) and similar
    # ATS path variants collapse for equality / dedup.
    path = (p.path or "").rstrip("/").lower()
    # Drop common tracking query noise for equality, but keep meaningful job ids
    # when path alone is insufficient (e.g. indeed ?jk=). Keep full query for
    # those aggregators; strip utm_* elsewhere.
    query = p.query or ""
    if host.endswith("indeed.com") or "linkedin.com" in host:
        norm_query = query
    else:
        parts = []
        for part in query.split("&"):
            if not part:
                continue
            key = part.split("=", 1)[0].lower()
            if key.startswith("utm_") or key in ("fbclid", "gclid", "ref", "source"):
                continue
            parts.append(part)
        norm_query = "&".join(parts)
    scheme = (p.scheme or "https").lower()
    netloc = host
    # Personio sibling roles differ only by their "#<positionId>" fragment;
    # keep it so dedup treats same-company postings as distinct jobs.
    fragment = p.fragment or "" if host.endswith(PERSONIO_FRAGMENT_HOST_SUFFIXES) else ""
    return urlunparse((scheme, netloc, path, "", norm_query, fragment))


def _host(url: str) -> str:
    s = _clean_url(url)
    if not s:
        return ""
    try:
        host = (urlparse(s).hostname or "").lower()
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def is_intermediate_board_url(url) -> bool:
    """True for job-mirror hosts that must be unwrapped to a real ATS."""
    host = _host(url)
    if not host:
        return False
    return any(h in host for h in INTERMEDIATE_BOARD_HOST_HINTS)


def is_aggregator_url(url) -> bool:
    host = _host(url)
    if not host:
        return False
    if any(h in host for h in AGGREGATOR_HOST_HINTS):
        return True
    # Intermediate mirrors are never final apply_url (unwrap first).
    return is_intermediate_board_url(url)


def is_known_ats_url(url) -> bool:
    host = _host(url)
    if not host:
        return False
    return any(h in host for h in ATS_HOST_HINTS)


def is_ats_or_company_apply(url) -> bool:
    """True for known ATS hosts or non-aggregator https career/apply pages."""
    s = _clean_url(url)
    if not s:
        return False
    try:
        p = urlparse(s)
    except ValueError:
        return False
    if p.scheme not in ("http", "https"):
        return False
    if is_aggregator_url(s):
        return False
    if is_known_ats_url(s):
        return True
    # Non-aggregator https → treat as company career / apply.
    return bool(p.netloc)


def url_preference_rank(url) -> int:
    s = _clean_url(url)
    if not s:
        return RANK_EMPTY
    if is_known_ats_url(s):
        return RANK_KNOWN_ATS
    if is_ats_or_company_apply(s):
        return RANK_COMPANY
    if is_aggregator_url(s):
        return RANK_AGGREGATOR
    return RANK_OTHER


def prefer_apply_url(*urls) -> str | None:
    """Pick best Application URL. Never None if any input had a non-empty URL.

    Never prefers an aggregator over an ATS/company URL already in the list.
    """
    cleaned = [_clean_url(u) for u in urls]
    cleaned = [u for u in cleaned if u]
    if not cleaned:
        return None
    # Stable: among equal rank, keep first occurrence (caller order = priority).
    return min(cleaned, key=lambda u: (url_preference_rank(u), cleaned.index(u)))


def merge_apply_url(existing, new) -> str | None:
    """Upgrade-only merge: never replace ATS/company with aggregator."""
    return prefer_apply_url(existing, new)


_STATIC_ASSET_RE = re.compile(
    r"\.(?:png|jpe?g|gif|webp|svg|css|js|mjs|woff2?|ttf|eot|ico)(?:\?|$)",
    re.IGNORECASE,
)


def _iter_job_listing_urls(job: dict):
    """Apply, listing, source, alternate, and resolved-candidate URLs."""
    if not isinstance(job, dict):
        return
    for key in (
        "apply_url",
        "job_url",
        "job_url_direct",
        "application_url",
        "source_url",
        "url",
    ):
        yield _clean_url(job.get(key))
    alts = job.get("alternate_urls")
    if isinstance(alts, list):
        for item in alts:
            if isinstance(item, str):
                yield _clean_url(item)
            elif isinstance(item, dict):
                yield _clean_url(item.get("url") or item.get("href"))
    resolution = job.get("apply_url_resolution")
    if isinstance(resolution, dict):
        yield _clean_url(resolution.get("url"))


def _is_concrete_listing_url(url: str) -> bool:
    """Non-aggregator http(s) apply/listing URL. Static assets do not count."""
    if not is_ats_or_company_apply(url):
        return False
    try:
        path = urlparse(url).path or ""
    except ValueError:
        return False
    return _STATIC_ASSET_RE.search(path) is None


def job_has_concrete_listing_url(job: dict) -> bool:
    """True when Unresolved URL must stay hidden.

    Show Unresolved URL only when every apply/listing URL is missing or is
    still an aggregator / intermediate board (LinkedIn, Indeed, Dice,
    BuiltIn, Adzuna, Jobright, Appcast, and the other hosts in
    ``AGGREGATOR_HOST_HINTS`` / ``INTERMEDIATE_BOARD_HOST_HINTS``), and the
    row is stamped ``unresolved_apply_url`` or the UI's aggregator rule
    still applies.

    Do not show it when any stored URL is already a direct destination:
    Greenhouse (``greenhouse.io`` and the ``grnh.se`` short link), Lever,
    Ashby, Workday, the other ``ATS_HOST_HINTS`` hosts, or any other
    non-aggregator http(s) company career/apply page. A stale
    ``unresolved_apply_url`` flag does not override that URL. Description
    text counts only for known ATS hosts and ``grnh.se`` links already in
    the text the caller has loaded — this does not fetch a JD.
    """
    if not isinstance(job, dict):
        return False
    for url in _iter_job_listing_urls(job):
        if url and _is_concrete_listing_url(url):
            return True
    text = job.get("job_description") or job.get("description") or ""
    if not text:
        return False
    blob = str(text)
    for url in extract_ats_urls_from_text(blob):
        if _is_concrete_listing_url(url):
            return True
    if "grnh.se" not in blob.lower():
        return False
    for match in _HTTP_URL_RE.finditer(blob):
        raw = match.group(0).rstrip(".,;:!?)")
        if "grnh.se" in raw.lower() and _is_concrete_listing_url(raw):
            return True
    return False


def display_unresolved_apply_url(job: dict) -> bool:
    """API/UI value for the Unresolved URL chip.

    False when ``job_has_concrete_listing_url`` is true. Otherwise the
    stored stamp. Does not invent a chip for an unstamped aggregator.
    """
    if not isinstance(job, dict):
        return False
    if job_has_concrete_listing_url(job):
        return False
    return bool(job.get("unresolved_apply_url"))


def extract_ats_urls_from_text(text: str) -> list[str]:
    """Pull https URLs from free text that look like known ATS apply links."""
    if not text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for m in _HTTP_URL_RE.finditer(str(text)):
        raw = m.group(0).rstrip(".,;:!?)")
        if not is_known_ats_url(raw):
            continue
        key = normalize_url(raw)
        if key in seen:
            continue
        seen.add(key)
        found.append(raw)
    return found


def listing_url_candidates(item: dict) -> list[str]:
    """Ordered candidate Application URLs from a scraped listing dict."""
    if not isinstance(item, dict):
        return []
    out: list[str] = []
    for key in ("apply_url", "job_url_direct", "application_url"):
        u = _clean_url(item.get(key))
        if u:
            out.append(u)
    for u in extract_ats_urls_from_text(item.get("description") or ""):
        out.append(u)
    for key in ("job_url", "url", "source_url", "discovery_url"):
        u = _clean_url(item.get(key))
        if u:
            out.append(u)
    for u in item.get("alternate_urls") or []:
        cu = _clean_url(u)
        if cu:
            out.append(cu)
    return out


def enrich_listing_urls(item: dict) -> dict:
    """Return apply_url / job_url / source_url / alternate_urls without dropping links.

    On success (found company/ATS): apply_url upgraded; original aggregator kept
    as job_url and/or source_url.
    On failure: apply_url stays aggregator (or whatever we had) — job still has a link.
    """
    item = dict(item or {})
    discovery = (
        _clean_url(item.get("job_url"))
        or _clean_url(item.get("source_url"))
        or _clean_url(item.get("discovery_url"))
        or ""
    )
    candidates = listing_url_candidates(item)
    apply = prefer_apply_url(*candidates)
    if not apply and discovery:
        apply = discovery
    if not apply:
        return {
            "apply_url": "",
            "job_url": discovery,
            "source_url": _clean_url(item.get("source_url")) or "",
            "alternate_urls": list(item.get("alternate_urls") or []),
        }

    alts: list[str] = []
    seen = {normalize_url(apply)}
    for u in candidates:
        key = normalize_url(u)
        if not key or key in seen:
            continue
        seen.add(key)
        alts.append(u)

    source_url = _clean_url(item.get("source_url")) or ""
    job_url = discovery or apply
    # If we upgraded apply away from an aggregator discovery URL, remember it.
    if discovery and normalize_url(discovery) != normalize_url(apply):
        if is_aggregator_url(discovery):
            source_url = source_url or discovery
        if discovery not in alts and normalize_url(discovery) not in seen:
            alts.append(discovery)

    # Never leave apply empty when we had any URL.
    if not apply:
        apply = discovery or (candidates[0] if candidates else "")
    return {
        "apply_url": apply,
        "job_url": job_url,
        "source_url": source_url,
        "alternate_urls": alts,
    }


def site_source_rank(site) -> int:
    """Rank discovery site labels; unknown → aggregator-ish."""
    s = str(site or "").lower().strip()
    if s in (
        "greenhouse", "lever", "ashby", "recruitee", "personio",
        "smartrecruiters", "workable", "rippling", "breezy", "bamboohr",
        "teamtailor", "jazzhr", "pinpoint",
    ):
        return RANK_KNOWN_ATS
    if s in (
        "indeed", "linkedin", "builtin", "glassdoor", "ziprecruiter",
        "remoteok", "remotive", "jobicy", "rss_feeds", "adzuna", "adzuna_us",
    ):
        return RANK_AGGREGATOR
    return RANK_OTHER


def listing_preference_rank(item: dict) -> tuple:
    """Lower tuple wins when fuzzy-merging listings."""
    enriched = enrich_listing_urls(item)
    apply = enriched["apply_url"]
    url_rank = url_preference_rank(apply)
    site_rank = site_source_rank(item.get("site"))
    # Prefer better of site label vs actual URL quality.
    best = min(url_rank, site_rank)
    desc_len = -len(item.get("description") or "")
    return (best, url_rank, desc_len)


def collect_all_urls(item: dict) -> list[str]:
    """Every URL worth preserving from a listing or job record."""
    urls: list[str] = []
    seen: set[str] = set()
    for u in listing_url_candidates(item):
        key = normalize_url(u)
        if key and key not in seen:
            seen.add(key)
            urls.append(u)
    return urls


def _source_label(item: dict) -> str:
    for key in ("site", "source"):
        s = str(item.get(key) or "").strip()
        if s and s.lower() not in ("nan", "none", "null"):
            return s
    return ""


def merge_source_names(*items: dict) -> list[str]:
    """Ordered unique discovery source labels across merged listings/jobs."""
    names: list[str] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        for n in item.get("source_names") or []:
            label = str(n or "").strip()
            if not label:
                continue
            key = label.lower()
            if key in seen:
                continue
            seen.add(key)
            names.append(label)
        label = _source_label(item)
        if label:
            key = label.lower()
            if key not in seen:
                seen.add(key)
                names.append(label)
    return names


def merge_sources_entries(*items: dict) -> list[dict]:
    """Structured per-source apply/job URLs for UI secondary links."""
    entries: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        for src in item.get("sources") or []:
            if not isinstance(src, dict):
                continue
            name = str(src.get("name") or src.get("id") or "").strip()
            apply_u = _clean_url(src.get("apply_url"))
            job_u = _clean_url(src.get("job_url"))
            key = (name.lower(), normalize_url(apply_u or job_u))
            if not name and not apply_u and not job_u:
                continue
            if key in seen:
                continue
            seen.add(key)
            entry = {"name": name or "source"}
            if apply_u:
                entry["apply_url"] = apply_u
            if job_u:
                entry["job_url"] = job_u
            entries.append(entry)
        name = _source_label(item)
        enriched = enrich_listing_urls(item) if (item.get("job_url") or item.get("apply_url") or item.get("site")) else {}
        apply_u = enriched.get("apply_url") or _clean_url(item.get("apply_url"))
        job_u = enriched.get("job_url") or _clean_url(item.get("job_url"))
        if not name and not apply_u and not job_u:
            continue
        key = ((name or "source").lower(), normalize_url(apply_u or job_u))
        if key in seen:
            continue
        seen.add(key)
        entry = {"name": name or "source"}
        if apply_u:
            entry["apply_url"] = apply_u
        if job_u:
            entry["job_url"] = job_u
        entries.append(entry)
    return entries


def merge_listing_pair(a: dict, b: dict) -> dict:
    """Keep the better listing; preserve loser's URLs in alternate_urls / source_url."""
    winner, loser = (a, b) if listing_preference_rank(a) <= listing_preference_rank(b) else (b, a)
    out = dict(winner)
    enriched_w = enrich_listing_urls(winner)
    enriched_l = enrich_listing_urls(loser)
    apply = prefer_apply_url(enriched_w["apply_url"], enriched_l["apply_url"])
    alts: list[str] = []
    seen = {normalize_url(apply)} if apply else set()
    for u in (
        collect_all_urls(winner)
        + collect_all_urls(loser)
        + (enriched_w.get("alternate_urls") or [])
        + (enriched_l.get("alternate_urls") or [])
    ):
        key = normalize_url(u)
        if not key or key in seen:
            continue
        seen.add(key)
        alts.append(u)
    out["apply_url"] = apply or enriched_w["apply_url"] or enriched_l["apply_url"]
    # job_url: keep aggregator discovery when either side had one, else winner's.
    if is_aggregator_url(enriched_w["job_url"]):
        job_url = enriched_w["job_url"]
    elif is_aggregator_url(enriched_l["job_url"]):
        job_url = enriched_l["job_url"]
    else:
        job_url = enriched_w["job_url"] or enriched_l["job_url"]
    if not job_url:
        job_url = out["apply_url"]
    out["job_url"] = job_url
    direct = prefer_apply_url(
        winner.get("job_url_direct"),
        loser.get("job_url_direct"),
        apply,
    )
    if direct and not is_aggregator_url(direct):
        out["job_url_direct"] = direct
    source = (
        enriched_w.get("source_url")
        or enriched_l.get("source_url")
        or (
            job_url
            if is_aggregator_url(job_url)
            and normalize_url(job_url) != normalize_url(apply or "")
            else ""
        )
    )
    if source:
        out["source_url"] = source
    out["alternate_urls"] = alts
    if not out.get("apply_url"):
        out["apply_url"] = prefer_apply_url(*collect_all_urls(out)) or job_url
    names = merge_source_names(winner, loser)
    if names:
        out["source_names"] = names
        # Primary site label stays the winner's; chips use source_names.
        if not out.get("site") and names:
            out["site"] = names[0]
    sources = merge_sources_entries(winner, loser)
    if sources:
        out["sources"] = sources
    return out


def stamp_apply_type(record: dict, kind: str | None) -> dict:
    """Set the apply-type tag. ``easy_apply``, ``direct``, or blank.

    Blank does not invent a tag. Direct is only for a known external apply.
    """
    if not isinstance(record, dict):
        return record
    k = str(kind or "").strip().lower().replace("-", "_").replace(" ", "_")
    if k in ("easy", "easyapply"):
        k = "easy_apply"
    if k in ("direct_apply", "directapply"):
        k = "direct"
    if k == "easy_apply":
        record["easy_apply"] = True
        record["apply_kind"] = "easy_apply"
    elif k == "direct":
        record["easy_apply"] = False
        record["apply_kind"] = "direct"
    return record


def apply_type_for_listing(item: dict | None) -> str | None:
    """``easy_apply``, ``direct``, or None when the listing does not say.

    A board URL (LinkedIn, Built In, Adzuna, …) is not Direct Apply.
    """
    if not isinstance(item, dict):
        return None
    if item.get("easy_apply") is True or item.get("isEasyApply") is True:
        return "easy_apply"
    kind = str(item.get("apply_kind") or item.get("apply_type") or "")
    kind = kind.strip().lower().replace("-", "_").replace(" ", "_")
    if kind in ("easy", "easyapply", "easy_apply"):
        return "easy_apply"
    if str(item.get("apply_resolve_status") or "").strip().lower() == "easy_apply":
        return "easy_apply"
    if item.get("unresolved_apply_url"):
        return None
    if kind in ("direct", "direct_apply"):
        return "direct"
    if job_has_concrete_listing_url(item):
        return "direct"
    return None


def is_easy_apply_job(job: dict) -> bool:
    """True when the row is Easy Apply (tag, not a delete)."""
    if not isinstance(job, dict):
        return False
    if job.get("easy_apply") is True:
        return True
    if str(job.get("apply_resolve_status") or "").strip().lower() == "easy_apply":
        return True
    if str(job.get("apply_resolve_reason") or "").strip().lower() == "easy_apply":
        return True
    if str(job.get("deleted_reason") or "").strip().lower() == "easy_apply":
        return True
    status = str(job.get("status") or "").strip().lower()
    if status in ("skipped_easy_apply",):
        return True
    kind = str(job.get("apply_kind") or "").strip().lower().replace("-", "_")
    if kind == "easy_apply":
        return True
    detail = str(job.get("status_detail") or "").lower()
    if "easy apply" in detail and status in ("deleted", "skipped_easy_apply"):
        return True
    return False


def apply_url_is_accepted_hop_destination(url) -> bool:
    """True when apply_url is a real offsite Apply hop (not LinkedIn / unwrap landing).

    Company careers, known ATS, and aggregators LinkedIn Apply may land on
    (Dice, Jobright, Indeed, Jooble, …) all count. Still-on-LinkedIn (Easy
    Apply stays prune), Adzuna landings, and intermediate board mirrors are
    not accepted destinations — those still need unwrap.

    Helpers that know landing/unwrap hosts live in resolve_apply_urls; imported
    lazily to avoid the apply_urls ↔ resolve cycle.
    """
    s = str(url or "").strip()
    if not s:
        return False
    from resolve_apply_urls import (
        is_landing_unwrap_url,
        is_linkedin_apply_hop_destination_url,
        is_resolved_apply_url,
    )

    if is_landing_unwrap_url(s):
        return False
    if is_resolved_apply_url(s):
        return True
    return is_linkedin_apply_hop_destination_url(s)
