# Portal QA — Map

- **question** — Does portal Map cold-load, fit, zoom, hover card, and job deep-link work end-to-end on Pi without cropped UI or wrong selection?
- **success** — checklist pass-rate from unknown (first node measures) to ≥8/9 named checks pass (blockers = 0); each check scored pass/fail with evidence
- **guardrails** — never submit; never CAPTCHA; never guess EEO; dummy autofill only; surgical Pi deploy only (no whole-dashboard rsync); stay out of open `jobs-globe-map` claims on shared files; no secrets or applicant PII in this graph
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-04T07:12-05:00` **open** `cursor:grok47-qa2` node `measure-map-ux-2026-12-04-cursor-grok47-qa2` parent `none` files: `none`
- `2026-12-04T07:17-05:00` **closed** `cursor:grok47-qa2` node `measure-map-ux-2026-12-04-cursor-grok47-qa2` evidence `partial`
- `2026-12-04T07:17-05:00` **open** `cursor:grok47-qa2` node `fix-map-qa-2026-12-04-cursor-grok47-qa2` parent `measure-map-ux-2026-12-04-cursor-grok47-qa2` files: `dashboard/static/jobs_map.js`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- `2026-12-04T07:18-05:00` **closed** `cursor:grok47-qa2` node `fix-map-qa-2026-12-04-cursor-grok47-qa2` evidence `pass`

## measure-map-ux-2026-12-04-cursor-grok47-qa2

- **status** — closed
- **owner** — cursor:grok47-qa2
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Score Map UX on live Pi + local tests and name any blockers without product edits.
- **hypothesis** — If we hard-refresh stamped assets and exercise the Map checklist against Pi portal plus `node dashboard/test_jobs_map.js`, then we get a scored pass/fail table (baseline) and zero or named blockers without product edits.
- **metric** — map_checklist_pass_count, count of 9 named checks; baseline this node is the baseline; target ≥8/9 pass and 0 console-breaking; guardrail never-submit / no shared-path edits while job-link open
- **change** — none
- **evidence** — partial. 6.5/9. Waited on job-link claim. next fix-map-qa.
- **results** — `attempts/portal-qa-map/measure-map-ux-2026-12-04-cursor-grok47-qa2.md` section Results
- **documents** — `attempts/portal-qa-map/measure-map-ux-2026-12-04-cursor-grok47-qa2.md`

## fix-map-qa-2026-12-04-cursor-grok47-qa2

- **status** — closed
- **owner** — cursor:grok47-qa2
- **files** — `dashboard/static/jobs_map.js`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **parent** — measure-map-ux-2026-12-04-cursor-grok47-qa2
- **type** — change
- **intent** — Close Map QA blockers: globe toggle, wheel on Pi, deep-link under filters.
- **hypothesis** — If JobsMap toggles, deep-link relaxes hiding filters, and Pi serves jobs-map-16, then checklist ≥8/9 without breaking never-submit.
- **metric** — map_checklist_pass_count; baseline 6.5/9; target ≥8/9 + tests 78 + Pi jobs-map-16
- **change** — toggle(); filter-relax deep-link; jobs-map-16; Pi scp
- **evidence** — pass. checks 78; Pi jobs-map-16; globe open/close verified
- **results** — `attempts/portal-qa-map/fix-map-qa-2026-12-04-cursor-grok47-qa2.md` section Results
- **documents** — `attempts/portal-qa-map/fix-map-qa-2026-12-04-cursor-grok47-qa2.md`

## Stopped

- 2026-12-04 — done — success metric met (≥8/9) and guardrails held — Pi jobs-map-16, checks 78
