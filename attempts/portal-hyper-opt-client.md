# Portal hyper-opt client boot/render

- **question** — Can portal.js cut main-thread boot/render work further (paint-before-state, layered filter cache, deferred extras, virt coalescing) without regressing blaze-1 page-first / JD-on-click / debounce?
- **success** — first_open_rows_ms and TTI proxies improve vs blaze-1 boot chain (no render-before-state wait; filter recompute avoids full pass on query-only); blaze-1 behaviors held; Pi cache-bust live
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; no secrets; do not edit `portal_catalog.py` (server sibling) or `jobs_map.js` (map sibling) except defer hooks; keep blaze-1 page-first, 180ms search debounce, ensureJdTools JD-on-click, virtualized list
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-04T07:12-05:00` **open** `cursor:grok47/2` node `measure-boot-chain-2026-12-04-cursor-grok47-2` parent `none` files: `none`
- `2026-12-04T07:13-05:00` **closed** `cursor:grok47/2` node `measure-boot-chain-2026-12-04-cursor-grok47-2` evidence `pass`
- `2026-12-04T07:13-05:00` **open** `cursor:grok47/2` node `paint-cache-hyper-2026-12-04-cursor-grok47-2` parent `measure-boot-chain-2026-12-04-cursor-grok47-2` files: `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_unified.py`, `dashboard/test_portal_b.py`
- `2026-12-04T07:18-05:00` **closed** `cursor:grok47/2` node `paint-cache-hyper-2026-12-04-cursor-grok47-2` evidence `pass`

## measure-boot-chain-2026-12-04-cursor-grok47-2

- **status** — closed
- **owner** — cursor:grok47/2
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Baseline blaze-1 client boot/render main-thread blocks and TTI proxies before hyper-opt edits.
- **hypothesis** — If we inspect Pi portal.js boot chain + list filter cache + virt scroll, then the named bottlenecks (render gated on fetchUserState; ensureExtras at boot; full filter pass on query; setTimeout virt) become measurable without shipping changes.
- **metric** — client_boot_baseline; unit multi-metric (boot block count, cache layers, virt coalesce); baseline this node; target documented; guardrail no product edit
- **change** — none
- **evidence** — pass — state-gated render×2; ensureExtras at boot×2; flat filter cache; virt setTimeout; no row/base caches; Pi portal.js 127738 B
- **results** — `attempts/portal-hyper-opt-client/measure-boot-chain-2026-12-04-cursor-grok47-2.md` section Results
- **documents** — `attempts/portal-hyper-opt-client/measure-boot-chain-2026-12-04-cursor-grok47-2.md`

## paint-cache-hyper-2026-12-04-cursor-grok47-2

- **status** — closed
- **owner** — cursor:grok47/2
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_unified.py`, `dashboard/test_portal_b.py`
- **parent** — measure-boot-chain-2026-12-04-cursor-grok47-2
- **type** — change
- **intent** — Cut client main-thread boot/render work: paint before state, layered filter cache, defer extras, virt rAF + row cache, perf marks; deploy blaze-2 cache-bust.
- **hypothesis** — If boot paints rows before await fetchUserState, extras load on idle, filter cache splits base buckets vs query rank, and virt scroll uses rAF + row HTML cache, then first_open_rows_ms / TTI proxies improve vs blaze-1 without regressing page-first, 180ms debounce, ensureJdTools, or virtualization.
- **metric** — client_hyper_bundle; baseline state-gated render + flat cache + ensureExtras@boot; target paint-before-state + baseFilterCache + idle extras + __jhPerf marks + Pi speed=blaze-2; guardrail blaze-1 behaviors
- **change** — paint-before-state; idle extras; baseFilterCache; rowHtmlCache; virt rAF; filter 50ms debounce; __jhPerf; blaze-2 cache-bust; Pi deploy
- **evidence** — pass — state-gate 2→0; extras@boot 2→0; layered filter ~1.82×; Pi speed=blaze-2 MD5 match; boot test pass
- **results** — `attempts/portal-hyper-opt-client/paint-cache-hyper-2026-12-04-cursor-grok47-2.md` section Results
- **documents** — `attempts/portal-hyper-opt-client/paint-cache-hyper-2026-12-04-cursor-grok47-2.md`

## Stopped

- 2026-12-04 — done — client_hyper_bundle met; blaze-1 guards held; Pi blaze-2 live — hard-refresh

