# Portal hyper-opt static asset caching

- **question** — Can fingerprinted portal JS/CSS get long-cache (and HTML stay revalidating with gzip) so repeat visits transfer near-zero static bytes without stale wrong bundles?
- **success** — fingerprinted JS/CSS Cache-Control → `immutable` (or correct must-revalidate); HTML stays `must-revalidate`; repeat-visit fingerprinted transfer → 0 B; gzip on; no broken `?v=` busts
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; do not thrash `portal.js` logic (client sibling) beyond HTML link stamps; no nginx whole-tree rewrite; surgical Pi deploy only
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-04T07:13-05:00` **open** `cursor:grok47/3` node `measure-cache-matrix-2026-12-04-cursor-grok47-3` parent `none` files: `none`
- `2026-12-04T07:14-05:00` **closed** `cursor:grok47/3` node `measure-cache-matrix-2026-12-04-cursor-grok47-3` evidence `pass`
- `2026-12-04T07:14-05:00` **open** `cursor:grok47/3` node `fingerprint-immutable-2026-12-04-cursor-grok47-3` parent `measure-cache-matrix-2026-12-04-cursor-grok47-3` files: `dashboard/http_static.py`, `dashboard/http_portal.py`, `dashboard/test_http_static_gzip.py`
- `2026-12-04T07:16-05:00` **closed** `cursor:grok47/3` node `fingerprint-immutable-2026-12-04-cursor-grok47-3` evidence `pass`

## measure-cache-matrix-2026-12-04-cursor-grok47-3

- **status** — closed
- **owner** — cursor:grok47/3
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Baseline Cache-Control matrix and cold gzip bytes for portal fingerprinted assets on Pi.
- **hypothesis** — If we measure live Cache-Control + gzip sizes for portal HTML and `?v=` JS/CSS (plus nginx/br availability), then the bottleneck is named for a one-variable cache-policy change.
- **metric** — portal_static_cache_baseline; unit headers+bytes; baseline this node; target documented matrix; guardrail measure-only
- **change** — none
- **evidence** — pass — 26 assets / 256382 B cold gzip; 21 custom-`?v=` stuck on must-revalidate; HTML identity; no nginx/br
- **results** — `attempts/portal-hyper-opt-assets/measure-cache-matrix-2026-12-04-cursor-grok47-3.md` section Results
- **documents** — `attempts/portal-hyper-opt-assets/measure-cache-matrix-2026-12-04-cursor-grok47-3.md`

## fingerprint-immutable-2026-12-04-cursor-grok47-3

- **status** — closed
- **owner** — cursor:grok47/3
- **files** — `dashboard/http_static.py`, `dashboard/http_portal.py`, `dashboard/test_http_static_gzip.py`
- **parent** — measure-cache-matrix-2026-12-04-cursor-grok47-3
- **type** — change
- **intent** — Long-cache all `?v=` fingerprinted JS/CSS; keep HTML revalidating; gzip portal HTML via static writer.
- **hypothesis** — If any non-empty `?v=` on JS/CSS returns immutable and `/portal` uses `http_static._write_static`, then fingerprinted repeat-visit transfer drops from ~256 KB cold-equivalent to 0 B while HTML stays must-revalidate+gzip and cache-bust queries still change the URL.
- **metric** — portal_static_repeat_bytes; baseline cold fingerprinted gzip 256382 B / 21 custom stamps revalidate; target all fingerprinted JS/CSS immutable + HTML revalidate+gzip + repeat fingerprinted 0 B; guardrail satellite no-store, no portal.js logic thrash
- **change** — any `?v=` JS/CSS → immutable; `/portal` via `_write_static` gzip; tests; Pi deploy
- **evidence** — pass — 26/26 immutable; HTML gzip 6573 B; repeat fingerprinted 0 B; satellite no-store held
- **results** — `attempts/portal-hyper-opt-assets/fingerprint-immutable-2026-12-04-cursor-grok47-3.md` section Results
- **documents** — `attempts/portal-hyper-opt-assets/fingerprint-immutable-2026-12-04-cursor-grok47-3.md`

## Stopped

- 2026-12-04 — done — success metric met (immutable fingerprints + HTML revalidate/gzip + repeat 0 B) — residual: br N/A on Pi; no nginx layer
