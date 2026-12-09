# measure-catalog-tti-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T00:20-05:00

## Intent

Name the bottleneck for portal Open-list time-to-interactive after successful auth (~8k jobs on Pi).

## Hypothesis

A read-only Pi measurement of `/api/u/catalog?region=all` cold vs warm wall time, gzip/json bytes, and a scripted client parse+first-80-row HTML build will show whether the wait is server rebuild, transfer, JSON.parse, filter scan, or DOM paint — without product edits.

Belief this fork changes (forks only): n/a — root

## Metric

- **name** — catalog_tti_components
- **baseline** — this node is the baseline
- **target** — cold and warm `/api/u/catalog` ms, gzip and json bytes, count, and client parse+first-80-row ms all recorded; one named bottleneck for the next change node
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; no secrets in Results; no product edit; do not touch filter_drawer / list-tag overflow / skills; leave portal-session auth paths alone
- **repeat** — authenticated curl timings on Pi loopback + local script timing parse of saved gzip body

## Change

none

## Evidence

pass. Named bottleneck: client blocks first Open paint on full `/api/u/catalog` (about 1.14 MB gzip / 7.85 MB JSON, 8104 jobs). Warm server loopback is 7–16 ms; Tailscale full catalog 0.36–2.4 s; first page `/api/u/jobs?limit=80` is about 190–230 ms / 85 KB. Guardrail: held (measure-only).

Verdict: pass. catalog_tti_components recorded; bottleneck = wait-for-full-catalog-before-paint. Guardrail: held.

## Results (immutable)

Pi loopback (authenticated throwaway user, cleaned after):
- Warm GET `/api/u/catalog?region=all` with Accept-Encoding gzip: 5x 200, X-Portal-Catalog-Cache hit, total 7.4–15.8 ms, size 1144440 B.
- Body: gzip 1144440 B to json 7850124 B; count 8104; rev 42539; gunzip 36.2 ms; json.loads 121.8 ms (Pi Python); first-80 HTML proxy 0.4 ms; full scan 2.1 ms.
- Offline cold PortalCatalogCache.get_snapshot(all): 1720.7 ms (built_ms 334.5); warm get 5.15 ms.
- Drop skill_tags+alternate_urls saves only about 85 KB gzip — not the main lever.

Mac to Tailscale https://orangepizero3w.tail393012.ts.net:
- `/api/u/catalog?region=all`: run1 miss 2387.8 ms; warm 759.2 / 468.8 ms; median 759.2 ms; mac gunzip 9.6 ms; parse 50.3 ms.
- `/api/u/jobs?queue=open&limit=80&offset=0`: 194.8 / 187.3 / 232.1 ms; 85331 B JSON (no Content-Encoding); 80 jobs.
- `/api/u/state`: about 101–119 ms; 87 B.

Named bottleneck for next node: progressive first paint from `/api/u/jobs?limit=80` so Open rows appear without waiting for the full catalog download+parse.

## Addendum

