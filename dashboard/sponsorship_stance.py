"""Posting sponsorship stance from title + description text. LLM-free.

Classifies words the *posting* uses. It does not read ``profile.json``,
``credentials.json``, resumes, or the job store, and it does not answer work
authorization, EEO, or citizenship for the applicant.

Title-only visa counts live in ``market_stats.build_visa_title_keywords``.
This module is the description-aware companion: explicit sponsor offers,
explicit refusals, citizenship / clearance / green-card lines, and boilerplate
("authorized to work") kept out of the stance.

Stances: ``unspecified`` | ``sponsors`` | ``no_sponsorship`` | ``restriction`` | ``mixed``.
``mixed`` means the posting both offers sponsorship and states a restriction.
Boilerplate alone stays ``unspecified``.
"""

from __future__ import annotations

import re
from typing import Any

MAX_SCAN_CHARS = 20_000

# (rule id, category, pattern). First match wins only after containment dedupe.
_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "will_not_sponsor",
        "no_sponsorship",
        re.compile(r"\b(?:will|can)(?:\s+not|'t)\s+sponsor\b", re.I),
    ),
    (
        "unable_to_sponsor",
        "no_sponsorship",
        re.compile(r"\b(?:unable|not\s+able)\s+to\s+sponsor\b", re.I),
    ),
    (
        "does_not_sponsor",
        "no_sponsorship",
        re.compile(r"\b(?:does|do)\s+not\s+sponsor\b", re.I),
    ),
    (
        "no_visa_sponsorship",
        "no_sponsorship",
        re.compile(r"\bno\s+(?:visa\s+)?sponsorship\b", re.I),
    ),
    (
        "sponsorship_not_available",
        "no_sponsorship",
        re.compile(
            r"\bsponsorship\s+(?:is\s+)?not\s+(?:available|offered|provided)\b",
            re.I,
        ),
    ),
    (
        "not_sponsoring",
        "no_sponsorship",
        re.compile(r"\bnot\s+sponsoring\b", re.I),
    ),
    (
        "without_sponsorship",
        "no_sponsorship",
        re.compile(r"\bwithout\s+(?:visa\s+)?sponsorship\b", re.I),
    ),
    (
        "must_not_require_sponsorship",
        "no_sponsorship",
        re.compile(
            r"\b(?:must|should)\s+not\s+require\s+(?:visa\s+)?sponsorship\b",
            re.I,
        ),
    ),
    (
        "no_need_for_sponsorship",
        "no_sponsorship",
        re.compile(
            r"\b(?:no|without)\s+(?:the\s+)?need\s+for\s+(?:visa\s+)?sponsorship\b",
            re.I,
        ),
    ),
    (
        "us_citizens_only",
        "citizenship",
        re.compile(
            r"\b(?:u\.?\s*s\.?|united\s+states)\s+citizens?\s+only\b",
            re.I,
        ),
    ),
    (
        "must_be_us_citizen",
        "citizenship",
        re.compile(
            r"\bmust\s+be\s+(?:a\s+)?(?:u\.?\s*s\.?|united\s+states)\s+citizen\b",
            re.I,
        ),
    ),
    (
        "citizenship_required",
        "citizenship",
        re.compile(r"\b(?:u\.?\s*s\.?\s+)?citizenship\s+(?:is\s+)?required\b", re.I),
    ),
    (
        "us_citizenship",
        "citizenship",
        re.compile(r"\bu\.?\s*s\.?\s+citizenship\b", re.I),
    ),
    (
        "ts_sci",
        "clearance",
        re.compile(r"\bts\s*/\s*sci\b", re.I),
    ),
    (
        "top_secret",
        "clearance",
        re.compile(r"\btop\s+secret\b", re.I),
    ),
    (
        "secret_clearance",
        "clearance",
        re.compile(r"\bsecret\s+clearance\b", re.I),
    ),
    (
        "security_clearance_required",
        "clearance",
        re.compile(r"\bsecurity\s+clearance\s+required\b", re.I),
    ),
    (
        "public_trust",
        "clearance",
        re.compile(r"\bpublic\s+trust\b", re.I),
    ),
    (
        "green_card",
        "permanent_residence",
        re.compile(r"\bgreen\s+card\b", re.I),
    ),
    (
        "permanent_resident",
        "permanent_residence",
        re.compile(r"\bpermanent\s+residents?\b", re.I),
    ),
    (
        "visa_sponsorship_available",
        "sponsors",
        re.compile(r"\bvisa\s+sponsorship\s+(?:is\s+)?available\b", re.I),
    ),
    (
        "sponsorship_available",
        "sponsors",
        re.compile(r"\bsponsorship\s+(?:is\s+)?available\b", re.I),
    ),
    (
        "sponsorship_offered",
        "sponsors",
        re.compile(r"\bsponsorship\s+(?:is\s+)?(?:offered|provided)\b", re.I),
    ),
    (
        "will_sponsor",
        "sponsors",
        re.compile(r"\bwill\s+sponsor\b", re.I),
    ),
    (
        "h1b_sponsorship",
        "sponsors",
        re.compile(r"\bh-?1b\s+sponsorship\b", re.I),
    ),
    (
        "we_sponsor",
        "sponsors",
        re.compile(r"\bwe\s+sponsor\b", re.I),
    ),
    (
        "open_to_sponsoring",
        "sponsors",
        re.compile(r"\bopen\s+to\s+sponsor(?:ing|ship)\b", re.I),
    ),
    (
        "legally_authorized",
        "boilerplate",
        re.compile(r"\blegally\s+authorized\s+to\s+work\b", re.I),
    ),
    (
        "authorized_to_work_us",
        "boilerplate",
        re.compile(
            r"\bauthorized\s+to\s+work\s+in\s+the\s+(?:u\.?\s*s\.?|united\s+states)\b",
            re.I,
        ),
    ),
    (
        "eligible_to_work_us",
        "boilerplate",
        re.compile(
            r"\beligible\s+to\s+work\s+in\s+the\s+(?:u\.?\s*s\.?|united\s+states)\b",
            re.I,
        ),
    ),
)

_NEGATIVE = frozenset(
    {"no_sponsorship", "citizenship", "clearance", "permanent_residence"}
)
_STANCES = ("unspecified", "sponsors", "no_sponsorship", "restriction", "mixed")


def _scan(text: str, where: str) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for rule, category, rx in _RULES:
        for match in rx.finditer(text):
            hits.append(
                {
                    "rule": rule,
                    "category": category,
                    "phrase": match.group(0),
                    "where": where,
                    "start": match.start(),
                    "end": match.end(),
                }
            )
    hits.sort(key=lambda h: (h["start"], -(h["end"] - h["start"]), h["rule"]))
    kept: list[dict[str, Any]] = []
    for hit in hits:
        if any(hit["start"] >= k["start"] and hit["end"] <= k["end"] for k in kept):
            continue
        kept.append(hit)
    # "no visa sponsorship available" overlaps a positive "sponsorship available".
    negative = [h for h in kept if h["category"] in _NEGATIVE]
    return [
        h
        for h in kept
        if h["category"] != "sponsors"
        or not any(h["start"] < n["end"] and n["start"] < h["end"] for n in negative)
    ]


def _excerpt(text: str, start: int, end: int, radius: int = 42) -> str:
    a = max(0, start - radius)
    b = min(len(text), end + radius)
    snippet = re.sub(r"\s+", " ", text[a:b]).strip()
    if a > 0:
        snippet = "…" + snippet
    if b < len(text):
        snippet = snippet + "…"
    return snippet


def _stance(categories: set[str]) -> str:
    positive = "sponsors" in categories
    negative = categories & _NEGATIVE
    if positive and negative:
        return "mixed"
    if "no_sponsorship" in categories:
        return "no_sponsorship"
    if negative:
        return "restriction"
    if positive:
        return "sponsors"
    return "unspecified"


def classify_posting(
    *,
    title: str | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    """Return stance, evidence hits, and whether the body was truncated.

    ``title`` and ``description`` must be strings or ``None``. Callers pass
    text they already have; this function does not open files.
    """
    if title is not None and not isinstance(title, str):
        raise TypeError("title must be a string or None")
    if description is not None and not isinstance(description, str):
        raise TypeError("description must be a string or None")

    title_text = title or ""
    body = description or ""
    truncated = len(body) > MAX_SCAN_CHARS
    if truncated:
        body = body[:MAX_SCAN_CHARS]

    raw: list[tuple[str, dict[str, Any]]] = []
    for hit in _scan(title_text, "title"):
        raw.append((title_text, hit))
    for hit in _scan(body, "description"):
        raw.append((body, hit))

    hits: list[dict[str, Any]] = []
    for text, hit in raw:
        hits.append(
            {
                "rule": hit["rule"],
                "category": hit["category"],
                "phrase": hit["phrase"],
                "where": hit["where"],
                "excerpt": _excerpt(text, hit["start"], hit["end"]),
            }
        )

    categories = {h["category"] for h in hits}
    evidence = [h for h in hits if h["category"] != "boilerplate"]
    boilerplate = [h for h in hits if h["category"] == "boilerplate"]
    stance = _stance({h["category"] for h in evidence})
    kinds = sorted({h["category"] for h in evidence if h["category"] in _NEGATIVE})

    return {
        "ok": True,
        "llm_free": True,
        "stance": stance,
        "stances": list(_STANCES),
        "restriction_kinds": kinds,
        "boilerplate_only": bool(boilerplate) and not evidence,
        "truncated": truncated,
        "hit_count": len(evidence),
        "hits": evidence,
        "boilerplate": boilerplate,
        "note": (
            "Posting text only. Boilerplate such as 'authorized to work' is not a "
            "sponsorship decision. Does not answer work authorization or EEO."
        ),
    }


def _pct(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(1000 * num / den) / 10


def build_sponsorship_stance_rollups(
    jobs: list[dict[str, Any]],
    *,
    open_queue_only: bool = False,
) -> dict[str, Any]:
    """Stance counts over jobs with a stored JD preview (title + description)."""
    from stats_aggregate import queue_bucket

    evaluated = 0
    with_preview = 0
    stance_counts: dict[str, int] = {s: 0 for s in _STANCES}
    samples: dict[str, list[dict[str, str]]] = {s: [] for s in _STANCES}

    for job in jobs:
        if not isinstance(job, dict):
            continue
        if open_queue_only and queue_bucket(job.get("status")) != "open":
            continue
        evaluated += 1
        desc = str(job.get("job_description") or "").strip()
        if not desc:
            continue
        with_preview += 1
        out = classify_posting(title=str(job.get("title") or ""), description=desc)
        stance = out["stance"]
        stance_counts[stance] = stance_counts.get(stance, 0) + 1
        bucket = samples.get(stance)
        if bucket is not None and len(bucket) < 5:
            bucket.append(
                {
                    "company": str(job.get("company") or "")[:80],
                    "title": str(job.get("title") or "")[:120],
                    "stance": stance,
                }
            )

    rows = [
        {
            "stance": st,
            "count": stance_counts.get(st, 0),
            "pct": _pct(stance_counts.get(st, 0), with_preview),
        }
        for st in _STANCES
        if stance_counts.get(st, 0) > 0
    ]
    rows.sort(key=lambda r: (-int(r["count"]), r["stance"]))

    pop = "open queue" if open_queue_only else "in-scope jobs"
    return {
        "ok": True,
        "llm_free": True,
        "open_queue_only": open_queue_only,
        "evaluated": evaluated,
        "with_jd_preview": with_preview,
        "preview_coverage_pct": _pct(with_preview, evaluated),
        "stances": rows,
        "samples": {k: v for k, v in samples.items() if v},
        "basis": "title + stored JD preview (payload.job_description); not full jd_full.txt",
        "note": (
            f"Description-aware stance over {pop} with a JD preview. "
            "Title-only visa keyword counts are a separate panel. "
            "Does not answer work authorization or EEO for the applicant."
        ),
    }


def sponsorship_stance_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for sponsorship stance rollups."""
    import io

    import market_stats as ms_mod

    buf = io.StringIO()
    w = ms_mod._csv_writer(buf)
    w.writerow(["# job-hunter market sponsorship stance", f"scope={scope}"])
    w.writerow(["stance", "count", "pct", "detail"])
    w.writerow(
        [
            "kpi",
            data.get("with_jd_preview"),
            data.get("preview_coverage_pct"),
            data.get("basis", ""),
        ]
    )
    for row in data.get("stances") or []:
        w.writerow([row.get("stance"), row.get("count"), row.get("pct"), ""])
    return buf.getvalue()
