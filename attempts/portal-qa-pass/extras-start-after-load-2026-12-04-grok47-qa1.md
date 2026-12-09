# extras-start-after-load-2026-12-04-grok47-qa1

- **owner** — cursor:grok47-qa1
- **status** — closed
- **parent** — ensurebar-no-throw-2026-12-04-grok47-qa1
- **type** — change
- **files** — dashboard/static/portal.js, dashboard/test_portal_extras.js
- **since** — 2026-12-04T07:42-05:00

## Intent

Call PortalExtras.start after idle extras load so j/k/f bind on cold boot.

## Hypothesis

If scheduleExtrasIdle/ensureExtras.then calls PortalExtras.start(uxBridge()), then cold-load j moves selection without relying on a cached PortalExtras from a prior visit.

Belief this fork changes (forks only): showAppView calls start only when PortalExtras already exists; idle load never starts the bridge.

## Metric

- **name** — cold_load_keyboard_j
- **baseline** — j does not move selection on cold boot (bridge never started)
- **target** — j moves selected job id after extras idle load
- **guardrail** — extras remain idle-scheduled (not blocking first paint); never-submit
- **repeat** — hard-refresh portal; wait idle; click first row; press j

## Change

`scheduleExtrasIdle` now `ensureExtras().then(() => PortalExtras.start(uxBridge()))`. Asserted in `test_portal_extras.js` and `test_portal_unified.py`. Deployed `portal.js` to Pi.

## Evidence

Verdict: pass. cold_load_keyboard_j: id moved `ralliant-…` → `southwest-…` on j; k returned; f focused `#search`. Guardrail: held (idle still via requestIdleCallback).

## Results (immutable)

- Hard-refresh `/portal?view=list&qa=grok47-keys`
- After idle: `portal_extras.js?v=list-density-6` loaded; `ux-filter-tools` host present
- j: selected id changed; k: moved back; f: `document.activeElement.id === "search"`
- virt: scrollTop mid-list first-row id changed; rows bounded
- console: 0 NotFoundError / TypeError
- Tests: `node dashboard/test_portal_extras.js` → portal extras ok

## Addendum

Ops note (not this node's metric): a prod restart briefly wrote empty `portal_catalog_snap/r44116-all` (count 0 in 0.22ms). Deleted empty snap + restart rebuilt 8432. Separate from Open list/search/Filters client bugs.
