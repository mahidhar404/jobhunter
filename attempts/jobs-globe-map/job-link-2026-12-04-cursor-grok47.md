# job-link-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — fit-overview-2026-12-04-cursor-grok47
- **type** — change
- **files** — `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **since** — 2026-12-04T07:06-05:00

## Intent

A map hover job opens the Open list with that job selected and its description loaded, and long locations stay on two lines.

## Hypothesis

If `/portal?job=` waits for the full catalog when the id is missing from the first page, then the detail pane shows that job, and a 2-line clamp keeps the location subtitle from filling the card.

Belief this fork changes: n/a — root.

## Metric

- **name** — job-link retry plus location line-clamp
- **baseline** — `focusPortalJobLink` returns when `catalogJob` misses; location subtitle is unclamped
- **target** — `node dashboard/test_jobs_map.js` passes with jobs-map-15, line-clamp 2, and a catalog retry
- **guardrail** — never submit, never CAPTCHA, never guess EEO. Surgical portal.js edit. Rounded map button stays. No PII in this file.
- **repeat** — `node dashboard/test_jobs_map.js`

## Change

Hover links stay `/portal?job=<id>`. Boot loads the full catalog when that id is missing from the first page, selects it on the Open queue, and loads the description. Location subtitles use a 2-line clamp.

## Evidence

pass. `node dashboard/test_jobs_map.js` → checks 74. Guardrail held.

## Results

`focusPortalJobLink` returned immediately when `catalogJob` missed, which is the usual case: boot paints 80 Open rows and the hovered job is elsewhere in the catalog. It now calls `fetchCatalog()` once and selects the id when it arrives (12s empty state if it never does). URL shape is `/portal?job=<id>`. `view=map` is removed so the new tab stays on the list.

Map card `.jobs-map-card-meta` and the drawer meta clamp to 2 lines with the full text in `title`. The Open list adds a `.loc` line only when the location is longer than 80 characters, also clamped to 2 lines. The detail header location uses the same clamp.

## Addendum

2026-12-04T07:16-05:00 — Pinch and load were added on this same open node before deploy. `zoomSnap` stays 0.1 so fitBounds framing is unchanged. `zoomDelta` 0.5 → 1, `wheelPxPerZoomLevel` 60 → 32, pinch scale gain 2, `touchZoom: true`. Unchanged job sets skip marker rebuild (`lastPaintKey`). Headless 2000-pin add: listeners+chunkDelay 20 = 44ms, no per-pin listeners+chunkDelay 0 = 40ms. Same-set hash = 0.80ms. A 120px wheel step moves 1.264 zoom levels at 60px/level and 2.093 at 32px/level. `node dashboard/test_jobs_map.js` → checks 76. The first bench command failed because it ran inside `dashboard/` and looked for `dashboard/static` again (exit 1). Rerun from the repo root passed.
