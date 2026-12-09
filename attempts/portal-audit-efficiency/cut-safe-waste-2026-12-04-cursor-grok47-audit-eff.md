# cut-safe-waste-2026-12-04-cursor-grok47-audit-eff

- **owner** — cursor:grok47-audit-eff
- **status** — closed
- **parent** — measure-waste-2026-12-04-cursor-grok47-audit-eff
- **type** — change
- **files** — dashboard/static/portal.js, dashboard/static/portal.html, dashboard/static/filter_drawer.js, dashboard/static/filters_snapshot.js, dashboard/test_portal_unified.py, dashboard/test_filter_drawer.js
- **since** — 2026-12-04T12:28:10Z

## Intent

Ship safe waste cuts with before→after evidence; keep blaze-2/4.

## Hypothesis

If we share catalog fetch flight, gate harvestSkills, detail-only JD rebind, cache region refresh, fix date-filter listener, and cache portalWorkMode once per row, then waste needles drop vs measure baseline without breaking blaze-2/4 page-first/idle-extras/stamp-poll.

Belief this fork changes (forks only): n/a — first change from measure.

## Metric

- **name** — waste_cuts_bundle
- **baseline** — measure node: no catalogFlight; harvest ungated; JD `render({preserveDetail:false})`; refreshRegion every render; `"posted-filter"`; portalWorkMode×2/row
- **target** — catalogFlight shared; harvest key-gated; JD uses renderDetail only; region refresh cached by rev:len; date-filter bound; portalWorkMode×1/row; Pi serves eff-1 with blaze-2 + blaze-4 retained; tests pass
- **guardrail** — blaze-2/4 behaviors (page-first, idle extras, stamp live poll, no boot syncAll); never-submit; no secrets
- **repeat** — static needles + `pytest dashboard/test_portal_unified.py::test_portal_list_state_validators_and_snapshot_isolation dashboard/test_portal_unified.py::test_portal_live_open_poll` + `node dashboard/test_filter_drawer.js` + Pi curl `/portal`

## Change

1. `portal.js` — shared `catalogFlight` on `fetchCatalog`; clear idle prefetch timer in `ensureFullCatalog`; cache `regionFilterKey` before `refreshRegionFilterOptions`; JD load → `renderDetail` only; `portalWorkMode` once per row; fix dead `posted-filter` → `date-filter`.
2. `filter_drawer.js` — gate `harvestSkills` on catalog identity key (same shape as list_search); stamp filter-drawer-5.
3. `filters_snapshot.js` / `portal.html` — cache-bust filter-drawer-5; portal `v=eff-1` with `speed=blaze-4` + `guard=blaze-2`.
4. Tests — unified + filter_drawer needles for the cuts.

## Evidence

pass. waste_cuts_bundle: all target needles met; tests 2+8+23 pass; Pi MD5 match; `/portal` serves eff-1 / blaze-4 / guard=blaze-2 / filter-drawer-5. Guardrail held.

## Results (immutable)

### Before → after (needles)

| Waste | Before | After |
|-------|--------|-------|
| Double catalog flight | no shared flight | `if (catalogFlight) return catalogFlight` + idle timer cleared on ensure |
| Skills walk every noteCatalog | ungated harvestSkills | `key !== harvestKey` gate |
| JD load list reflow | `render({ preserveDetail: false })` | `renderDetail(...)` only |
| Region O(n)/render | unconditional | `regionFilterKey` by rev:len |
| Dead listener | `"posted-filter"` | `"date-filter"` |
| portalWorkMode/row | 2 | 1 |
| syncAll storms | already gone (boot) | unchanged (reject) |
| extractSkill per list row | absent | unchanged (reject) |

### Tests

- `test_portal_list_state_validators_and_snapshot_isolation` + `test_portal_live_open_poll` → **2 passed**
- `test_portal_b.py` → **8 passed**
- `node dashboard/test_filter_drawer.js` → **pass 23**

### Pi deploy

- Backup: `/home/yoges/backup-portal-eff-1-20261204-122733`
- rsync: `portal.js`, `portal.html`, `filter_drawer.js`, `filters_snapshot.js`
- `jobhunter-prod.service` → **active**
- MD5 Mac=Pi for all four files
- `GET /portal` 200: `v=eff-1`, `speed=blaze-4`, `guard=blaze-2`, `filter=filter-drawer-5`, `eff=eff-1`
- `GET /filter_drawer.js?v=filter-drawer-5` has `harvestKey` + `filter-drawer-5`

Hard-refresh browsers holding blaze-4 portal.js.

## Addendum
