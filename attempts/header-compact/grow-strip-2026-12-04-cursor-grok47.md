# grow-strip-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — globe-square-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/portal.css, dashboard/static/portal.html, dashboard/static/jobs_map.css, dashboard/static/portal.js, dashboard/static/index.html, dashboard/test_jobs_map.js
- **since** — 2026-12-04T07:05-05:00

## Intent

Grow the Open / In Progress / Applied status strip ~20% from header-compact-3 (~29→~35px) while keeping the map globe a matching rounded square.

## Hypothesis

If strip/mstat/map-toggle lock to 35px square (radius ~8, svg ~18) with cache `header-compact-4`, then `#mission-stats` height moves from 29 to ~35 (+20% ±3pp) and map stays square matching that height.

Belief this fork changes (forks only): compact-3 is too small; need +20% while keeping square globe.

## Metric

- **name** — mission-stats offsetHeight (px); map WxH (px)
- **baseline** — 29; map 29×29
- **target** — ~35 (+20% ±3pp); map ~35×35 square, radius 6–8
- **guardrail** — square globe; surgical Pi deploy
- **repeat** — Chrome headless on `attempts/header-compact/fixtures/grow-strip.html`; curl Pi for header-compact-4

## Change

Strip/mstat/map 29→35; globe stays square; radius 7→8; svg 15→18; fonts `.n` 11→12, `.l` 7→8. Cache `header-compact-4` + `jobs-map-14`.

## Evidence

Verdict: pass. strip 29 → 35 (+20.7%). map 35×35 square, radius 8. Pi serves header-compact-4 / jobs-map-14. Hard-refresh required.

## Results (immutable)

Before (header-compact-3): strip 29, map 29×29, r7, svg 15

After:

```json
{"stripH":35,"mapW":35,"mapH":35,"square":true,"radius":"8px","svgH":18,"deltaPct":20.7}
```

```text
node dashboard/test_jobs_map.js
checks 72 bulk_ms 19
```

Pi: `GET /portal` 200 with `header=header-compact-4`, `jobs-map-14`, `height:35px`, `border-radius:8px`. Hard-refresh required.

## Addendum
