# fix-findbar-onerow-2026-12-04-cursor-grok47-audit-ui

- **owner** — cursor:grok47-audit-ui
- **status** — open
- **parent** — measure-adversarial-ui-2026-12-04-cursor-grok47-audit-ui
- **type** — change
- **files** — dashboard/static/list_search.css, dashboard/static/list_search.js, dashboard/test_list_search.js, dashboard/static/filters_snapshot.js, dashboard/static/portal.html
- **since** — 2026-12-04T07:32-05:00

## Intent

Keep Search and Filters on one findbar row in the ~300px queue pane.

## Hypothesis

If `#jh-findbar .list-search` uses `flex: 1 1 0%` (basis 0) instead of `1 1 auto`, then Search and Filters share one row (Δy≤8px) in a 300px pane while meta can still wrap, without breaking typeahead tests or map-in-header.

Belief this fork changes (forks only): Content-sized `flex-basis: auto` on `.list-search` wrapped Filters under search before the item could shrink.

## Metric

- **name** — findbar_same_row
- **baseline** — stacked (search y=50, Filters y=102, Δy≈52) on Pi with list-search-5
- **target** — Δy≤8px; search width ≥80px beside Filters; `node dashboard/test_list_search.js` passes; map remains in header
- **guardrail** — never-submit; SCORECARD untouched; typeahead still boots
- **repeat** — hard-refresh Pi `/portal`; measure `#search` vs `#filters-toggle` getBoundingClientRect; `node dashboard/test_list_search.js`

## Change

pending

## Evidence

pending

## Results (immutable)

## Addendum
