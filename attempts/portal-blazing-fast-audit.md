# Portal blazing-fast audit (measure only)

- **question** — What are the real portal load bottlenecks, and can the approved speed cuts land without breaking filters/map/JD Champion?
- **success** — first_open_rows_ms and catalog gzip bytes down vs measure baseline; cold disk hit ≪1.9s; JD-on-click Champion/Current/Super still work.
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; do not print secrets; do not edit jobs_map.js/css while filters-stay claim is open.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-04T10:48:24Z` **open** `cursor:grok47` node `measure-bottlenecks-2026-12-04-cursor:grok47` parent `none` files: `none`
- `2026-12-04T10:51:14Z` **closed** `cursor:grok47` node `measure-bottlenecks-2026-12-04-cursor:grok47` evidence `pass`
- `2026-12-04T10:54:00Z` **open** `cursor:grok47` node `speed-cuts-batch-2026-12-04-cursor:grok47` parent `measure-bottlenecks-2026-12-04-cursor:grok47` files: `dashboard/portal_catalog.py`, `dashboard/http_portal.py`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/test_portal_unified.py`, `dashboard/test_portal_b.py`

## measure-bottlenecks-2026-12-04-cursor:grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Baseline portal load cost with numbers so Yogesh can approve which cuts to ship.
- **hypothesis** — If we measure auth/me, jobs?limit=80, catalog, JS weight, redundant fetches, and server cold rebuild on Pi loopback (+ note Tailscale), then the ranked bottlenecks become actionable without shipping optimizations yet.
- **metric** — portal_load_baseline; unit multi-metric (TTFB/total/bytes + payload sizes + redundancy notes); baseline this node; target documented report; guardrail no optimize deploy
- **change** — none
- **evidence** — pass — see node Results (catalog 1.18MB gzip / 8.1MB decoded; cold rebuild 1.91s; jobs?limit=80 cold ~2.1s)
- **results** — `attempts/portal-blazing-fast-audit/measure-bottlenecks-2026-12-04-cursor:grok47.md` section Results
- **documents** — `attempts/portal-blazing-fast-audit/measure-bottlenecks-2026-12-04-cursor:grok47.md`

## speed-cuts-batch-2026-12-04-cursor:grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/portal_catalog.py`, `dashboard/http_portal.py`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/test_portal_unified.py`, `dashboard/test_portal_b.py`
- **parent** — measure-bottlenecks-2026-12-04-cursor:grok47
- **type** — change
- **intent** — Ship approved portal speed cuts with measurable wins.
- **hypothesis** — If disk-persist + slim catalog + deferred full catalog/scripts + virtualized/debounced list + gzip jobs land, then first_open_rows_ms and catalog gzip bytes drop vs measure baseline without breaking filters/JD Champion.
- **metric** — portal_speed_bundle; baseline cold 1.91s / gzip 1.18MB; target cold disk≪1.9s + smaller gzip + page-first boot; guardrail no jobs_map.js edit
- **change** — disk catalog snap; slim fields; gzip jobs; defer catalog/scripts; virtualize+cache filters; quieter poll; JD-on-click+ensureJdTools; Pi deploy
- **evidence** — pass — disk hit 0.155s; catalog 1.10MB/6.37MB; jobs80 12.8KB gzip; tests 22 passed
- **results** — `attempts/portal-blazing-fast-audit/speed-cuts-batch-2026-12-04-cursor:grok47.md` section Results
- **documents** — `attempts/portal-blazing-fast-audit/speed-cuts-batch-2026-12-04-cursor:grok47.md`

## Claims (close)

- `2026-12-04T11:05:00Z` **closed** `cursor:grok47` node `speed-cuts-batch-2026-12-04-cursor:grok47` evidence `pass`

## Stopped

- 2026-12-04 — done — approved speed cuts shipped + measured on Pi; residual noted in chat
