# measure-bottlenecks-2026-12-04-cursor:grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T10:48:24Z

## Intent

Baseline portal load cost with numbers so Yogesh can approve which cuts to ship.

## Hypothesis

If we measure auth/me, jobs?limit=80, catalog, JS weight, redundant fetches, and server cold rebuild on Pi loopback (+ note Tailscale), then the ranked bottlenecks become actionable without shipping optimizations yet.

Belief this fork changes (forks only): n/a — root measure

## Metric

- **name** — portal_load_baseline
- **baseline** — this node is the baseline
- **target** — documented multi-metric report (TTFB/total/bytes, JS sizes, redundancy, main-thread notes, server cold path)
- **guardrail** — change=none; no optimize deploy; no secrets
- **repeat** — Pi loopback curl timings with throwaway portal session; Tailscale curl for note; static asset sizes from `/portal*.js` etc.

## Change

none

## Evidence

pass. portal_load_baseline documented below. No optimize deploy.

## Results (immutable)

Measured 2026-12-04 on Pi staging (`data/jobs.db` ~440MB; discovered≈8312; deleted≈39446; applied≈57). Throwaway portal user cleaned after probes. loadavg ≈2.8 during measure. Web RSS ~97MB shortly after restart.

### API (loopback 127.0.0.1:8788, Accept-Encoding gzip)

| path | first | revalidate | wire | decoded |
|------|-------|------------|------|---------|
| `/api/u/auth/me` | 0.011s / 200 | 0.008s / 200 | 176 B | 176 B |
| `/api/u/jobs?queue=open&limit=80` | **2.08–2.32s** / 200 | 0.07s / 200; **0.022s / 304** | ~85 KB | ~85 KB (no gzip on this path) |
| `/api/u/catalog?region=all` | **0.016s** / 200 (warm) | 0.014s / 304 | **1.18 MB gzip** | **~8.12 MB JSON** |
| `/api/u/state` | 0.014s / 200 | 0.012s / 304 | 87 B | 87 B |

Cold catalog rebuild (cache.invalidate → get_snapshot): **1.91s**; warm get_snapshot **0.003s**. Snapshot gzip_bytes=1,184,284. This cold rebuild is what makes first `/api/u/jobs?limit=80` ~2s after restart (jobs path calls `get_snapshot`).

### Tailscale note (from Pi via MagicDNS HTTPS, warm)

- `/api/u/auth/me` 0.13s / 200
- `/api/u/jobs?limit=80` 0.15s / 200 (~85 KB)
- `/api/u/catalog` 0.13s / 200 (1.18 MB gzip)
- Mac unauth: portal.html TTFB≈0.12s; portal.js gzip wire 26.5 KB TTFB≈0.12s; me 401 TTFB≈0.12s

Tailscale adds ~100–120ms vs loopback when warm; not the multi-second pain.

### catalog-tti-1

Live on Pi (`fetchOpenPageFirstPaint` + `speed=catalog-tti-1` in portal.html). Boot: me → first-paint jobs?limit=80 **in parallel with** syncAll(catalog+state). After web restart / cold cache, first-paint waits on ~2s snapshot rebuild — so TTI path is live but **bypassed in practice by cold catalog build**, and even warm first-paint still downloads full 8MB-decoded catalog right after via syncAll.

### JS / CSS payload (disk → gzip wire on loopback)

| asset | disk | gzip wire |
|-------|------|-----------|
| portal.js | 115 KB | 26.5 KB |
| jd_format.js | 143 KB | 38.6 KB |
| portal_extras.js | 60 KB | 15.1 KB |
| portal_onboarding.js | 51 KB | 13.4 KB |
| skills_extract.js | 34 KB | 11.3 KB |
| list_search.js | 35 KB | (403 for portal-only cookie on raw GET in probe; still on disk) |
| filter_drawer.js | 27 KB | (same 403 on raw GET) |
| catalog_tags.js | 19 KB | 5.9 KB |
| jobs_map.js | 20 KB | 6.0 KB |
| theme.js | 10 KB | 2.9 KB |
| theme.css | 39 KB | (not timed) |
| portal.css | 24 KB | (earlier TS ~4.4 KB gzip) |

Parse cost driver: **8.1 MB catalog JSON** inflate+parse, then `computeFiltered` walks **all catalog rows** on every render/filter. List DOM only paints `visibleLimit` (80+) but filter/search still O(n) over ~8k.

### Redundant / pile-on fetches

- Boot always: `/api/u/auth/me`, then `fetchOpenPageFirstPaint` **and** `syncAll` → catalog + state (double data path for Open rows).
- Live sync every 30s (backs off to 120s): catalog+state ETag/304 when warm — cheap when 304, expensive if revision bumps (full 1.18 MB again).
- `/api/u/extras` + `/api/u/resume` on extras/resume UI (~30ms / ~12ms) — small.
- Map uses offline `jobs_geo.js` (no Nominatim); tiles only when map opens.
- Skills extract runs when painting JD detail (`skillsSectionHtml`), not all 8k upfront.

### Server

- Cold rebuild ~1.9s CPU on ARM; gzip precomputed once per revision.
- Warm catalog hit is already optimal for server (pre-gzipped bytes, 304).
- `/api/u/jobs` page path is **not** pre-gzipped (~85 KB plaintext) and shares cold rebuild cost.
- jobs.db 440 MB on microSD; loadavg elevated during poll+web.

## Addendum
