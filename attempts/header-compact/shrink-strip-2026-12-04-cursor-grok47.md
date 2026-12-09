# shrink-strip-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-strip-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/portal.css, dashboard/static/portal.html, dashboard/static/jobs_map.css, dashboard/static/portal.js, dashboard/static/index.html, dashboard/test_jobs_map.js
- **since** — 2026-12-04T06:55-05:00

## Intent

Reduce the portal Open / In Progress / Applied status strip height by ~15% while keeping the map globe aligned and readable.

## Hypothesis

If `#map-toggle` / `.map-toggle` min-height/width/svg/padding shrink ~15% (44→37, 52→44, 22→19) with matching mstat/mission-center tighten and cache `header-compact-1`, then `#mission-stats` offsetHeight moves from 44px to ~37px (−15% ±3pp) without the globe dwarfing or looking tiny vs the tabs.

Belief this fork changes (forks only): n/a — first change

## Metric

- **name** — mission-stats offsetHeight (px); map-toggle offsetHeight (px)
- **baseline** — 44 / 44
- **target** — ~37 (−15% ±3pp), map within ±4px of strip
- **guardrail** — labels readable; jobs-map globe not broken; surgical Pi deploy
- **repeat** — Chrome headless 1280×800 on after fixture; curl Pi for `header-compact-1`

## Change

Map toggle 44/52/22 → 37/44/19 (padding 6×4 → 5×3). Portal `#portal-app` mstat padding 3×8 → 2×7, `.n` 14→12, `.l` 8→7.5, mission-center pad 4→3. Cache `header=header-compact-1`, map loaders `jobs-map-11`. Also bumped `portal.js` / `index.html` loader queries so deferred CSS matches.

## Evidence

Verdict: pass. missionStatsH 44 → 37 (−15.9%). mapToggleH 37 (aligned). Guardrail: held. Pi serves header-compact-1 + jobs-map-11. Hard-refresh required.

## Results (immutable)

Before (desktop 1280×800):

```json
{"missionStatsH":44,"mapToggleH":44,"mapToggleW":52,"mstatH":44,"missionCenterH":52,"opsHeaderH":53,"mapMinHeight":"44px","mapPadding":"6px 4px","svgH":22}
```

After:

```json
{"missionStatsH":37,"mapToggleH":37,"mapToggleW":44,"mstatH":37,"missionCenterH":43,"opsHeaderH":44,"mapMinHeight":"37px","mapPadding":"5px 3px","svgH":19,"mstatPad":"2px 7px","mstatFS":{"n":"12px","l":"7.5px"},"deltaPct":15.9}
```

```text
node dashboard/test_jobs_map.js
checks 72 bulk_ms 15
```

Pi loopback: `GET /portal` 200 contains `header=header-compact-1`, `icon=jobs-map-11`, `map=jobs-map-11`, `min-height: 37px`. `portal.css` has compact mstat rules. `portal.js` loads `jobs_map.css?v=jobs-map-11`. `jobhunter-prod.service` active. Hard-refresh required.

## Addendum
