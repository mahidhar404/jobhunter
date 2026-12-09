# shrink-strip-2-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — shrink-strip-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/portal.css, dashboard/static/portal.html, dashboard/static/jobs_map.css, dashboard/static/portal.js, dashboard/static/index.html, dashboard/test_jobs_map.js
- **since** — 2026-12-04T06:56-05:00

## Intent

Cut the portal Open / In Progress / Applied status strip another ~20% from header-compact-1 (37px → ~29–30px) and keep the map globe matched.

## Hypothesis

If map-toggle min-height/width/svg/padding shrink another ~20% (37→29, 44→35, 19→15) with mstat height lock and cache `header-compact-2`, then `#mission-stats` offsetHeight moves from 37px to ~29–30px without unreadable labels or a mismatched globe.

Belief this fork changes (forks only): header-compact-1 (37px) is still taller than desired; one more 20% step is enough.

## Metric

- **name** — mission-stats offsetHeight (px); map-toggle offsetHeight (px)
- **baseline** — 37 / 37 (header-compact-1)
- **target** — ~29–30 (−20% ±3pp); map within ±4px of strip
- **guardrail** — labels readable; surgical Pi deploy
- **repeat** — Chrome headless 1280×800 on `attempts/header-compact/fixtures/strip-after-2.html`; curl Pi for `header-compact-2`

## Change

Map toggle 37/44/19 → 29/35/15 (pad 5×3 → 3×2). `#portal-app .mission-stats` + `.mstat` locked to 29px; fonts `.n` 12→11, `.l` 7.5→7. Cache `header-compact-2` + `jobs-map-12`.

## Evidence

Verdict: pass. missionStatsH 37 → 29 (−21.6%). mapToggleH 29 (aligned). Guardrail: held. Pi serves header-compact-2 + jobs-map-12. Hard-refresh required.

## Results (immutable)

Before (header-compact-1, desktop 1280×800):

```json
{"missionStatsH":37,"mapToggleH":37,"mapToggleW":44,"svgH":19}
```

After (header-compact-2):

```json
{"missionStatsH":29,"mapToggleH":29,"mapToggleW":35,"mstatH":29,"mapMinHeight":"29px","mapPadding":"3px 2px","svgH":15,"mstatPad":"0px 6px","mstatFS":{"n":"11px","l":"7px"},"deltaPct":21.6}
```

```text
node dashboard/test_jobs_map.js
checks 72 bulk_ms 16
```

Pi loopback: `GET /portal` 200 contains `header=header-compact-2`, `icon=jobs-map-12`, `map=jobs-map-12`, `min-height: 29px` / `height: 29px`. `portal.js` loads `jobs_map.css?v=jobs-map-12`. `jobhunter-prod.service` active. Hard-refresh required.

## Addendum
