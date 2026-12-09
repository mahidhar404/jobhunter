# harden-map-edges-2026-12-04-cursor-grok47-audit-map

- **owner** — cursor:grok47-audit-map
- **status** — closed
- **parent** — measure-map-edges-2026-12-04-cursor-grok47-audit-map
- **type** — change
- **files** — dashboard/static/jobs_map.js, dashboard/static/jobs_map.css, dashboard/test_jobs_map.js, dashboard/static/portal.js, dashboard/static/portal.html, dashboard/static/index.html
- **since** — 2026-12-04T07:27-05:00

## Intent

Harden map reopen after close and phone popup width so toggle never leaves an empty marker pane and the hover card fits ~390px.

## Hypothesis

If paint short-circuit on reopen always invalidateSize+fitBounds (and force-refit when layers exist), and the hover card uses a viewport-capped width under 900px, then checklist stays ≥9/10, `node dashboard/test_jobs_map.js` exits 0 at jobs-map-17, and Pi serves jobs-map-17, without breaking never-submit.

Belief this fork changes (forks only): n/a — root measure named the reopen race + fixed 300px card as residual edges.

## Metric

- **name** — map_edge_checklist_pass_count + tests + Pi stamp
- **baseline** — measure 10/10 on jobs-map-16; tests 78; one observed empty-pane race
- **target** — checklist ≥9/10; tests exit 0; Pi serves jobs-map-17; reopen after close shows markers without manual setJobs
- **guardrail** — never submit / never CAPTCHA / never guess EEO; surgical Pi scp only; no paid geo; no PII
- **repeat** — `node dashboard/test_jobs_map.js`; Pi hard-refresh Map toggle close→open

## Change

1. `jobs_map.js`: `refreshVisible()` — invalidateSize + fitBounds + refreshClusters on same-set paint short-circuit and on openMap rAF; closeMap clears hover popup.
2. `jobs_map.css`: popup `max-width: min(300px, calc(100vw - 24px))` + phone `@media` width/height caps.
3. Cache-bust `jobs-map-16` → `jobs-map-17` (portal.js/html, index.html, tests).
4. Surgical Pi scp of those static files.

## Evidence

pass. checklist 10/10 held. `node dashboard/test_jobs_map.js` → checks 80. Pi serves jobs-map-17. Reopen close→open kept 43 markers (`lastOpenMs` 29). Guardrail held.

## Results (immutable)

```
node dashboard/test_jobs_map.js
checks 80 bulk_ms 29
EXIT:0
```

Pi after scp:
- GET assets `jobs_map.js?v=jobs-map-17` / `jobs_map.css?v=jobs-map-17`
- md5 jobs_map.js/css match Mac
- CDP toggle close→open: markers 43 → 43 (no empty pane)

## Addendum
