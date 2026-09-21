#!/usr/bin/env python3
"""Deterministic ATS posting and organization identity extraction."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

from apply_urls import collect_all_urls
from text_normalize import normalize_company

# Aggregator boards are not one employer. URL-level identity still returns
# these board-wide tokens; item-level ats_org_key remaps them to company:* .
_AGGREGATOR_BOARD_ORGS = frozenset({
    "linkedin:jobs",
    "indeed:jobs",
    "builtin:jobs",
    "remoteok:jobs",
    "remotive:jobs",
    "jobicy:jobs",
})

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_GREENHOUSE_HOSTS = ("greenhouse.io", "greenhouse.com")


def _parts(url: str) -> tuple[str, list[str], dict[str, list[str]]]:
    try:
        parsed = urlparse(str(url or "").strip())
    except ValueError:
        return "", [], {}
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = [p for p in parsed.path.split("/") if p]
    return host, path, parse_qs(parsed.query)


def posting_identity_for_url(url: str) -> tuple[str | None, str | None]:
    """Return (posting_key, ATS org key) for supported platform URLs."""
    host, path, query = _parts(url)
    lower = [p.lower() for p in path]
    if not host:
        return None, None

    if host.endswith("ashbyhq.com") and len(path) >= 2:
        org, posting_id = lower[0], lower[1]
        if _UUID_RE.fullmatch(posting_id):
            return f"{host}:{posting_id}", f"ashby:{org}"

    if any(host.endswith(suffix) for suffix in _GREENHOUSE_HOSTS):
        org = lower[0] if lower and lower[0] not in ("jobs", "embed") else ""
        if not org:
            org = (query.get("for") or [""])[0].strip().lower()
        posting_id = ""
        if "jobs" in lower:
            idx = lower.index("jobs")
            if idx + 1 < len(lower) and lower[idx + 1].isdigit():
                posting_id = lower[idx + 1]
        if not posting_id:
            token = (query.get("token") or query.get("gh_jid") or [""])[0].lower()
            if token.isdigit():
                posting_id = token
        if posting_id:
            return f"greenhouse.io:{posting_id}", f"greenhouse:{org}" if org else None

    if host.endswith("lever.co") and len(path) >= 2:
        org, posting_id = lower[0], lower[1]
        # Lever posting ids are UUIDs; bare "apply" / city slugs must not become keys.
        if posting_id and _UUID_RE.fullmatch(posting_id):
            return f"{host}:{posting_id}", f"lever:{org}"

    if "myworkdayjobs.com" in host or "myworkdaysite.com" in host:
        org = host.split(".", 1)[0]
        posting_id = ""
        for segment in reversed(lower):
            match = re.search(r"(?:^|_)(r-\d+)$", segment)
            if match:
                posting_id = match.group(1)
                break
        if posting_id:
            return f"{host}:{posting_id}", f"workday:{org}"

    # jobs.smartrecruiters.com/{org}/{id} or {id}-{slug-title}
    if host.endswith("smartrecruiters.com") and len(path) >= 2:
        org = lower[0]
        raw_id = lower[1]
        posting_id = ""
        if raw_id.isdigit():
            posting_id = raw_id
        else:
            # API postingUrl often appends a title slug: 3743990014651061-ml-engineer
            m = re.match(r"^(\d{6,})(?:-|$)", raw_id)
            if m:
                posting_id = m.group(1)
        if posting_id:
            return f"jobs.smartrecruiters.com:{posting_id}", f"smartrecruiters:{org}"

    # apply.workable.com/j/{SHORTCODE}[/apply] or /{slug}/j/{SHORTCODE}/
    if host.endswith("workable.com"):
        posting_id = ""
        org = ""
        if "j" in lower:
            idx = lower.index("j")
            if idx + 1 < len(lower):
                cand = path[idx + 1]  # preserve case from original path
                if re.fullmatch(r"[A-Za-z0-9]{6,20}", cand or ""):
                    posting_id = cand.lower()
            if idx >= 1:
                org = lower[idx - 1]
        if posting_id:
            return f"apply.workable.com:{posting_id}", (
                f"workable:{org}" if org and org != "j" else None
            )

    # ats.rippling.com/{org}/jobs/{uuid}
    if host.endswith("rippling.com") and len(path) >= 3:
        org = lower[0]
        if lower[1] == "jobs" and _UUID_RE.fullmatch(lower[2]):
            return f"ats.rippling.com:{lower[2]}", f"rippling:{org}"

    # Adzuna land/ad/{id} (tracker) and details/{id} share one posting id.
    if host in ("adzuna.com", "adzuna.in") and len(path) >= 2:
        posting_id = ""
        if lower[0] == "land" and len(path) >= 3 and lower[1] == "ad" and path[2].isdigit():
            posting_id = path[2]
        elif lower[0] == "details" and path[1].isdigit():
            posting_id = path[1]
        if posting_id:
            return f"{host}:{posting_id}", f"adzuna:{host}"

    # LinkedIn /jobs/view/{id} or /jobs/view/{slug}-{id} (trailing digits).
    if "linkedin.com" in host and len(path) >= 2 and lower[0] == "jobs" and lower[1] == "view":
        posting_id = ""
        if len(path) >= 3:
            seg = path[2]
            if seg.isdigit() and len(seg) >= 5:
                posting_id = seg
            else:
                m = re.search(r"-(\d{5,})$", seg)
                if m:
                    posting_id = m.group(1)
        if posting_id:
            return f"linkedin.com:{posting_id}", "linkedin:jobs"

    # Indeed viewjob / rc/clk share jk= job key.
    if "indeed." in host:
        jk = (query.get("jk") or [""])[0].strip()
        if jk and re.fullmatch(r"[A-Za-z0-9]{10,32}", jk):
            return f"indeed:{jk.lower()}", "indeed:jobs"

    # Built In /job/{slug}/{numeric_id}
    if "builtin" in host and host.endswith(".com"):
        if len(path) >= 3 and lower[0] == "job" and path[2].isdigit():
            return f"builtin.com:{path[2]}", "builtin:jobs"

    # RemoteOK /remote-jobs/{id} (numeric id is stable).
    if host.endswith("remoteok.com") and len(path) >= 2:
        if lower[0] == "remote-jobs" and path[1].isdigit():
            return f"remoteok.com:{path[1]}", "remoteok:jobs"
        if lower[0] == "l" and path[1].isdigit():
            return f"remoteok.com:{path[1]}", "remoteok:jobs"

    # Jobicy /jobs/{id}-{slug}. The numeric id is the posting; a prior
    # company+title base-id block must not swallow a different id.
    if host.endswith("jobicy.com") and len(path) >= 2 and lower[0] == "jobs":
        m = re.match(r"(\d{4,})", path[1])
        if m:
            return f"jobicy.com:{m.group(1)}", "jobicy:jobs"

    # Remotive /remote-jobs/view/{id}/...
    if host.endswith("remotive.com") and len(path) >= 3:
        if lower[0] == "remote-jobs" and lower[1] == "view" and path[2].isdigit():
            return f"remotive.com:{path[2]}", "remotive:jobs"

    return None, None


def posting_key(item: dict) -> str | None:
    explicit = str((item or {}).get("posting_key") or "").strip().lower()
    if explicit:
        return explicit
    for url in collect_all_urls(item or {}):
        key, _org = posting_identity_for_url(url)
        if key:
            return key
    return None


def is_aggregator_board_org(org: str | None) -> bool:
    """True for board-wide org tokens (LinkedIn/Indeed/…), not ATS slugs."""
    if not org:
        return False
    if org in _AGGREGATOR_BOARD_ORGS:
        return True
    return org.startswith("adzuna:")


def company_org_key(item: dict) -> str | None:
    """Normalized company identity: company:<company_key or normalize_company>."""
    key = str((item or {}).get("company_key") or "").strip().lower()
    if not key:
        key = normalize_company((item or {}).get("company"))
    return f"company:{key}" if key else None


def ats_org_key(item: dict) -> str | None:
    """Employer identity for repost / JD-fingerprint gates.

    ATS boards stay per-org (``ashby:acme``). Aggregator boards are company-
    scoped so two LinkedIn ``Data Scientist`` roles at different companies
    are not the same org. Jobs with no supported URL keep ``None`` (no new
    merge behavior for URL-less rows).
    """
    saw_aggregator = False
    for url in collect_all_urls(item or {}):
        _key, org = posting_identity_for_url(url)
        if not org:
            continue
        if is_aggregator_board_org(org):
            saw_aggregator = True
            continue
        return org
    if saw_aggregator:
        return company_org_key(item)
    return None


def same_ats_org(a: dict, b: dict) -> bool:
    a_org = ats_org_key(a)
    return bool(a_org and a_org == ats_org_key(b))


def is_foreign_ats_sibling_url(
    url: str,
    primary_posting: str | None,
    primary_org: str | None = None,
) -> bool:
    """True when ``url`` is another posting on the same ATS org as the job.

    Used to ignore polluted ``alternate_urls`` that accidentally collected
    sibling Ashby/Greenhouse/Lever UUIDs from JD-fingerprint merges. Aggregator
    alts (LinkedIn/Indeed) stay owned so rediscovery still collapses.
    """
    if not primary_posting or not url:
        return False
    url_posting, url_org = posting_identity_for_url(url)
    if not url_posting or url_posting == primary_posting:
        return False
    if not url_org or is_aggregator_board_org(url_org):
        return False
    if primary_org and url_org == primary_org:
        return True
    # Derive org family from posting token host when primary_org missing.
    # e.g. jobs.ashbyhq.com:uuid ↔ ashby:slug sibling via matching host prefix.
    if ":" not in primary_posting or ":" not in url_posting:
        return False
    return primary_posting.rsplit(":", 1)[0] == url_posting.rsplit(":", 1)[0]


def owned_job_urls(job: dict | None) -> list[str]:
    """URLs that identify this job — exclude foreign same-org ATS siblings."""
    if not isinstance(job, dict):
        return []
    primary = posting_key(job)
    org = ats_org_key(job)
    out: list[str] = []
    seen: set[str] = set()
    for u in collect_all_urls(job):
        if is_foreign_ats_sibling_url(u, primary, org):
            continue
        key = str(u or "").strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(u)
    return out
