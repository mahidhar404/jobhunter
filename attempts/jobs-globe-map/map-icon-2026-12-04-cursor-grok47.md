# map-icon-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — hover-fit-2026-12-04-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **since** — 2026-12-04T06:20-05:00

## Intent

Show the globe beside Open before the map stylesheet loads.

## Hypothesis

If the button’s SVG has its own width and height and the idle styles live in portal.css, then the glyph is visible before Map is clicked and `node dashboard/test_jobs_map.js` exits 0 at jobs-map-8.

Belief this fork changes (forks only): the empty rectangle is the unstyled SVG, because jobs_map.css is deferred until the click.

## Metric

- **name** — idle globe markup
- **baseline** — map button styles only in deferred jobs_map.css; SVG has no width or height
- **target** — test exit 0; portal.css sizes `.mission-stats .map-toggle svg`; SVG has width and height; loader query jobs-map-8
- **guardrail** — portal.js change is only the map asset query; never submit
- **repeat** — `node dashboard/test_jobs_map.js`

## Change

Inline SVG keeps width and height attributes. Idle size, color, and border live in portal.css, which loads with the page. jobs_map.css stays deferred.

## Evidence

pass. checks 70. Pi `/portal` contains `width="18" height="18"` and `icon=jobs-map-8`. `/portal.js` requests `jobs_map.css?v=jobs-map-8`.

Verdict: pass. checks 68 → 70 (target test exit 0). Guardrail: held.

## Results (immutable)

`node dashboard/test_jobs_map.js` exit 0. Output: `checks 70 bulk_ms 22`.

Pi loopback `GET /portal` 200 body contains `width="18" height="18"` and `icon=jobs-map-8`. `GET /portal.js` contains `jobs_map.css?v=jobs-map-8`.

## Addendum
