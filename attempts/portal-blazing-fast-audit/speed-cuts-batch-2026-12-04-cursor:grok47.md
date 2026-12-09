# speed-cuts-batch-2026-12-04-cursor:grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-bottlenecks-2026-12-04-cursor:grok47
- **type** — change
- **files** — dashboard/portal_catalog.py, dashboard/http_portal.py, dashboard/static/portal.js, dashboard/static/portal.html, dashboard/static/portal.css, dashboard/test_portal_unified.py, dashboard/test_portal_b.py
- **since** — 2026-12-04T10:54:00Z

## Intent

Ship Yogesh-approved portal speed cuts (disk catalog, gzip jobs, defer catalog/scripts, strip fields, virtualize, debounce, quieter poll, JD-on-click verify) without breaking filters/map/Champion JD.

## Hypothesis

If disk-persist + slim catalog + deferred full catalog/scripts + virtualized/debounced list + gzip jobs land together, then first_open_rows_ms and catalog gzip bytes drop vs measure baseline while JD-on-click Champion/Current/Super still work and never-submit holds.

Belief this fork changes: measure named cold rebuild ~1.9s, catalog gzip 1.18MB / 8.1MB decoded, jobs?limit=80 cold ~2.1s as the bottlenecks.

## Metric

- **name** — portal_speed_bundle
- **baseline** — cold rebuild 1.91s; catalog gzip 1.18MB / decoded 8.12MB; jobs?limit=80 cold ~2.1s plaintext ~85KB
- **target** — cold get_snapshot after restart ≪1.9s when disk hit; catalog gzip/decoded down; first paint page-only; jobs gzip; description on select
- **guardrail** — filters/tags still work; no jobs_map.js/css edit; never-submit; no secrets
- **repeat** — Pi throwaway session timings + `pytest dashboard/test_portal_unified.py dashboard/test_portal_b.py`

## Change

Server: disk snap `data/portal_catalog_snap/`; slim `project_public_job` (omit false bools, fallbacks, redundant source_url/alts); gzip `/api/u/jobs` via `_send_portal_json`.
Client: page-first boot + idle/full catalog on search/filter/map/load-more; virtualized list + filter cache; debounce 180ms; defer jd_format/skills/map/extras; longer/hidden live poll; JD fetch still on select after ensureJdTools.
Deployed Pi web restart. Did not edit `jobs_map.js`/`jobs_map.css`.

## Evidence

pass. portal_speed_bundle: disk hit 0.155s (was 1.91s cold); catalog gzip 1.103MB / decoded 6.37MB (was 1.18MB / 8.12MB); jobs?limit=80 wire gzip 12.8KB in 0.24s warm (was ~85KB / ~2.1s cold); description 25ms. Tests 22 passed. Guardrail: no jobs_map.js/css edits.

## Results (immutable)

Pi after deploy (rev 43848, count 8364), throwaway user cleaned:

| metric | before (measure) | after |
|--------|------------------|-------|
| cold SQLite rebuild | 1.91s | 2.03s (first miss still builds) |
| post-restart disk hit | n/a | **0.155s** (disk_hits=1) |
| catalog gzip / decoded | 1.18MB / 8.12MB | **1.10MB / 6.37MB** |
| `/api/u/jobs?limit=80` | ~2.1s cold, ~85KB plain | **0.24s / 12.8KB gzip** (warm cache) |
| `/api/u/jobs/.../description` | (on-click already) | **0.025s**, 7.5KB gzip |
| critical-path scripts | +jd_format+leaflet+map+extras+skills | deferred; portal.js 29KB gz |

`pytest dashboard/test_portal_unified.py dashboard/test_portal_b.py` → 22 passed.

## Addendum
