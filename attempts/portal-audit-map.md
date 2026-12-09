# Portal audit — Map + mobile edges

- **question** — Do Map cold-load, fitBounds, pinch/wheel, hover card, job deep-link, Filters-on-map, no unlocated status, and phone-width edges all pass on Pi, and what remains to fix?
- **success** — map_edge_checklist_pass_count from unknown (first node measures) to ≥9/10 named checks pass with 0 blockers; Pi serves current jobs-map stamp when a product fix ships
- **guardrails** — never submit; never CAPTCHA; never guess EEO; dummy autofill only; surgical Pi deploy only (no whole-dashboard rsync); stay out of open jobs_map claims; no secrets or applicant PII in this graph
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-04T07:25-05:00` **open** `cursor:grok47-audit-map` node `measure-map-edges-2026-12-04-cursor-grok47-audit-map` parent `none` files: `none`
- `2026-12-04T07:27-05:00` **closed** `cursor:grok47-audit-map` node `measure-map-edges-2026-12-04-cursor-grok47-audit-map` evidence `pass`
- `2026-12-04T07:27-05:00` **open** `cursor:grok47-audit-map` node `harden-map-edges-2026-12-04-cursor-grok47-audit-map` parent `measure-map-edges-2026-12-04-cursor-grok47-audit-map` files: `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/test_jobs_map.js`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`
- `2026-12-04T07:28-05:00` **closed** `cursor:grok47-audit-map` node `harden-map-edges-2026-12-04-cursor-grok47-audit-map` evidence `pass`

## measure-map-edges-2026-12-04-cursor-grok47-audit-map

- **status** — closed
- **owner** — cursor:grok47-audit-map
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Score Map + phone-width edges on live Pi and local tests; name blockers without product edits.
- **hypothesis** — If we run `node dashboard/test_jobs_map.js`, inspect map assets, and hard-refresh Pi `/portal` (desktop + ~390px), then we get a scored pass/fail table (baseline) and zero or named blockers without product edits.
- **metric** — map_edge_checklist_pass_count, count of 10 named checks; baseline this node is the baseline; target ≥9/10 pass and 0 console-breaking; guardrail never-submit / read-only while measuring
- **change** — none
- **evidence** — pass. 10/10. next harden-map-edges
- **results** — `attempts/portal-audit-map/measure-map-edges-2026-12-04-cursor-grok47-audit-map.md` section Results
- **documents** — `attempts/portal-audit-map/measure-map-edges-2026-12-04-cursor-grok47-audit-map.md`

## harden-map-edges-2026-12-04-cursor-grok47-audit-map

- **status** — closed
- **owner** — cursor:grok47-audit-map
- **files** — `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/test_jobs_map.js`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`
- **parent** — measure-map-edges-2026-12-04-cursor-grok47-audit-map
- **type** — change
- **intent** — Harden map reopen after close and phone popup width.
- **hypothesis** — If paint short-circuit on reopen always invalidateSize+fitBounds, and the hover card caps width under 900px, then checklist stays ≥9/10 and Pi serves jobs-map-17 without breaking never-submit.
- **metric** — map_edge_checklist_pass_count + tests + Pi stamp; baseline 10/10 on jobs-map-16 / checks 78; target ≥9/10 + tests 0 + jobs-map-17; guardrail surgical deploy / no paid geo
- **change** — refreshVisible on reopen; phone popup vw cap; jobs-map-17; Pi scp
- **evidence** — pass. checks 80; Pi jobs-map-17; reopen markers 43→43
- **results** — `attempts/portal-audit-map/harden-map-edges-2026-12-04-cursor-grok47-audit-map.md` section Results
- **documents** — `attempts/portal-audit-map/harden-map-edges-2026-12-04-cursor-grok47-audit-map.md`

## Stopped

- 2026-12-04 — done — success metric met (≥9/10) and guardrails held — Pi jobs-map-17, checks 80

