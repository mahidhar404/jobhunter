# Portal hyper-opt server (catalog/jobs path)

- **question** — Can server-only catalog/jobs path work make cold/warm TTFB and rebuild storms strictly better without touching portal.js?
- **success** — cold post-restart catalog adopt ≪ SQLite rebuild; warm jobs/catalog TTFB down or held; gzip on list APIs; correct 304; no rebuild storms under revision churn; HTTP keep-alive.
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; no secrets in reports; do not edit `dashboard/static/portal.js` (sibling owns client UI).
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-04T12:12:31Z` **open** `cursor:grok47/1` node `measure-server-ttfb-2026-12-04-cursor:grok47/1` parent `none` files: `none`
- `2026-12-04T12:14:00Z` **closed** `cursor:grok47/1` node `measure-server-ttfb-2026-12-04-cursor:grok47/1` evidence `pass`
- `2026-12-04T12:14:00Z` **open** `cursor:grok47/1` node `server-hyper-opt-2026-12-04-cursor:grok47/1` parent `measure-server-ttfb-2026-12-04-cursor:grok47/1` files: `dashboard/portal_catalog.py`, `dashboard/http_portal.py`, `dashboard/server.py`, `dashboard/test_portal_unified.py`, `dashboard/test_http_caching.py`, `dashboard/test_portal_b.py`
- `2026-12-04T12:20:00Z` **closed** `cursor:grok47/1` node `server-hyper-opt-2026-12-04-cursor:grok47/1` evidence `pass`

## measure-server-ttfb-2026-12-04-cursor:grok47/1

- **status** — closed
- **owner** — cursor:grok47/1
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Record cold/warm server TTFB and rebuild/disk behavior before hyper-opts.
- **hypothesis** — If we measure loopback cold disk/SQLite, warm jobs/catalog/state, 304s, revision-probe cost, and keep-alive connects, then the bottlenecks for server-only cuts are numbered without shipping yet.
- **metric** — server_ttfb_baseline; multi-metric TTFB/bytes/rebuild; baseline this node; target documented table; guardrail change=none
- **change** — none
- **evidence** — pass — cold SQLite 1823ms; disk 140ms; warm jobs TTFB 51–81ms; rev probe ~2ms/hit; Handler no HTTP/1.1
- **results** — `attempts/portal-hyper-opt-server/measure-server-ttfb-2026-12-04-cursor:grok47/1.md` section Results
- **documents** — `attempts/portal-hyper-opt-server/measure-server-ttfb-2026-12-04-cursor:grok47/1.md`

## server-hyper-opt-2026-12-04-cursor:grok47/1

- **status** — closed
- **owner** — cursor:grok47/1
- **files** — `dashboard/portal_catalog.py`, `dashboard/http_portal.py`, `dashboard/server.py`, `dashboard/test_portal_unified.py`, `dashboard/test_http_caching.py`, `dashboard/test_portal_b.py`
- **parent** — measure-server-ttfb-2026-12-04-cursor:grok47/1
- **type** — change
- **intent** — Hyper-optimize server catalog/jobs path without touching portal.js.
- **hypothesis** — If durable/fast disk adopt + prewarm + rev memo + SWR + gzip list APIs + correct 304 + HTTP/1.1 land, then cold≪1.8s and warm/keepalive improve without breaking guards.
- **metric** — server_catalog_jobs_ttfb; baseline cold 1823ms / disk 140ms / jobs TTFB ~50–80ms; target cold≪1.8s + gzip/304/keepalive; guardrail no portal.js
- **change** — durable fsync snap + async save; rev memo; SWR+coalesce; boot prewarm; prefer_gzip list APIs; 304 CL=0+Vary; HTTP/1.1; Pi deploy
- **evidence** — pass — prewarm 171–376ms; SWR 0.71ms; jobs 0.051s; HTTP/1.1; 29 tests passed
- **results** — `attempts/portal-hyper-opt-server/server-hyper-opt-2026-12-04-cursor:grok47/1.md` section Results
- **documents** — `attempts/portal-hyper-opt-server/server-hyper-opt-2026-12-04-cursor:grok47/1.md`

## Stopped

- 2026-12-04 — done — server catalog/jobs hyper-opt shipped + measured on Pi; portal.js untouched

