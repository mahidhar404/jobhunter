# Portal QA pass — Open list, search, Filters

- **question** — Do portal Open list, search, and Filters work end-to-end on Pi (boot/sign-in, populate, virtualize, chips, typeahead, operators, drawer, favorites, j/k/f, density) without console-breaking errors?
- **success** — checklist pass-rate from unknown (first node measures) to ≥90% of named checks pass (blockers = 0); each check scored pass/fail with evidence
- **guardrails** — never submit; never CAPTCHA; never guess EEO; dummy autofill only; load-efficient fixes only (no drive-by refactors); do not thrash unrelated dirty-tree files
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-04T07:12-05:00` **open** `cursor:grok47-qa1` node `measure-open-list-ux-2026-12-04-grok47-qa1` parent `none` files: `none`
- `2026-12-04T07:18-05:00` **closed** `cursor:grok47-qa1` node `measure-open-list-ux-2026-12-04-grok47-qa1` evidence `fail`
- `2026-12-04T07:18-05:00` **open** `cursor:grok47-qa1` node `allow-search-filter-static-2026-12-04-grok47-qa1` parent `measure-open-list-ux-2026-12-04-grok47-qa1` files: `dashboard/http_portal.py`, `dashboard/test_portal_unified.py`
- `2026-12-04T07:32-05:00` **closed** `cursor:grok47-qa1` node `allow-search-filter-static-2026-12-04-grok47-qa1` evidence `pass`
- `2026-12-04T07:32-05:00` **open** `cursor:grok47-qa1` node `ensurebar-no-throw-2026-12-04-grok47-qa1` parent `allow-search-filter-static-2026-12-04-grok47-qa1` files: `dashboard/static/portal_extras.js`, `dashboard/test_portal_extras.js`
- `2026-12-04T07:42-05:00` **closed** `cursor:grok47-qa1` node `ensurebar-no-throw-2026-12-04-grok47-qa1` evidence `pass`
- `2026-12-04T07:42-05:00` **open** `cursor:grok47-qa1` node `extras-start-after-load-2026-12-04-grok47-qa1` parent `ensurebar-no-throw-2026-12-04-grok47-qa1` files: `dashboard/static/portal.js`, `dashboard/test_portal_extras.js`
- `2026-12-04T07:48-05:00` **closed** `cursor:grok47-qa1` node `extras-start-after-load-2026-12-04-grok47-qa1` evidence `pass`

## measure-open-list-ux-2026-12-04-grok47-qa1

- **status** — closed
- **owner** — cursor:grok47-qa1
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Score Open list / search / Filters on live Pi portal and name any blockers.
- **hypothesis** — If we hard-refresh stamped assets and exercise the checklist against Pi portal, then we get a scored pass/fail table (baseline) and zero or named console-breaking blockers without product edits.
- **metric** — checklist_pass_count, count of 14 named checks; baseline this node is the baseline; target ≥13/14 pass and 0 console-breaking; guardrail never-submit / no real PII in evidence
- **change** — none
- **evidence** — fail, 3/14 pass; blockers = list_search/filter_drawer 403 for portal role
- **results** — `attempts/portal-qa-pass/measure-open-list-ux-2026-12-04-grok47-qa1.md` section Results
- **documents** — `attempts/portal-qa-pass/measure-open-list-ux-2026-12-04-grok47-qa1.md`
- forked-by: `allow-search-filter-static-2026-12-04-grok47-qa1`

## allow-search-filter-static-2026-12-04-grok47-qa1

- **status** — closed
- **owner** — cursor:grok47-qa1
- **files** — `dashboard/http_portal.py`, `dashboard/test_portal_unified.py`
- **parent** — measure-open-list-ux-2026-12-04-grok47-qa1
- **type** — change
- **intent** — Allow portal users to load list_search and filter_drawer static assets so typeahead and Filters drawer can boot.
- **hypothesis** — If `_PORTAL_ALLOWED_STATIC` includes `list_search.js|css` and `filter_drawer.js|css` and the shell-assets test asserts them, then portal-session GETs move from 403→200 and JHListSearch/JHFilterDrawer boot without widening allowlist to owner-only `/app.js`.
- **metric** — portal GET status for the four assets; baseline 403; target 200; guardrail `/app.js` stays 403 for portal role
- **change** — added the four filenames to `_PORTAL_ALLOWED_STATIC`; extended allowlist + shell-assets tests
- **evidence** — pass, four assets 403→200; `/app.js` stays 403; pytest 2 passed
- **results** — `attempts/portal-qa-pass/allow-search-filter-static-2026-12-04-grok47-qa1.md` section Results
- **documents** — `attempts/portal-qa-pass/allow-search-filter-static-2026-12-04-grok47-qa1.md`
- forked-by: `ensurebar-no-throw-2026-12-04-grok47-qa1`

## ensurebar-no-throw-2026-12-04-grok47-qa1

- **status** — closed
- **owner** — cursor:grok47-qa1
- **files** — `dashboard/static/portal_extras.js`, `dashboard/test_portal_extras.js`
- **parent** — allow-search-filter-static-2026-12-04-grok47-qa1
- **type** — change
- **intent** — Keep j/k/f bound even when Filters chrome mount races; stop ensureBar NotFoundError from aborting PortalExtras.start.
- **hypothesis** — If ensureBar try/catches insertBefore and start binds keydown before/despite bar mount failure, then fresh portal load has 0 insertBefore rejections and j moves selection without a manual start() call.
- **metric** — ensureBar never throws; start binds keydown before ensureBar; `node dashboard/test_portal_extras.js` passes
- **change** — try/catch + contains() guard in ensureBar; start binds keydown before ensureBar
- **evidence** — pass, `node dashboard/test_portal_extras.js` → portal extras ok; deployed to Pi
- **results** — `attempts/portal-qa-pass/ensurebar-no-throw-2026-12-04-grok47-qa1.md` section Results
- **documents** — `attempts/portal-qa-pass/ensurebar-no-throw-2026-12-04-grok47-qa1.md`
- forked-by: `extras-start-after-load-2026-12-04-grok47-qa1`

## extras-start-after-load-2026-12-04-grok47-qa1

- **status** — closed
- **owner** — cursor:grok47-qa1
- **files** — `dashboard/static/portal.js`, `dashboard/test_portal_extras.js`
- **parent** — ensurebar-no-throw-2026-12-04-grok47-qa1
- **type** — change
- **intent** — Call PortalExtras.start after idle extras load so j/k/f bind on cold boot.
- **hypothesis** — If scheduleExtrasIdle/ensureExtras.then calls PortalExtras.start(uxBridge()), then cold-load j moves selection without relying on a cached PortalExtras from a prior visit.
- **metric** — cold-load keyboard_j moves selected id; baseline fail (start skipped when extras not yet loaded); target pass; guardrail never-submit, extras still idle-scheduled
- **change** — scheduleExtrasIdle().then → PortalExtras.start(uxBridge()); tests assert start-after-load
- **evidence** — pass, cold-load j moved selection; k moved back; f focused #search; virt ok; 0 console NotFoundError
- **results** — `attempts/portal-qa-pass/extras-start-after-load-2026-12-04-grok47-qa1.md` section Results
- **documents** — `attempts/portal-qa-pass/extras-start-after-load-2026-12-04-grok47-qa1.md`

## Final scorecard (post-fix)

| # | check | result |
|---|---|---|
| 1 | boot / sign-in persistence | pass |
| 2 | Open list populates | pass |
| 3 | virtualized scroll | pass |
| 4 | chips readable / spaced | pass |
| 5 | search typeahead | pass |
| 6 | search operators | pass |
| 7 | Filters drawer sliders | pass |
| 8 | Filters drawer pills | pass |
| 9 | favorites | pass |
| 10 | keyboard j | pass |
| 11 | keyboard k | pass |
| 12 | keyboard f | pass (focuses search) |
| 13 | density | pass |
| 14 | no console-breaking errors | pass |

## Stopped

- 2026-12-04 — done — success metric met (≥13/14; achieved 14/14) after allowlist + extras start fixes — checklist 14/14

