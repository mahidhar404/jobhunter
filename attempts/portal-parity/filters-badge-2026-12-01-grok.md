# filters-badge-2026-12-01-grok

- **owner** — cursor:portal-filter-badge
- **status** — closed
- **parent** — filters-finish-2026-12-01-grok
- **type** — change
- **files** — dashboard/static/portal.html, dashboard/static/portal.js, dashboard/static/omnidex-shell.css, dashboard/static/index.html, dashboard/static/app.js, dashboard/test_jobs_paging.js, dashboard/test_section_filter_state.py
- **since** — 2026-12-01T17:17-05:00

## Intent

Make the Filters control read as one applied filter and the result total, without a middot sentence.

## Hypothesis

If the control keeps the word Filters, shows a filled badge only when the active count is greater than 0, and shows the match total as muted “N jobs”, then `filtersToggleLabel(1, 450)` moves from `Filters · 1 · 450` to `Filters 1 450 jobs` and `filtersToggleLabel(0, 740)` is `Filters 740 jobs` with an empty badge, without removing the filters popover or the other-roles and status move-to functions.

Belief this fork changes: n/a — root of this badge question. Parent finished filter parity; this node only changes the toggle chrome.

## Metric

- **name** — filters toggle label pattern
- **baseline** — `Filters · 1 · 450` (active and total look the same)
- **target** — `filtersToggleLabel(1, 450)` is `Filters 1 450 jobs`; `filtersToggleLabel(0, 740)` is `Filters 740 jobs`; chrome badge is `1` when active is 1 and empty when active is 0
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (no fill). Popover ids stay. `renderOtherRoles` and status move-to markup stay. No jobs.db writes.
- **repeat** — `node dashboard/test_jobs_paging.js` and `node --check dashboard/static/portal.js` and `node --check dashboard/static/app.js`

## Change

Filters toggle is the word Filters, a filled count badge only when active filters are greater than 0, and a dim “N jobs” total. Phone hides the jobs total. The same chrome is on portal and personal OmniDex. Popover markup is unchanged.

## Evidence

pass. `filtersToggleLabel(1, 450)` is `Filters 1 450 jobs` (baseline `Filters · 1 · 450`). `filtersToggleLabel(0, 740)` is `Filters 740 jobs` and the badge string is empty. `node dashboard/test_jobs_paging.js` ok. `node --check` on portal.js and app.js exit 0. Prod GET /portal, /portal.js, /omnidex-shell.css, /, /app.js all 200 with the badge markers. Guardrail: held. `rolesPagerHtml` and `Move to` still in deployed portal.js. Popover id still in /portal.

Verdict: pass. Label `Filters · 1 · 450` → `Filters 1 450 jobs` (target `Filters 1 450 jobs`). Guardrail: held.

## Results (immutable)

2026-12-01T17:19-05:00. Baseline string in `dashboard/test_jobs_paging.js` was `Filters · 1 · 450`.

`node --check dashboard/static/portal.js` exit 0. `node --check dashboard/static/app.js` exit 0. `node dashboard/test_jobs_paging.js` → `ok test_jobs_paging`. Assertions: `filtersToggleLabel(1, 450)` = `Filters 1 450 jobs`; `filtersToggleLabel(0, 740)` = `Filters 740 jobs`; badge `1` then `""`.

Deploy backup `/home/yoges/backup-filters-badge-171910/`. Rsync of `portal.html`, `portal.js`, `omnidex-shell.css`, `index.html`, `app.js` to `/home/yoges/job-hunter-staging/dashboard/static/`. One `systemctl --user restart jobhunter-prod` → active.

Loopback: `GET /portal` 200 (25892) contains `filters-active-badge`, `filters-match-count`, `filters-popover`, `badge=filters-badge-1`. `GET /portal.js?v=badge=filters-badge-1` 200 contains `paintPortalFiltersToggle`, `rolesPagerHtml`, `Move to`. `GET /omnidex-shell.css?v=badge=filters-badge-1` 200 contains `.filters-active-badge`. `GET /` 200 contains `filters-active-badge` and `badge=filters-badge-1`. `GET /app.js?v=badge=filters-badge-1` 200 contains `filtersToggleChrome` and `filters-active-badge`.

Guardrail: held. No jobs.db write. No fill.

## Addendum
