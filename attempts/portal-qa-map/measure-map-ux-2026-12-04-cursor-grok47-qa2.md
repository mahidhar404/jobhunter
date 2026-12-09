# measure-map-ux-2026-12-04-cursor-grok47-qa2

- **owner** — cursor:grok47-qa2
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T07:12-05:00

## Intent

Score portal Map UX on the named checklist (cold-load globe, fitBounds, pinch/wheel, hover card, job deep-link) and name blockers without editing product files while jobs-globe-map job-link is open.

## Hypothesis

If we run `node dashboard/test_jobs_map.js`, inspect local map assets, and hard-refresh Pi `/portal`, then we get a scored pass/fail table (baseline) and zero or named blockers without product edits.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — map_checklist_pass_count
- **baseline** — this node is the baseline
- **target** — ≥8/9 named checks pass and 0 console-breaking errors
- **guardrail** — never submit / never CAPTCHA / never guess EEO / dummy autofill only; no product file edits while `job-link-2026-12-04-cursor-grok47` holds jobs_map/portal paths; no PII in evidence
- **repeat** — `node dashboard/test_jobs_map.js`; hard-refresh Pi portal Map checks below

## Change

none

## Evidence

partial. map_checklist_pass_count 6.5/9 → below target ≥8/9. Guardrail held (no product edits while job-link open). next: `fix-map-qa-2026-12-04-cursor-grok47-qa2`.

passed: globe cold-load square; fitBounds clusters; hover no crop; tag colors; Load more; location clamp.
failed/partial: Pi wheel/pinch undeployed at measure time; globe click only opened (no close); deep-link detail once then flaky under shared-tab contention / filter hide.
console: one `insertBefore` NotFoundError during map tool load (non-breaking).

## Results (immutable)

Checklist (Pi `jobs-map-15` at measure start; `node dashboard/test_jobs_map.js` → checks 74 then 76 as peer landed wheel on Mac):

| # | Check | Verdict | Evidence |
|---|-------|---------|----------|
| 1 | Globe cold-load rounded square | pass | `#map-toggle` 35×35, `border-radius:8px`, `jobsMapCss:false` before Map click |
| 2 | fitBounds to clusters | pass | Map open showed US/India/world clusters; code `fitBounds(..., maxZoom: 10)` |
| 3 | Pinch/wheel sensitivity | fail (Pi) | Pi `zoomDelta:0.5` only; Mac had `wheelPxPerZoomLevel:32` + pinch gain not yet on Pi |
| 4 | Hover card no crop | pass | Popup `cropped:false`, overflow visible, bg `rgb(0,0,0)` opacity 1 |
| 5 | Hover tag colors | pass | `.tag.apply-direct` green; `.tag.source` blue |
| 6 | Load more | pass | 8 → 14 jobs; then “That’s all” |
| 7 | Location 2-line clamp | pass | `-webkit-line-clamp: 2` computed on `.jobs-map-card-meta` |
| 8 | Click job → Open list + detail | partial | First deep-link showed Stripe Sales Manager detail; list row highlight not confirmed; later runs contested by other QA tabs rewriting URL |
| 9 | Unit / console | partial | tests exit 0; one insertBefore during map load |

Coordination: `f1de5123`/hover-fit already closed. Waited on open `job-link-2026-12-04-cursor-grok47` (files include jobs_map/portal); measure stayed read-only until that claim closed at 07:16.

## Addendum

2026-12-04T07:16 — job-link closed; Pi jobs_map.md5 matched Mac with wheelPx; forked to fix node.
