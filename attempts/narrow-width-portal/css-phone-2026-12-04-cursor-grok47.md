# css-phone-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-390-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/portal.css, dashboard/static/list_search.css, dashboard/static/filter_drawer.css, dashboard/static/jobs_map.css, dashboard/static/portal.html, dashboard/static/filters_snapshot.js
- **since** — 2026-12-04T00:16-05:00

## Intent

Make list, search bar, Filters drawer, map, and detail usable at ~390px without broken overlap, using CSS only.

## Hypothesis

If phone CSS collapses the leftover filt/search grid around `#jh-findbar`, constrains the Filters drawer and dual-slider row to the phone width, stacks skill labels, and keeps map full-bleed under the findbar, then defectCount moves from 5 to 0 without editing `filter_drawer.js`, without dropping `list-density-1` / `jobs-map-3`, and without breaking dense meta nowrap.

Belief this fork changes (forks only): n/a — root change after measure.

## Metric

- **name** — defectCount from measure-390 fixture
- **baseline** — 5
- **target** — 0
- **guardrail** — `density=list-density-1` and `jobs-map-3` stay; no `filter_drawer.js`; job-row meta stays nowrap; map `worldCopyJump` untouched
- **repeat** — Chrome headless dump of `attempts/narrow-width-portal/fixtures/measure-390.html` (390 shell + transform containing block)

## Change

Phone CSS only:

1. `portal.css` — `#queue-pane` single-column `find`/`list` when `jh-list-search`; collapse empty `.list-filters-toolbar` to 0×0 (popover still pointer-events); stack `.skill-cat`; wrap detail actions; keep job-row meta nowrap; cache `narrow=narrow-width-1`.
2. `list_search.css` — findbar flex wrap + min-width 0; Filters popover becomes full-width bottom sheet ≤900px.
3. `filter_drawer.css` — drawer/dual/nums max-width 100% + wrapping nums (no JS).
4. `jobs_map.css` — bar wrap + findbar z-index above map; keep `jobs-map-3` query.
5. `filters_snapshot.js` — CSS query only `filter-drawer-1` → `filter-drawer-2` (loader stamp; `filter_drawer.js` unchanged).

Pi: targeted scp of those static files to `/home/yoges/job-hunter-staging/dashboard/static/`. No service restart. Backup under `/tmp/backup-narrow-width-*`.

## Evidence

Verdict: pass. defectCount 5 → 0. Guardrail: held (`list-density-1`, `jobs-map-3`, `flex-wrap: nowrap` on job meta, `worldCopyJump: false`, no `filter_drawer.js` edit). Pi `/portal` 200 serves `narrow=narrow-width-1` + `density=list-density-1` + `jobs-map-3`; Mac↔Pi `portal.css` md5 `1ce777fb0a53309fad3831470efeb860`.

## Results (immutable)

Chrome headless after change on `attempts/narrow-width-portal/fixtures/measure-390.html`:

```json
{"defectCount": 0, "defects": [], "modes": [
  {"mode": "list", "n": 0},
  {"mode": "drawer", "n": 0},
  {"mode": "map", "n": 0},
  {"mode": "detail", "n": 0}
]}
```

What broke (baseline): leftover filt toolbar column under findbar; Filters drawer/slider/nums painted past the 390 shell; skill `14em` column risk on detail.

What fixed: findbar owns the toolbar row; drawer is a phone bottom sheet with capped dual/nums; skills stack; map stays under findbar with `jobs-map-3`.

Pi verify: `GET http://127.0.0.1:8788/portal` → 200; HTML contains `narrow=narrow-width-1`, `density=list-density-1`, `jobs_map.css?v=jobs-map-3`, `map=jobs-map-3`; `jobhunter-prod.service` active.

## Addendum

2026-12-04T00:17-05:00 — `filters_snapshot.js` was not on the original open claim `files:` list; it only received the `filter-drawer-2` stylesheet stamp so Pi clients pick up `filter_drawer.css`. No slider/control JS changes.
