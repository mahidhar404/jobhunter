# measure-map-edges-2026-12-04-cursor-grok47-audit-map

- **owner** — cursor:grok47-audit-map
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T07:25-05:00

## Intent

Score Map + phone-width edges on the named checklist and name blockers without product edits.

## Hypothesis

If we run `node dashboard/test_jobs_map.js`, inspect local map assets, and hard-refresh Pi `/portal` (desktop + ~390px), then we get a scored pass/fail table (baseline) and zero or named blockers without product edits.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — map_edge_checklist_pass_count
- **baseline** — this node is the baseline
- **target** — ≥9/10 named checks pass and 0 console-breaking errors
- **guardrail** — never submit / never CAPTCHA / never guess EEO / dummy autofill only; no product file edits in this measure node; no PII in evidence
- **repeat** — `node dashboard/test_jobs_map.js`; hard-refresh Pi portal Map checks below at desktop and width≈390

## Change

none

## Evidence

pass. map_edge_checklist_pass_count 10/10. Guardrail held. next: harden reopen + phone popup (observed one empty-map race after toggle; popup fixed 300px on narrow).

## Results (immutable)

Coordination: no open `jobs_map*` claims (`jobs-globe-map` + `portal-qa-map` closed). Pi md5 matched Mac jobs_map.js/css; `/portal` serves `jobs-map-16`. Stale Dec-1 `portal-parity` thorough-fix still open on portal.html/js (evidence pending) — measure stayed read-only.

`node dashboard/test_jobs_map.js` → checks 78 EXIT 0.

Live Pi (authenticated tab + isolated deep-link tab; Emulation 390×844):

| # | Check | Verdict | Evidence |
|---|-------|---------|----------|
| 1 | Cold globe rounded square | pass | `#map-toggle` 35×35, `border-radius:8px`, css not linked until Map click |
| 2 | fitBounds to clusters | pass | 38–43 clusters; leaflet proxy scale≈2.83 (overview), not stuck at world zoom-only |
| 3 | Pinch/wheel sensitivity | pass | Pi `jobs_map.js?v=jobs-map-16` has `wheelPxPerZoomLevel:32`, `zoomDelta:1`, pinch `gain=2` |
| 4 | Hover card no crop | pass | popup `cropped:false`, wrapper overflow visible, bg `rgb(0,0,0)` |
| 5 | Hover tag colors | pass | `.tag.yoe` yellow, `.tag.salary` orange, `.tag.apply-direct` green, `.tag.source` blue |
| 6 | Load more | pass | big cluster 1712: 8 → 16 after Load more |
| 7 | Location 2-line clamp | pass | `.jobs-map-card-meta` `-webkit-line-clamp: 2` |
| 8 | Job deep-link Open+detail | pass | isolated tab `?job=deloitte-ai-developer-data-engineer-iii` → selected, title “AI Developer - Data Engineer III”, row present |
| 9 | Filters stay + no unlocated status | pass | filters `open` after map mousemove, toolbar z-index 80; no “on the map” / unlocated status nodes |
| 10 | Phone width ~390 | pass | vw=390, doc scrollWidth=390, no overflow-x; map panel 390; popup width 303 fits |

Observed edge (not scored fail): one rapid toggle left marker pane empty while `lastOpenMs≈11` (paint short-circuit without invalidate after `display:none`). Second toggle kept markers. Harden reopen path.

## Addendum
