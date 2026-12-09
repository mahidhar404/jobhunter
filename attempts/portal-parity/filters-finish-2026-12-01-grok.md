# filters-finish-2026-12-01-grok

- **owner** — cursor:portal-filters
- **status** — closed
- **parent** — thorough-fix-2026-12-01-grok
- **type** — change
- **files** — dashboard/static/portal.html, dashboard/static/portal.js, dashboard/portal_catalog.py, dashboard/http_portal.py, dashboard/test_portal_unified.py
- **since** — 2026-12-01T15:48-05:00

## Intent

Finish signed-in portal filter parity for every catalog-backed control, leaving the profile popover and jd_format.js in place.

## Hypothesis

If the portal popover shows the personal Filters controls `portal_job_matches_filters` already implements, and `filter_and_merge_user_jobs` plus `GET /api/u/jobs` apply those read-only params and `company:` search, then portal HTML contains `filters-today`, `source-filter`, `yoe-filter`, `date-filter`, `salary-filter`, `posted-accuracy-filter`, `apply-filter`, and `flags-filter`, a three-row fixture keeps only the remote Acme job, and portal pytest stays green, without admin controls or jobs.db writes.

Belief this fork changes: filter parity is the remaining gap after the profile popover, not a second chrome rewrite.

## Metric

- **name** — portal filter markers, filtered row count, portal tests
- **baseline** — popover has region and work mode only; `filter_and_merge_user_jobs` ignores `filters` and `company:`
- **target** — HTML has the eight filter ids above plus `filters-popover-clear` and `profile-menu`; omits `ops-preset`, `empty-deleted`, `group-by`, `deleted-reason-filter`, `multi_opening`, and `needs_url`; fixture query `work_mode=remote` and `company:Acme` returns 1 job id `a`; pytest `test_portal_unified.py` `test_portal_account_safety.py` `test_security_headers.py` pass; `node --check dashboard/static/portal.js` exit 0; profile popover and `jd_format.js` remain
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (this task does not fill); no jobs.db writes; no admin OmniDex controls; `index.html` not edited; `portal.css` profile rules not edited; `jd_format.js` not reverted
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_unified.py dashboard/test_portal_account_safety.py dashboard/test_security_headers.py -q` and `node --check dashboard/static/portal.js`

## Change

Portal Filters popover now uses the personal chrome for catalog-backed controls: Today, source, mode, YOE, posted, pay, posted accuracy, apply URL, flags, and region. Group, sort, saved presets, export, deleted reason, multi-opening, and needs-url stay hidden. `filter_and_merge_user_jobs` applies `portal_job_matches_filters` and `company:` search. `GET /api/u/jobs` accepts read-only `work_mode`/`mode`, `source`, `yoe`, `salary`, `posted`/`date`, `posted_accuracy`, `apply`, and `flags`, and folds them into the ETag.

## Evidence

pass. Fixture `work_mode=remote` + `company:Acme` returned 1 job (`a`) from 3. HTML markers present; admin markers absent. Pytest 21 passed. `node --check dashboard/static/portal.js` exit 0. Guardrail held.

Verdict: pass. Filtered rows 3 → 1 (target 1). Guardrail: held.

## Results (immutable)

2026-12-01T15:54-05:00. Baseline was region + work mode only, and `filter_and_merge_user_jobs` ignored `filters` and `company:`.

After: portal HTML contains `filters-today`, `source-filter`, `yoe-filter`, `date-filter`, `salary-filter`, `posted-accuracy-filter`, `apply-filter`, `flags-filter`, `filters-popover-clear`, `profile-menu`, `profile-popover`, `profile-symbol`, `portal-menu-2`, `jd_format.js`, `portal-filters-1`. Absent: `ops-preset`, `empty-deleted`, `group-by`, `deleted-reason-filter`, `multi_opening`, `needs_url`, `stat-discovery`.

`filter_and_merge_user_jobs` and `GET /api/u/jobs?work_mode=remote&q=company:Acme` returned `["a"]` (`total` 1). `mode=hybrid&q=company:Acme` returned `["b"]` with a different ETag.

Repeat: `.venv/bin/python3 -m pytest dashboard/test_portal_unified.py dashboard/test_portal_account_safety.py dashboard/test_security_headers.py -q` → 21 passed. `node --check dashboard/static/portal.js` exit 0.

Deploy: backup `/home/yoges/backup-portal-filters-155256/`. Rsynced `portal.html`, `portal.js`, `portal_catalog.py`, `http_portal.py` only. One `jobhunter-prod` restart → active. Loopback `GET /portal` 200 (18202 bytes) with those markers and none of the hidden ones. `GET /portal.js?v=portal-filters-1` 200 contains `jobMatchesPortalFilters`. `GET /portal.css?v=portal-menu-2` 200 still has `.profile-popover` and `display: none`. `GET /` 200 with `<title>OmniDex</title>`. `index.html`, `jd_format.js`, and `portal.css` were not in the rsync.

Guardrail: held. No jobs.db write. Profile popover and `jd_format.js` unchanged.
