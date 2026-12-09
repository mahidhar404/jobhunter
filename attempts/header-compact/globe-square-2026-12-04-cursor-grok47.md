# globe-square-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — shrink-strip-2-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/portal.css, dashboard/static/portal.html, dashboard/static/jobs_map.css, dashboard/static/portal.js, dashboard/static/index.html, dashboard/test_jobs_map.js
- **since** — 2026-12-04T06:58-05:00

## Intent

Make the map globe control a rounded square matching the ~29px status strip, with SVG centered and visible on cold load.

## Hypothesis

If `#map-toggle` / `.map-toggle` width locks to 29px (matching height) with `border-radius: 7px` and cache `header-compact-3`, then computed size moves from 29×35 to ~29×29 with radius 7, SVG still sized on cold load.

Belief this fork changes (forks only): width 35 made a rectangle; square needs equal sides + larger radius.

## Metric

- **name** — map-toggle offsetWidth × offsetHeight (px); border-radius (px)
- **baseline** — 35×29, radius 4
- **target** — ~29×29 (±1), radius 6–8; SVG width/height present cold-load
- **guardrail** — strip height stays ~29; surgical Pi deploy
- **repeat** — Chrome headless on `attempts/header-compact/fixtures/globe-square.html`; curl Pi for header-compact-3

## Change

Map toggle width 35→29 (square), `align-self: center`, padding 0, `border-radius` 4→7. Inline + portal.css + jobs_map.css. Cache `header-compact-3` + `jobs-map-13`.

## Evidence

Verdict: pass. 35×29 → 29×29, radius 7px, svg 15 cold-load, stripH 29. Pi serves header-compact-3 / jobs-map-13. Hard-refresh required.

## Results (immutable)

Before (header-compact-2): 35×29, radius 4px

After:

```json
{"mapW":29,"mapH":29,"square":true,"radius":"7px","svgH":15,"stripH":29,"alignSelf":"center"}
```

```text
node dashboard/test_jobs_map.js
checks 72 bulk_ms 22
```

Pi: `GET /portal` 200 with `header=header-compact-3`, `jobs-map-13`, `border-radius:7px`, `width:29px`. Hard-refresh required.

## Addendum
