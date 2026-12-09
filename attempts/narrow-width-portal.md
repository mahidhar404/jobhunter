# Narrow-width portal

- **question** — Which portal chrome (list, search bar, Filters drawer, map, detail) overlaps or overflows at ~390px after findbar + density + map landed, and can CSS alone make those five surfaces usable without broken overlap?
- **success** — overlap/overflow defect count at 390×844 from baseline (measured) to 0 across list, findbar, Filters drawer, map, and detail; keep `list-density-1` and `jobs-map-3` cache tokens and their behaviors
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. CSS-focused. Do not rewrite filter control JS (`filter_drawer.js` owned by peer / prior filter-controls). Do not rival slider redesign. Do not break dense list rows or map full-bleed / no world wrap. No whole-dashboard rsync. No secrets / real PII.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-04T00:14-05:00` **open** `cursor:grok47` node `measure-390-2026-12-04-cursor-grok47` parent `none` files: `none`
- `2026-12-04T00:16-05:00` **closed** `cursor:grok47` node `measure-390-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T00:16-05:00` **open** `cursor:grok47` node `css-phone-2026-12-04-cursor-grok47` parent `measure-390-2026-12-04-cursor-grok47` files: `dashboard/static/portal.css`, `dashboard/static/list_search.css`, `dashboard/static/filter_drawer.css`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.html`
- `2026-12-04T00:17-05:00` **closed** `cursor:grok47` node `css-phone-2026-12-04-cursor-grok47` evidence `pass`

## measure-390-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Count broken overlap/overflow surfaces at 390px with findbar + density + map CSS applied, and name the bottleneck.
- **hypothesis** — Measuring a 390×844 fixture that mirrors post-findbar DOM will show multiple overlapping or overflowing surfaces, with the empty filt/search grid row vs `#jh-findbar` as the main bottleneck.
- **metric** — defect surfaces count (list, findbar, drawer, map, detail); baseline this node; target named count + bottleneck; guardrail read-only product files
- **change** — none
- **evidence** — pass. defectCount 5. Bottleneck: leftover filt toolbar column + Filters drawer fixed to window past 390 shell.
- **results** — `attempts/narrow-width-portal/measure-390-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/narrow-width-portal/measure-390-2026-12-04-cursor-grok47.md`, `attempts/narrow-width-portal/fixtures/measure-390.html`

## css-phone-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.css`, `dashboard/static/list_search.css`, `dashboard/static/filter_drawer.css`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.html`, `dashboard/static/filters_snapshot.js`
- **parent** — measure-390-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Make list, search, Filters drawer, map, and detail usable at ~390px without broken overlap (CSS only).
- **hypothesis** — If phone CSS collapses leftover filt/search grid around `#jh-findbar`, constrains the Filters drawer/sliders to the phone width, stacks skill labels, and keeps map under the findbar, then defectCount moves from 5 to 0 without editing filter_drawer.js and without dropping list-density-1 / jobs-map-3.
- **metric** — defectCount; baseline 5; target 0; guardrail density + map cache tokens and no filter JS rewrite
- **change** — Phone CSS for findbar grid, drawer bottom sheet, skill stack, map bar; portal.css `narrow=narrow-width-1`; filter CSS stamp `filter-drawer-2`
- **evidence** — pass. defectCount 5 → 0. Pi `/portal` serves `narrow-width-1` + `list-density-1` + `jobs-map-3`.
- **results** — `attempts/narrow-width-portal/css-phone-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/narrow-width-portal/css-phone-2026-12-04-cursor-grok47.md`

## Stopped

- 2026-12-04 — done — success metric met (defectCount 0) and guardrails held — list-density-1 + jobs-map-3 kept; filter_drawer.js untouched
