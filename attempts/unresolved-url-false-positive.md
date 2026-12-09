# Unresolved URL false positive

- **question** — Why does the portal show Unresolved URL when a Greenhouse or other direct apply/listing URL is already on the job?
- **success** — false-unresolved jobs (Unresolved URL badge while a non-aggregator http(s) apply/listing URL exists) from the Pi baseline count to 0 in the portal catalog projection and the list/detail badge, while jobs with no usable apply/ATS URL stay unresolved
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No jobs.json hand-edit. No jobs.db write unless a dry-run shows the UI cannot see a URL that is already stored. Do not change LinkedIn-resolve poller selection. Stay out of `skills_extract.js` and `index.html`.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins.

- `2026-12-03T04:47-05:00` **open** `cursor:grok47` node `measure-false-unresolved-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T04:52-05:00` **closed** `cursor:grok47` node `measure-false-unresolved-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T04:52-05:00` **open** `cursor:grok47` node `clear-badge-when-ats-2026-12-03-cursor-grok47` parent `measure-false-unresolved-2026-12-03-cursor-grok47` files: `scripts/apply_urls.py`, `scripts/test_apply_urls.py`, `dashboard/portal_catalog.py`, `dashboard/jobs_list.py`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/app.js`, `dashboard/test_unresolved_url_badge.py`, `dashboard/test_unresolved_url_badge.js`
- `2026-12-03T05:05-05:00` **closed** `cursor:grok47` node `clear-badge-when-ats-2026-12-03-cursor-grok47` evidence `pass`

## measure-false-unresolved-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Count jobs whose Unresolved URL stamp is set even though a concrete apply or listing URL is already stored.
- **hypothesis** — If the badge is a misread of `unresolved_apply_url` while `apply_url` / `job_url` / `source_url` / alternates already contain a non-aggregator URL, then the false-unresolved count is greater than 0 and a display/API derivation can clear it without a poller change.
- **metric** — false-unresolved jobs, count; baseline this node; target a named baseline; guardrail jobs.db writes stay 0
- **change** — none
- **evidence** — pass. portal false-unresolved 43; all-status 132; portal still-unresolved 1481; description-only 0
- **results** — `attempts/unresolved-url-false-positive/measure-false-unresolved-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/unresolved-url-false-positive/measure-false-unresolved-2026-12-03-cursor-grok47.md`

## clear-badge-when-ats-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `scripts/apply_urls.py`, `scripts/test_apply_urls.py`, `dashboard/portal_catalog.py`, `dashboard/jobs_list.py`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/app.js`, `dashboard/test_unresolved_url_badge.py`, `dashboard/test_unresolved_url_badge.js`
- **parent** — measure-false-unresolved-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Stop showing Unresolved URL when a direct ATS or company listing URL is already on the job.
- **hypothesis** — If the portal catalog, the OmniDex list payload, and the badge predicates treat a non-aggregator http(s) URL as resolved, then portal false-unresolved jobs move from 43 to 0 and portal still-unresolved stays 1481, without writing jobs.db or changing the LinkedIn-resolve poller.
- **metric** — projected false-unresolved, count; baseline 43 portal-eligible and 132 all statuses; target 0 with portal still-unresolved 1481; guardrail jobs.db writes stay 0
- **change** — catalog, list payload, and badge predicates treat a non-aggregator http(s) URL as resolved
- **evidence** — pass. portal false-unresolved 43 → 0; still-unresolved 1481; false_unresolved_left 0
- **results** — `attempts/unresolved-url-false-positive/clear-badge-when-ats-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/unresolved-url-false-positive/clear-badge-when-ats-2026-12-03-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — portal false-unresolved 43 → 0, still-unresolved 1481, jobs.db writes 0
