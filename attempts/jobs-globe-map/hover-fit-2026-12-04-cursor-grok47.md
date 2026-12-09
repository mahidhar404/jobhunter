# hover-fit-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — filters-stay-2026-12-04-cursor-grok47
- **type** — change
- **files** — `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/static/portal.js`, `dashboard/test_jobs_map.js`
- **since** — 2026-12-04T06:05-05:00

## Intent

Show the full cluster card in free space, color its chips like the list, drop the close control, and fit the map to the markers.

## Hypothesis

If the hover card flips into the open side of the marker, chips reuse list tag classes, the close control is removed, and fitBounds runs on the marker bounds without a zoom-4 cap, then `node dashboard/test_jobs_map.js` exits 0 at `jobs-map-7` without a paid geo host.

Belief this fork changes (forks only): the card was cropped because it always opened upward, and maxZoom 4 kept empty ocean in frame.

## Metric

- **name** — hover placement, chip classes, close control, fitBounds
- **baseline** — popup offset fixed above the pin; chips are `.jobs-map-chip` (one blue); map Close button present; fitBounds maxZoom 4 once
- **target** — test exit 0; source has `tag yoe`, `tag salary`, `tag apply-direct`, `placePopup`, no `jobs-map-close` button, fitBounds without `maxZoom: 4`; HTML/loader query `jobs-map-7`
- **guardrail** — portal.js edit is only the map script query; never submit; no paid geo host
- **repeat** — `node dashboard/test_jobs_map.js`

## Change

Hover card measures free space inside the map and opens above, below, or to the side. Chips use the list classes `tag work-mode`, `tag yoe`, `tag salary`, `tag apply-direct`, `tag incomplete-jd`, and `tag source`. Map Close button removed. `fitBounds` uses marker edges with padding and maxZoom 6, and runs again when that bounds key changes. Portal.js change is only the `jobs-map-7` loader query.

## Evidence

pass. checks 68. Pi `GET /portal.js` contains `jobs_map.js?v=jobs-map-7`.

Verdict: pass. checks 0-feature → 68 (target test exit 0). Guardrail: held.

## Results (immutable)

`node dashboard/test_jobs_map.js` exit 0. Output: `checks 68 bulk_ms 12`.

Pi after rsync of `jobs_map.js`, `jobs_map.css`, `portal.js`, `portal.html`, `index.html`: placePopup present, no `jobs-map-chip`, no `jobs-map-close`, fitBounds `maxZoom: 6` and not `maxZoom: 4`, loader query `jobs-map-7`. `GET /portal` 200. `GET /portal.js` contains `jobs_map.js?v=jobs-map-7`.

## Addendum
