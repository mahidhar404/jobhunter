# measure-waste-2026-12-04-cursor-grok47-audit-eff

- **owner** — cursor:grok47-audit-eff
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T12:26:00Z

## Intent

Quantify residual portal waste so safe cuts have a before number.

## Hypothesis

If we statically + microbench portal.js / filter_drawer.js for double catalog flight, ungated harvestSkills, refreshRegion-every-render, dead posted-filter, JD-load full list render, and syncAll callers, then the ranked safe-cut list is actionable without shipping yet.

Belief this fork changes (forks only): n/a — root measure.

## Metric

- **name** — waste_baseline
- **baseline** — this node is the baseline
- **target** — documented multi-metric report with ranked safe cuts
- **guardrail** — change=none; no deploy; blaze-2/4 stamps untouched this node
- **repeat** — static rg on `dashboard/static/portal.js` + `filter_drawer.js` + synthetic 8k microbench

## Change

none

## Evidence

pass. waste_baseline documented below. change=none. Guardrail held.

## Results (immutable)

Measured 2026-12-04T12:26Z on Mac checkout (Pi live already `speed=blaze-4`, markers blaze-1..4). Synthetic N=8000.

### Ranked waste (before)

| # | Waste | Before | Safe cut? |
|---|-------|--------|-----------|
| 1 | Double catalog flight | `fetchCatalog` callable from idle prefetch + filter/search/map `ensureFullCatalog` + live stamp path with **no shared in-flight promise** (`catalogFlight` absent) | yes — share flight + clear idle timer on ensure |
| 2 | Skills walk on every noteCatalog | filter_drawer wraps `noteCatalog` and always `harvestSkills(jobs)` **before** list_search key short-circuit; ~**2.35 ms**/8k walk | yes — gate harvest on same length:first:last key |
| 3 | Large reflow after JD load | `loadDescription` → `render({ preserveDetail: false })` rebuilds full list DOM to rebind Champion | yes — `renderDetail(job)` only |
| 4 | Region options O(n) every render | `refreshRegionFilterOptions(state.catalog)` every non-virt render; ~**0.59 ms**/8k even when HTML unchanged | yes — call only when catalogRev:length changes |
| 5 | Dead listener | `onFilterNeedsCatalog` binds `"posted-filter"` but HTML id is `date-filter` | yes — fix id |
| 6 | portalWorkMode ×2 / row | `jobRowHtml` calls `portalWorkMode(job)` twice | yes — one local |
| 7 | syncAll storms | **already cut**: boot/sign-in use page-first + state refresh; `syncAll` only `#portal-refresh`; live path uses stamp first (`LIVE_SYNC_MS=60000`) | reject / no change |
| 8 | extractSkillGroups on every list row | **absent** — skills only in detail via `skillsSectionHtml`; lexicon extract is JD-on-click | reject / no change |
| 9 | Console errors from missing auth/list ids | required ids present (`tab-signin`, `job-list`, `dossier`, …) | none found this pass |
| 10 | blaze-2 speed query | HTML has comment `blaze-2` + `speed=blaze-4` but not `speed=blaze-2` (unified test still asserts speed=blaze-2) | restore retain marker when bumping |

### Microbench (8k synthetic, 20-pass mean)

- harvestSkills full walk: **2.345 ms**
- region count walk: **0.593 ms**
- ungated 5 filter base rebuilds: **11.72 ms** harvest vs gated once **2.34 ms**

### Already held (do not regress)

- Boot does **not** call `syncAll(false)` (blaze page-first)
- `scheduleExtrasIdle` / `scheduleCatalogIdlePrefetch` present
- Pi `/portal` serves `v=blaze-4` `speed=blaze-4` with blaze-1..4 markers

## Addendum
