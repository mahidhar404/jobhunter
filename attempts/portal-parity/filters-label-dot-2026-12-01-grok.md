# filters-label-dot-2026-12-01-grok

- **owner** — cursor:portal-filter-label
- **status** — closed
- **parent** — filters-badge-2026-12-01-grok
- **type** — change
- **files** — dashboard/static/portal.html, dashboard/static/portal.js, dashboard/static/omnidex-shell.css, dashboard/static/index.html, dashboard/static/app.js, dashboard/test_jobs_paging.js, dashboard/test_section_filter_state.py
- **since** — 2026-12-01T18:44-05:00

## Intent

Make the Filters control read as a pluralized count and result total separated by a middot.

## Hypothesis

If the toggle drops the filled count badge and shows “1 filter · N jobs” (pluralized) or “FILTERS · N jobs” when none are active, then `filtersToggleLabel(1, 450)` moves from `Filters 1 450 jobs` to `1 filter · 450 jobs` and `filtersToggleLabel(0, 740)` becomes `FILTERS · 740 jobs`, without removing the filters popover or the other-roles and status move-to functions.

Belief this fork changes: the badge digit is harder to read than a pluralized “filter” word with a middot. Parent kept a filled badge and no middot.

## Metric

- **name** — filters toggle label pattern
- **baseline** — `Filters 1 450 jobs`; zero is `Filters 740 jobs` plus an empty badge
- **target** — `filtersToggleLabel(1, 450)` is `1 filter · 450 jobs`; `filtersToggleLabel(2, 450)` is `2 filters · 450 jobs`; `filtersToggleLabel(1, 1)` is `1 filter · 1 job`; `filtersToggleLabel(0, 740)` is `FILTERS · 740 jobs`; badge string stays empty
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (no fill). Popover ids stay. `renderOtherRoles` and status move-to markup stay. No jobs.db writes.
- **repeat** — `node dashboard/test_jobs_paging.js` and `node --check dashboard/static/portal.js` and `node --check dashboard/static/app.js`

## Change

Filters toggle text is a pluralized middot phrase: `1 filter · N jobs`, `N filters · N jobs`, or `FILTERS · N jobs` when the active count is 0. The filled badge stays empty. Phone drops the jobs half. Portal and personal OmniDex share the phrase. Popover markup is unchanged. Cache query is `label=filters-dot-1`.

## Evidence

pass. `filtersToggleLabel(1, 450)` is `1 filter · 450 jobs` (baseline `Filters 1 450 jobs`). `filtersToggleLabel(2, 450)` is `2 filters · 450 jobs`. `filtersToggleLabel(1, 1)` is `1 filter · 1 job`. `filtersToggleLabel(0, 740)` is `FILTERS · 740 jobs`. Badge string is empty. `node dashboard/test_jobs_paging.js` ok. `node --check` on portal.js and app.js exit 0. Prod GET /portal, /portal.js, /omnidex-shell.css, /, /app.js all 200 with `label=filters-dot-1`. Guardrail: held. `rolesPagerHtml` and `Move to` still in deployed portal.js. Popover id still in /portal.

Verdict: pass. Label `Filters 1 450 jobs` → `1 filter · 450 jobs` (target `1 filter · 450 jobs`). Zero `FILTERS · 740 jobs`. Guardrail: held.

## Results (immutable)

2026-12-01T18:50-05:00. Baseline string in the prior node was `Filters 1 450 jobs`.

`node --check dashboard/static/portal.js` exit 0. `node --check dashboard/static/app.js` exit 0. `node dashboard/test_jobs_paging.js` → `ok test_jobs_paging`. Assertions: `1 filter · 450 jobs`; `2 filters · 450 jobs`; `1 filter · 1 job`; `FILTERS · 740 jobs`; badge `""`.

Deploy backup `/home/yoges/backup-filters-dot-1844/`. Rsync of `portal.html`, `portal.js`, `omnidex-shell.css`, `index.html`, `app.js` to `/home/yoges/job-hunter-staging/dashboard/static/`. One `systemctl --user restart jobhunter-prod` → active.

Loopback: `GET /portal` 200 (25888) contains `label=filters-dot-1`, `filters-popover`. `GET /portal.js?v=label=filters-dot-1` 200 contains `1 filter`, `FILTERS`, `rolesPagerHtml`, `Move to`. `GET /omnidex-shell.css?v=label=filters-dot-1` 200 contains `text-transform: none`. `GET /` 200 contains `label=filters-dot-1` and `filters-popover`. `GET /app.js?v=label=filters-dot-1` 200 contains `1 filter` and `FILTERS`.

Guardrail: held. No jobs.db write. No fill.

## Addendum
