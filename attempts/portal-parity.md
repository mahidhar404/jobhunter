# Portal parity

- **question** — Can the public portal match OmniDex filter chrome and a grouped profile menu while staying a read-only feature subtraction?
- **success** — filter and profile markers from the thin region/mode popover to the personal filter set the catalog can honor, with portal pytest green
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (this task does not fill). No jobs.db writes. No Coverage, Dupes, Ready, Timeline, System Health, Beta, poll/prune, or ops presets. Keep RBAC. Do not edit personal `index.html`. Do not revert `jd_format.js`.
- **status** — solving

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-01T15:40-05:00` **open** `cursor:portal-parity` node `thorough-fix-2026-12-01-grok` parent `hover-menu-2026-12-01-grok` files: `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/portal_catalog.py`, `dashboard/http_portal.py`, `dashboard/test_portal_unified.py`
- `2026-12-01T15:48-05:00` **open** `cursor:portal-filters` node `filters-finish-2026-12-01-grok` parent `thorough-fix-2026-12-01-grok` files: `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/portal_catalog.py`, `dashboard/http_portal.py`, `dashboard/test_portal_unified.py`
- `2026-12-01T15:54-05:00` **closed** `cursor:portal-filters` node `filters-finish-2026-12-01-grok` evidence `pass`
- `2026-12-01T16:22-05:00` **open** `cursor:portal-stuck` node `remove-stuck-2026-12-01-grok` parent `filters-finish-2026-12-01-grok` files: `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/test_portal_unified.py`, `dashboard/test_portal_b.py`
- `2026-12-01T16:28-05:00` **closed** `cursor:portal-stuck` node `remove-stuck-2026-12-01-grok` evidence `pass`
- `2026-12-01T17:17-05:00` **open** `cursor:portal-filter-badge` node `filters-badge-2026-12-01-grok` parent `filters-finish-2026-12-01-grok` files: `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/omnidex-shell.css`, `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/test_jobs_paging.js`, `dashboard/test_section_filter_state.py`
- `2026-12-01T17:20-05:00` **closed** `cursor:portal-filter-badge` node `filters-badge-2026-12-01-grok` evidence `pass`
- `2026-12-01T18:44-05:00` **open** `cursor:portal-filter-label` node `filters-label-dot-2026-12-01-grok` parent `filters-badge-2026-12-01-grok` files: `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/omnidex-shell.css`, `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/test_jobs_paging.js`, `dashboard/test_section_filter_state.py`
- `2026-12-01T18:50-05:00` **closed** `cursor:portal-filter-label` node `filters-label-dot-2026-12-01-grok` evidence `pass`

## thorough-fix-2026-12-01-grok

- **status** — open
- **owner** — cursor:portal-parity
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/portal_catalog.py`, `dashboard/http_portal.py`, `dashboard/test_portal_unified.py`
- **parent** — hover-menu-2026-12-01-grok
- **type** — fork
- **intent** — Make the signed-in portal a feature-subtracted OmniDex: same filter chrome for catalog-backed controls, and a working grouped profile menu.
- **hypothesis** — If portal filters use the personal Filters toggle and popover for fields the shared catalog already stores, and `/api/u/jobs` applies those filters read-only, then portal HTML contains `filters-today`, `source-filter`, `yoe-filter`, `salary-filter`, and `profile-menu`, `filter_and_merge_user_jobs` honors `work_mode` and `company:`, and portal pytest stays green, without admin chips or jobs.db writes.
- **metric** — filter and profile markers, filter API, portal tests; baseline thin popover; target markers plus green pytest and node check; guardrail no admin controls and read-only catalog
- **change** — pending
- **evidence** — pending
- **results** — `attempts/portal-parity/thorough-fix-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-parity/thorough-fix-2026-12-01-grok.md`

## filters-finish-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-filters
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/portal_catalog.py`, `dashboard/http_portal.py`, `dashboard/test_portal_unified.py`
- **parent** — thorough-fix-2026-12-01-grok
- **type** — change
- **intent** — Finish signed-in portal filter parity for every catalog-backed control, leaving the profile popover and jd_format.js in place.
- **hypothesis** — If the portal popover shows the personal Filters controls `portal_job_matches_filters` already implements, and `filter_and_merge_user_jobs` plus `GET /api/u/jobs` apply those read-only params and `company:` search, then portal HTML contains `filters-today`, `source-filter`, `yoe-filter`, `date-filter`, `salary-filter`, `posted-accuracy-filter`, `apply-filter`, and `flags-filter`, a three-row fixture keeps only the remote Acme job, and portal pytest stays green, without admin controls or jobs.db writes.
- **metric** — portal filter markers, filtered row count, portal tests; baseline region and mode only; target eight filter ids, one kept row, green pytest
- **change** — portal Filters chrome for catalog-backed controls; `/api/u/jobs` read-only filter params; `company:` search
- **evidence** — pass. remote + `company:Acme` kept 1 of 3; pytest 21 passed; prod `/portal` 200
- **results** — `attempts/portal-parity/filters-finish-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-parity/filters-finish-2026-12-01-grok.md`

## remove-stuck-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-stuck
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/test_portal_unified.py`, `dashboard/test_portal_b.py`
- **parent** — filters-finish-2026-12-01-grok
- **type** — change
- **intent** — Remove Stuck as a user-portal target while leaving stored stuck rows and Personal OmniDex unchanged.
- **hypothesis** — If the portal drops the Stuck chip, status button, and Start-on option, and folds stored stuck rows into the In Progress list and count, then `/portal` HTML has no Stuck chip and portal pytest stays green, without deleting user_portal rows or editing personal OmniDex.
- **metric** — Stuck chip presence on portal HTML, plus portal pytest; baseline chip present; target chip absent and pytest green
- **change** — Portal UI no longer offers Stuck. Stored stuck rows fold into the In Progress chip and list. API `status=stuck` is unchanged. Personal OmniDex still has the Stuck chip.
- **evidence** — pass. `/portal` and `/app` `data-queue="stuck"` 0; home chip 1. Pytest 19 passed.
- **results** — `attempts/portal-parity/remove-stuck-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-parity/remove-stuck-2026-12-01-grok.md`

## filters-badge-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-filter-badge
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/omnidex-shell.css`, `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/test_jobs_paging.js`, `dashboard/test_section_filter_state.py`
- **parent** — filters-finish-2026-12-01-grok
- **type** — change
- **intent** — Make the Filters control read as one applied filter and the result total, without a middot sentence.
- **hypothesis** — If the control keeps the word Filters, shows a filled badge only when the active count is greater than 0, and shows the match total as muted “N jobs”, then `filtersToggleLabel(1, 450)` moves from `Filters · 1 · 450` to `Filters 1 450 jobs` and `filtersToggleLabel(0, 740)` is `Filters 740 jobs` with an empty badge, without removing the filters popover or the other-roles and status move-to functions.
- **metric** — filters toggle label pattern; baseline `Filters · 1 · 450`; target `Filters 1 450 jobs` and empty badge at 0; guardrail popover plus other-roles and status move-to stay
- **change** — Filters word, filled active-count badge only when count > 0, dim “N jobs” total. Same chrome on portal and personal. Popover unchanged.
- **evidence** — pass. `Filters · 1 · 450` → `Filters 1 450 jobs`; zero filters is `Filters 740 jobs` with an empty badge. Prod `/portal` and `/` 200. `rolesPagerHtml` and Move to still in deployed portal.js
- **results** — `attempts/portal-parity/filters-badge-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-parity/filters-badge-2026-12-01-grok.md`

## filters-label-dot-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-filter-label
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/omnidex-shell.css`, `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/test_jobs_paging.js`, `dashboard/test_section_filter_state.py`
- **parent** — filters-badge-2026-12-01-grok
- **type** — change
- **intent** — Make the Filters control read as a pluralized count and result total separated by a middot.
- **hypothesis** — If the toggle drops the filled count badge and shows “1 filter · N jobs” (pluralized) or “FILTERS · N jobs” when none are active, then `filtersToggleLabel(1, 450)` moves from `Filters 1 450 jobs` to `1 filter · 450 jobs` and `filtersToggleLabel(0, 740)` becomes `FILTERS · 740 jobs`, without removing the filters popover or the other-roles and status move-to functions.
- **metric** — filters toggle label pattern; baseline `Filters 1 450 jobs`; target `1 filter · 450 jobs` and `FILTERS · 740 jobs` at zero; guardrail popover plus other-roles and status move-to stay
- **change** — Toggle label is `1 filter · N jobs` / `N filters · N jobs`, or `FILTERS · N jobs` when none are active. Badge stays empty. Same phrase on portal and personal. Popover unchanged.
- **evidence** — pass. `Filters 1 450 jobs` → `1 filter · 450 jobs`; zero is `FILTERS · 740 jobs`. Prod `/portal` and `/` 200. `rolesPagerHtml` and Move to still in deployed portal.js
- **results** — `attempts/portal-parity/filters-label-dot-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-parity/filters-label-dot-2026-12-01-grok.md`

## Stopped
