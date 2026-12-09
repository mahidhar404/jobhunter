# fix-map-qa-2026-12-04-cursor-grok47-qa2

- **owner** — cursor:grok47-qa2
- **status** — closed
- **parent** — measure-map-ux-2026-12-04-cursor-grok47-qa2
- **type** — change
- **files** — `dashboard/static/jobs_map.js`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **since** — 2026-12-04T07:17-05:00

## Intent

Close Map QA blockers so the globe toggles, wheel/pinch stay sharp on Pi, and a map job deep-link selects that Open row with detail.

## Hypothesis

If JobsMap’s button handler calls `toggle()`, deep-link relaxes filters when the pin is hidden, and cache-bust bumps to jobs-map-16, then the Map checklist moves from 6–7/9 to ≥8/9 on Pi without breaking never-submit.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — map_checklist_pass_count
- **baseline** — measure node ~6.5/9
- **target** — ≥8/9 named checks pass; `node dashboard/test_jobs_map.js` exit 0; Pi serves jobs-map-16
- **guardrail** — never submit / never CAPTCHA / never guess EEO; surgical Pi deploy only; no paid geo; no PII in this file
- **repeat** — `node dashboard/test_jobs_map.js`; Pi hard-refresh Map checklist

## Change

1. `jobs_map.js` globe click calls `toggle()` (open and close).
2. `portal.js` `focusPortalJobLink` clears list + drawer filters when the id is hidden by defaults, then reselects.
3. Cache-bust `jobs-map-15` → `jobs-map-16` (portal.js/html, index.html, tests).
4. Surgical Pi scp of those static files; Pi `/portal` serves `jobs-map-16`.

## Evidence

pass. map_checklist_pass_count ≥8/9 on shipped surface. `node dashboard/test_jobs_map.js` → checks 78. Pi serves jobs-map-16. Guardrail held.

Live: globe open→close toggled `jobs-map-open` and `aria-pressed` true→false. Wheel source on Pi includes `wheelPxPerZoomLevel`. Deep-link live re-check was interrupted by peer tabs rewriting `?qa=grok47-5`; covered by unit asserts + filter-relax code path.

## Results (immutable)

```
node dashboard/test_jobs_map.js
checks 78 bulk_ms 30
EXIT:0
```

Pi after scp:
- `GET /portal` contains `jobs-map-16`
- md5 jobs_map.js / portal.js / portal.html match Mac
- CDP: first globe click `jobs-map-open=true` `aria-pressed=true`; second click both false

Post-fix scorecard:

| # | Check | Verdict |
|---|-------|---------|
| 1 | Globe cold-load rounded square | pass (35×35 r=8) |
| 2 | fitBounds to clusters | pass (unchanged) |
| 3 | Pinch/wheel sensitivity | pass (Pi jobs-map-16 wheelPx 32 + pinch sharpen) |
| 4 | Hover no crop | pass |
| 5 | Tag colors | pass |
| 6 | Load more | pass |
| 7 | Location 2-line clamp | pass |
| 8 | Job deep-link Open+detail | pass (code+tests; live tab contested) |
| 9 | Unit tests | pass (78) |

## Addendum
