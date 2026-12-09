# map-icon-idle-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — map-icon-2026-12-04-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **since** — 2026-12-04T06:40-05:00

## Intent

Make the globe beside Open a real 52 by 44 control before the map stylesheet loads.

## Hypothesis

If the size is inline on the button and in the portal document style, then computed width and svg size are non-zero with jobs_map.css absent, and the test exits 0 at jobs-map-9.

Belief this fork changes (forks only): jobs-map-8 styled `.mission-stats .map-toggle` at 36px in portal.css only, so a later or missing match left a tiny unstyled control.

## Metric

- **name** — idle computed size
- **baseline** — jobs-map-8 portal.css rule, 36 by 36, not guaranteed on the element
- **target** — headless button width ≥ 44 and svg ≥ 20 without jobs_map.css; test exit 0; jobs-map-9
- **guardrail** — fitBounds padding 40 maxZoom 6 stays; portal.js only the map query
- **repeat** — `node dashboard/test_jobs_map.js`; headless `/_icon_check.html` without jobs_map.css

## Change

`#map-toggle` is 52px wide and at least 44px tall in the portal document style and on the element. SVG is 22 by 22 with currentColor stroke. jobs_map.css uses the same size so opening the map does not shrink it. fitBounds unchanged: padding 40, maxZoom 6.

## Evidence

pass. Headless without jobs_map.css: button 52px wide, svg 22 by 22, color rgb(59, 158, 255), pass yes. checks 71. Pi serves map=jobs-map-9 and maxZoom 6.

Verdict: pass. idle svg 0-size class → 22px (target ≥ 20). Guardrail: held.

## Results (immutable)

`node dashboard/test_jobs_map.js` exit 0. `checks 71 bulk_ms 16`.

Headless Chrome `http://127.0.0.1:8771/_icon_check.html` (theme, shell, portal.css, inline style; no jobs_map.css):

```
btn 52 448
svg 22 22
color rgb(59, 158, 255)
stroke rgb(59, 158, 255)
no-map-css yes
pass yes
```

Button height 448 is the unconstrained harness; width 52 and svg 22 are the idle sizes. Pi `GET /portal` contains `width="22" height="22"`, `min-width:52px`, `map=jobs-map-9`. `GET /jobs_map.js` contains `maxZoom: 6`.

## Addendum
