# measure-cache-matrix-2026-12-04-cursor-grok47-3

- **owner** — cursor:grok47/3
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T07:13-05:00

## Intent

Baseline Cache-Control matrix and cold gzip bytes for portal fingerprinted assets on Pi.

## Hypothesis

If we measure live Cache-Control + gzip sizes for portal HTML and `?v=` JS/CSS (plus nginx/br availability), then the bottleneck is named for a one-variable cache-policy change.

Belief this fork changes (forks only): n/a — root

## Metric

- **name** — portal_static_cache_baseline
- **baseline** — this node is the baseline
- **target** — documented Cache-Control matrix + cold gzip byte totals + named bottleneck
- **guardrail** — measure-only; no product edit; never-submit
- **repeat** — Pi loopback curl of `/portal` + fingerprinted assets with `Accept-Encoding: gzip`

## Change

none

## Evidence

Verdict: pass. portal_static_cache_baseline recorded. Bottleneck: custom `?v=` stamps (≠ build id) get `must-revalidate` so browsers revalidate ~234 KB gzip of fingerprinted JS/CSS every visit; only build-id-stamped URLs are `immutable`. `/portal` HTML skips http_static gzip (served via http_portal → server._send_file). No nginx; no brotli on Pi. Guardrail: held (measure-only).

## Results (immutable)

Pi loopback `127.0.0.1:8788` 2026-12-04 (~12:12Z). No nginx (`command -v nginx` empty). No Python `brotli`/`brotlicffi`.

**Policy today (`static_cache_control`):** immutable only when `query_v == build_id` on JS/CSS; else must-revalidate (HTML always revalidate; satellite/login/sw no-store).

| Asset class | Cache-Control (live) | Notes |
| --- | --- | --- |
| `/portal` HTML | `public, max-age=0, must-revalidate` + ETag | identity 31588 B (no gzip — http_portal path) |
| JS/CSS `?v=<build_id>` | `public, max-age=31536000, immutable` + gzip | 5 assets ≈ 22.4 KB gzip |
| JS/CSS `?v=<custom>` (portal.js blaze-1, theme, jd_format, leaflet, …) | `public, max-age=0, must-revalidate` + ETag + gzip | 21 assets ≈ 234 KB gzip |
| satellite / login / sw | no-store | unchanged |

Cold fingerprinted set (26 URLs from portal HTML + deferred map/extras/search): **TOTAL_COLD_GZIP_BYTES=256382**. Repeat with If-None-Match on `/portal.js?v=blaze-1` → **304** (0 body) under must-revalidate.

Named bottleneck: any non-build `?v=` fingerprint should be long-cache; HTML should stay revalidating and gain gzip via the same static writer.

## Addendum
