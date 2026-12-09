# hover-card-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — scaffold-map-2026-12-03-cursor-grok47
- **type** — change
- **files** — `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **since** — 2026-12-04T00:05-05:00

## Intent

Make a cluster hover a readable card of jobs, and open the clicked job in a new portal tab.

## Hypothesis

If the hover is an interactive card of real links and the portal reads `?job=`, then `node dashboard/test_jobs_map.js` still exits 0 and asserts `target="_blank"` plus `/portal?job=` without a paid geo host.

Belief this fork changes (forks only): n/a — the scaffold hover was a three-title tooltip with a dead ellipsis, and a click did not open a new tab.

## Metric

- **name** — map hover and deep-link checks inside `node dashboard/test_jobs_map.js`
- **baseline** — hover copies at most 3 titles and ends in `…`; no `/portal?job=` link
- **target** — the test exits 0 and includes the new-tab and card assertions
- **guardrail** — no paid geo host; never submit
- **repeat** — `node dashboard/test_jobs_map.js`

## Change

Hover is a themed card of real links (title, company, location, remote/pay chips, scroll, “+N more”). A job link is `/portal?job=<id>` with `target="_blank"`. Cluster click zooms or spiderfies a small tight group. Leaflet panes are trapped at z-index 0 so Filters and the account menu paint above the map. The queue pane is `inset: 0` for a full-bleed map. `worldCopyJump: false`, `noWrap: true`, and `maxBounds` stop a repeating Earth.

## Evidence

pass. `node dashboard/test_jobs_map.js` 46-style scaffold checks plus the new layout assertions → `checks 54`. Guardrail: no cartocdn, never submit.

Verdict: pass. checks include worldCopyJump false, noWrap, `/portal?job=`, target=_blank, inset 0, leaflet z-index trap (target test exit 0). Guardrail: held.

## Results (immutable)

`node dashboard/test_jobs_map.js` exit 0. Output: `checks 54 bulk_ms 22`.

Pi loopback after targeted rsync of `jobs_map.js`, `jobs_map.css`, `portal.js`, `portal.html` (index.html query only): `jobs-map-3` on `GET /portal`, `worldCopyJump: false` in `GET /jobs_map.js?v=jobs-map-3`. Disk flags: wrap, card, bleed, html, job query all true. No service restart (static only). No whole-dashboard rsync.

## Addendum
