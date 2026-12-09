# visible-drawer-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — filter-controls-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/filter_drawer.js, dashboard/static/filter_drawer.css, dashboard/static/filters_snapshot.js
- **since** — 2026-12-04T00:16-05:00

## Intent

Make the Filters control chrome impossible to miss: a right-side drawer, old dropdowns hidden, sliders on top, Actions and Shortcuts left in place.

## Hypothesis

If the drawer injects its own layout rules and hides the old selects inline, a hard refresh of `filter-drawer-2` shows the slider drawer instead of the old form, and `node dashboard/test_filter_drawer.js` stays at 16.

Belief this fork changes: the controls existed but the panel was still the short dropdown, so the old form filled the view.

## Metric

- **name** — `node dashboard/test_filter_drawer.js` assertions, and live `filter-drawer-2` contains `jh-fd-critical`
- **baseline** — 16 logic assertions already passing; live query was `filter-drawer-1` and the panel max-height was 420px
- **target** — 16 still passing, and Pi `GET /filter_drawer.js?v=filter-drawer-2` contains `jh-fd-critical`
- **guardrail** — do not edit jobs_map, jd_format, skills_extract, theme.css, or portal_extras.js; keep `#ux-filter-tools` and favorites
- **repeat** — `node dashboard/test_filter_drawer.js`

## Change

The open Filters panel is a full-height drawer. Old dropdowns are hidden inline. A critical style tag forces the side layout even if the shell stylesheet still describes a 420px dropdown. Cache query is `filter-drawer-2`. Actions (`#ux-filter-tools`) and Shortcuts stay.

## Evidence

pass. `node dashboard/test_filter_drawer.js` still `pass 16`. Pi `GET /filter_drawer.js?v=filter-drawer-2` contains `jh-fd-critical` (2 hits). CSS 200, 6799 bytes. Guardrail held.

## Results (immutable)

2026-12-04T00:22-05:00. `node dashboard/test_filter_drawer.js` → `pass 16`.

Pi restart `jobhunter-prod.service` active. `GET /portal` 200. Snapshot contains `filter_drawer.js?v=filter-drawer-2`. `GET /filter_drawer.js?v=filter-drawer-2` includes `jh-fd-critical`. `GET /filter_drawer.css?v=filter-drawer-2` 200, 6799 bytes.

## Addendum
