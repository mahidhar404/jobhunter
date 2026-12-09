# filter-controls-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — google-search-2026-12-03-cursor-grok47
- **type** — change
- **files** — dashboard/static/filter_drawer.js, dashboard/static/filter_drawer.css, dashboard/test_filter_drawer.js, dashboard/static/filters_snapshot.js
- **since** — 2026-12-04T00:12-05:00

## Intent

Replace the portal filter form with a drawer of sliders, radios, chip lists, and switches that narrow the same catalog list.

## Hypothesis

If years, salary, posted window, work mode, clearance, staffing, Easy Apply, regions, sources, and skills are expressed as those controls and applied to each job, then `node dashboard/test_filter_drawer.js` moves from 0 assertions to 16 without editing portal_extras.js, portal.html, theme.css, or jobs_map.css.

Belief this fork changes (forks only): the search box was not the missing piece; the filter form itself was still the old selects.

## Metric

- **name** — assertions in `node dashboard/test_filter_drawer.js`
- **baseline** — 0
- **target** — 16 passing
- **guardrail** — never submit, never CAPTCHA, never guess EEO; favorites markup stays; map z-index file stays; no paid API
- **repeat** — `node dashboard/test_filter_drawer.js`

## Research adopted

Ideas only. No InstantSearch build, no Linear SDK.

1. Searchable facet list with select-all and clear, from Algolia InstantSearch `refinementList` (algolia.com widgets/refinement-list). Used for regions, sources, and skills.
2. One labeled row and a segmented control for a single choice, from Linear’s filter menu (linear.app/docs/filters). Used for work mode, job type, Easy Apply, staffing, and clearance.
3. Pill chips for multi-value fields, from Notion database filters. Used for regions and skills.
4. Min and max on one track plus numeric boxes, the usual dual-range pattern (two inputs, thumbs only receive clicks). Used for years and salary.

## Change

Added `filter_drawer.js` and `filter_drawer.css`. The drawer writes the existing selects and checkboxes, and `JHListSearch.rank` drops jobs the selects cannot express (a 120–180k band, a 15-day window). `filters_snapshot.js` loads the module after list search.

## Evidence

pass. `node dashboard/test_filter_drawer.js` → `pass 16` (baseline 0, target 16). Guardrail: held. portal_extras.js, portal.html, theme.css, and jobs_map.css were not edited.

## Results (immutable)

2026-12-04T00:20-05:00. `node dashboard/test_filter_drawer.js` printed `pass 16`. `node dashboard/test_list_search.js` still printed `pass 18`.

Pi `/home/yoges/job-hunter-staging`. `systemctl --user restart jobhunter-prod.service` → `active`. `GET /portal` 200. Stamped snapshot query starts `51f2148-16a1b5fd-`. That body contains `filter_drawer.js?v=filter-drawer-1`. `GET /filter_drawer.js?v=filter-drawer-1` 200, 25348 bytes. `GET /filter_drawer.css?v=filter-drawer-1` 200, 5542 bytes.

## Addendum
