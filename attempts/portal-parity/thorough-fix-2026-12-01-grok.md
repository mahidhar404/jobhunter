# thorough-fix-2026-12-01-grok

- **owner** — cursor:portal-parity
- **status** — open
- **parent** — hover-menu-2026-12-01-grok
- **type** — fork
- **files** — dashboard/static/portal.html, dashboard/static/portal.css, dashboard/static/portal.js, dashboard/portal_catalog.py, dashboard/http_portal.py, dashboard/test_portal_unified.py
- **since** — 2026-12-01T15:40-05:00

## Intent

Make the signed-in portal a feature-subtracted OmniDex: same filter chrome for catalog-backed controls, and a working grouped profile menu.

## Hypothesis

If portal filters use the personal Filters toggle and popover for fields the shared catalog already stores, and `/api/u/jobs` applies those filters read-only, then portal HTML contains `filters-today`, `source-filter`, `yoe-filter`, `salary-filter`, and `profile-menu`, `filter_and_merge_user_jobs` honors `work_mode` and `company:`, and portal pytest stays green, without admin chips or jobs.db writes.

Belief this fork changes (forks only): filter parity is part of the same chrome pass as the profile menu, not a later sibling.

## Metric

- **name** — filter and profile markers, filter API, portal tests
- **baseline** — portal popover has region and work mode only; profile menu markup has no CSS or JS; `filter_and_merge_user_jobs` filters queue, region, and bare `q` only
- **target** — HTML has `filters-today`, `source-filter`, `yoe-filter`, `date-filter`, `salary-filter`, `profile-menu`; no `ops-preset`, `empty-deleted`, or `stat-discovery`; unit filter keeps remote / `company:Acme` and drops the other row; pytest `test_portal_unified.py` `test_portal_account_safety.py` `test_security_headers.py` pass; `node --check dashboard/static/portal.js` exit 0
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (this task does not fill); no jobs.db writes; no admin OmniDex controls; RBAC unchanged; `index.html` not edited; `jd_format.js` not reverted
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_unified.py dashboard/test_portal_account_safety.py dashboard/test_security_headers.py -q` and `node --check dashboard/static/portal.js`

## Change

pending

## Evidence

pending

Verdict: pending.

## Results (immutable)

pending

## Addendum

2026-12-01T15:44-05:00 — Profile panel was in normal flow inside the header (no popover CSS), so the menu read as a text dump over the queue chips. `portal.css` now hides `.profile-popover` until hover, focus-within, or `.open`, with a 240px bordered panel. `portal.js` paints initials, name, and email separately. Backup `/home/yoges/backup-portal-profile-154411/`. One `jobhunter-prod` restart. `GET /portal` 200, body has `profile-menu`, `profile-symbol`, `profile-popover`, `portal-menu-2`, `jd_format.js`. Served `portal.css?v=portal-menu-2` contains `.profile-popover` and `display: none`. Filter parity is still open on this node.
