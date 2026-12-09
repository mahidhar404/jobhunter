"""BambooHR apply-URL routing (pure helpers, no browser, no PII).

BambooHR tenants serve a listing at ``/{slug}/careers`` (0 form inputs) and
job pages at ``/careers/{id}``. Filling the listing directly is a guaranteed
zero-fill: ``entry_prepass`` clicks buttons, and job rows are plain anchors.

``pick_bamboohr_apply_href`` ranks candidate hrefs found on the page:

1. an explicit apply/application href for a job (never the current URL)
2. a ``/careers/{id}`` job href different from the current URL

The current URL is always excluded. The previous inline scorer ranked any
``/careers/{id}`` href (weight 2) above an apply href (weight 1), so on a job
detail page it picked the page's own self-link and then bailed on the
``dest == url`` guard — never reaching the apply form.
"""
from __future__ import annotations

import re

_JOB_HREF = re.compile(r"/careers/\d+", re.I)
_APPLY_HREF = re.compile(r"(?:apply|application)", re.I)


def _norm(url: str) -> str:
    return (url or "").split("#")[0].split("?")[0].rstrip("/").lower()


def pick_bamboohr_apply_href(hrefs, current_url: str) -> str:
    """Return the best BambooHR navigation target, or '' if none is safe."""
    current = _norm(current_url)
    best: tuple[int, str] | None = None
    for raw in hrefs or []:
        href = str(raw or "").strip()
        if not href or "bamboohr.com" not in href.lower():
            continue
        if _norm(href) == current:
            continue  # self-link: navigating here is a no-op zero-fill
        if _APPLY_HREF.search(href) and "careers" in href.lower():
            score = 3
        elif _JOB_HREF.search(href):
            score = 2
        else:
            continue
        if best is None or score > best[0]:
            best = (score, href.split("#")[0])
    return best[1] if best else ""


def is_bamboohr_listing_url(url: str) -> bool:
    """True for the ``/careers`` (or ``/careers/``) listing with no job id."""
    low = _norm(url)
    return bool(re.search(r"bamboohr\.com/careers$", low))


def is_bamboohr_job_url(url: str) -> bool:
    return bool(_JOB_HREF.search(url or ""))
