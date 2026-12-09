# measure-boot-chain-2026-12-04-cursor-grok47-2

- **owner** — cursor:grok47/2
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T07:12-05:00

## Intent

Baseline blaze-1 client boot/render main-thread blocks and TTI proxies before hyper-opt edits.

## Hypothesis

If we inspect Pi portal.js boot chain + list filter cache + virt scroll, then the named bottlenecks (render gated on fetchUserState; ensureExtras at boot; full filter pass on query; setTimeout virt) become measurable without shipping changes.

Belief this fork changes: n/a — root measure.

## Metric

- **name** — client_boot_baseline
- **baseline** — this node is the baseline
- **target** — documented bottleneck list with numbers/counts another agent can re-check
- **guardrail** — no product edit; no portal_catalog.py / jobs_map.js touch
- **repeat** — SSH Pi `portal.js` boot snippet + local counts below

## Change

none

## Evidence

pass. client_boot_baseline documented. Bottlenecks: (1) boot/signin always `fetchUserState` before post-paint `render` even when snapshot already has rows; (2) `ensureExtras()` starts at boot competing with first paint; (3) single flat `filteredCacheKey` — query keystrokes rebuild all buckets; (4) virt scroll uses `setTimeout(32)` not rAF; (5) no row HTML cache / `__jhPerf`. Pi `/portal` 200 ttfb 3.5ms; `portal.js?v=blaze-1` 127738 B. Prior page-path first_open_rows_ms ~227ms (portal-catalog-speed). Guardrail held.

Verdict: pass. client_boot_baseline documented. Guardrail: held.

## Results (immutable)

Mac `dashboard/static/portal.js` (matches Pi size 127738):

| probe | value |
|-------|-------|
| `ensureExtras().catch` at boot/signin | 2 |
| `return fetchUserState().then` before render | 2 |
| inner `render()` in `fetchOpenPageFirstPaint` | yes |
| flat `filteredCacheKey` refs | 4 |
| search debounce 180ms | yes |
| virt scroll `setTimeout` | yes |
| `rowHtmlCache` / `baseFilterCache` / `__jhPerf` | absent |
| Pi `GET /portal` | 200, ttfb 0.0035s |
| Pi `GET /portal.js?v=blaze-1` | 200, 127738 B, speed=blaze-1 |

Boot chain (signed-in): me → restore snapshot → showApp → **ensureExtras** → firstPaint promise → **await fetchUserState** → invalidate → render → live sync. Snapshot rows do not paint until state returns. Named next bottleneck: paint-before-state + defer extras + layered filter cache.

## Addendum
