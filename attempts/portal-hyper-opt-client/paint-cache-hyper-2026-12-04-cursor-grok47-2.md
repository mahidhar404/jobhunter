# paint-cache-hyper-2026-12-04-cursor-grok47-2

- **owner** — cursor:grok47/2
- **status** — closed
- **parent** — measure-boot-chain-2026-12-04-cursor-grok47-2
- **type** — change
- **files** — dashboard/static/portal.js, dashboard/static/portal.html, dashboard/test_portal_unified.py, dashboard/test_portal_b.py
- **since** — 2026-12-04T07:13-05:00

## Intent

Cut client main-thread boot/render work: paint before state, layered filter cache, defer extras, virt rAF + row cache, perf marks; deploy blaze-2 cache-bust.

## Hypothesis

If boot paints rows before await fetchUserState, extras load on idle, filter cache splits base buckets vs query rank, and virt scroll uses rAF + row HTML cache, then first_open_rows_ms / TTI proxies improve vs blaze-1 without regressing page-first, 180ms debounce, ensureJdTools, or virtualization.

Belief this fork changes: measure named state-gated render and flat filter cache as the client TTI bottlenecks (server catalog owned by sibling).

## Metric

- **name** — client_hyper_bundle
- **baseline** — boot awaits fetchUserState before render (×2 paths); ensureExtras at boot×2; flat filteredCache only; virt setTimeout(32); no __jhPerf; portal.js 127738 B
- **target** — paint-before-state on boot/signin; idle/deferred extras; baseFilterCache reused on query-only; virt rAF + rowHtmlCache; `__jhPerf.first_open_rows_ms` recorded; Pi `speed=blaze-2`; tests pass
- **guardrail** — blaze-1 page-first / 180ms debounce / ensureJdTools / portal-list-spacer / no portal_catalog.py or jobs_map.js product edits
- **repeat** — `pytest dashboard/test_portal_unified.py::test_portal_list_state_validators_and_snapshot_isolation` + Pi `GET /portal` stamp + portal.js needles

## Change

`portal.js`: paint-before-state (`render({ firstPaint: true })` then `refreshStateAfterPaint`); `scheduleExtrasIdle` (idle/timeout); layered `baseFilterSignature` / `baseFilterCache` (query-only keeps buckets); `rowHtmlCache`; virt scroll `requestAnimationFrame`; 50ms `scheduleFilterRender`; `__jhPerf` marks (`first_open_rows_ms`, `tti_proxy_ms`, `render_ms`). Search debounce stays 180ms; JD still `ensureJdTools` on click. `portal.html` cache-bust `v=blaze-2` / `speed=blaze-2` (keeps blaze-1 marker). Tests assert new needles. Did not edit `portal_catalog.py` or `jobs_map.js`.

## Evidence

pass. client_hyper_bundle: await-state-before-paint 2→0; ensureExtras@boot 2→0 (idle only); baseFilterCache+rowHtmlCache+rAF+__jhPerf live; Pi `speed=blaze-2`; MD5 Mac=Pi; layered filter microbench ~1.82× on query-only (4000 rows). Session/boot test passed. Guardrail held (180ms debounce, ensureJdTools, page-first, no server/map sibling edits).

Verdict: pass. client_hyper_bundle baseline → target. Guardrail: held.

## Results (immutable)

### Structural TTI proxies (Pi portal.js after deploy)

| proxy | blaze-1 (measure) | blaze-2 |
|-------|-------------------|---------|
| `return fetchUserState().then` before paint | 2 | **0** |
| paint via `refreshStateAfterPaint` | 0 | **3** refs |
| `ensureExtras().catch` at boot/signin | 2 | **0** (idle `scheduleExtrasIdle` only) |
| `baseFilterCache` / `rowHtmlCache` | absent | **present** |
| virt coalesce | setTimeout(32) | **rAF** |
| `__jhPerf.first_open_rows_ms` | absent | **present** |
| search debounce | 180ms | **180ms** |
| portal.js bytes | 127738 | 136343 |

### Filter cache microbench (local, 4000 synthetic rows, 120 query-only passes)

- full recompute: 72.78 ms
- layered (reuse base buckets): 40.04 ms (**1.82×**)

### Tests

- `test_portal_list_state_validators_and_snapshot_isolation` → passed
- Suite `test_portal_unified.py` + `test_portal_b.py`: 21 passed; 2 failed in **server sibling** catalog Vary/ETag paths (not this node's files)

### Pi deploy

- Backup: `/home/yoges/backup-portal-blaze2-20261204-portal.{js,html}`
- rsync `portal.js` + `portal.html` only; `jobhunter-prod.service` → active
- `GET /portal` 200; stamps `v=blaze-2` `speed=blaze-2`
- MD5 `4479f3a490323112eaa499dbe1890199` Mac = Pi

Hard-refresh required for browsers holding blaze-1.

## Addendum
