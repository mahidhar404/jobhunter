# measure-blaze1-smoke-2026-12-04-cursor-grok47-qa4

- **owner** — cursor:grok47-qa4
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T07:12:44-05:00

## Intent

Record live Pi smoke numbers vs blaze-1 and name any regressions without fighting hyper-opt open claims.

## Hypothesis

If we time `/api/u/jobs?limit=80`, catalog warm/304, first-paint path, `/api/u/auth/me`, and repeat static asset cache on Pi (throwaway session) against blaze-1 baselines, then regressions are flaggable without product edits.

Belief this fork changes: n/a — root measure

## Metric

- **name** — smoke_vs_blaze1
- **baseline** — blaze-1 after speed-cuts: jobs?limit=80 warm **0.24s / 12.8KB gzip**; catalog gzip **1.10MB** / decoded 6.37MB; auth/me loopback **~0.01s** (TS ~0.13s); disk catalog hit **0.155s**; static assets cacheable with ETag/304
- **target** — no clear regression vs those bands (jobs80 warm ≤0.5s with gzip; catalog warm 304 cheap; auth/me ≤~0.2s TS; static repeat 304 or equivalent cache hit); document any miss
- **guardrail** — change=none; do not edit hyper-opt / map / filter claimed paths; never-submit; no secrets / real PII
- **repeat** — Pi loopback + Tailscale curl with throwaway portal cookie; compare to `attempts/portal-blazing-fast-audit/speed-cuts-batch-2026-12-04-cursor:grok47.md`

## Change

none

## Evidence

partial. Perf bands held or improved vs blaze-1; clear keep-alive auth poison found (fork). Guardrail: held (measure-only).

Verdict: partial. smoke_vs_blaze1 → jobs80 warm 0.05–0.06s / 11.6KB gzip (better than 0.24s/12.8KB); catalog 1.11MB gzip / 6.42MB decoded; 304s cheap; first-paint needles true. failed: HTTP/1.1 keep-alive poisoned `_cached_portal_user` (Serve unauth leaked prior session). next: fix-keepalive-auth-poison-2026-12-04-cursor-grok47-qa4.

## Results (immutable)

Measured 2026-12-04 during/after server+client hyper-opt deploys (blaze-2 stamp live mid-run). Throwaway portal user cleaned. Peers caused repeated Tailscale **502** / web restarts (`started_at` jumped ~12:14–12:15Z).

### blaze-1 baseline (speed-cuts-batch)

| metric | blaze-1 |
|--------|---------|
| jobs?limit=80 warm | 0.24s / 12.8KB gzip |
| catalog gzip / decoded | 1.10MB / 6.37MB |
| auth/me loopback | ~0.01s |
| static | ETag + must-revalidate |

### Loopback (stable window, authenticated throwaway)

| path | result |
|------|--------|
| `/api/u/auth/me` | 0.007–0.020s / 200 / 164B |
| `/api/u/jobs?queue=open&limit=80` first/warm | **0.048–0.061s** / 200 / **11586B gzip** / 80 jobs total=8432 |
| jobs If-None-Match | **304** 0.014–0.022s |
| `/api/u/catalog?region=all` warm | TTFB 0.010–0.012s total 0.039–0.059s / **1112921B gzip** / decoded **6422328** / n=8432 |
| catalog 304 | **0.010s** |
| `/portal.js` | 31230B gzip; 304 0.002–0.003s (pre-blaze-2 long-cache flip) |
| first-paint needles | `fetchOpenPageFirstPaint`, `PAGE_SIZE`, `ensureJdTools`, `catalogPartial`, `syncAll` all **True** |
| HTML stamps | `blaze-1` present; later live URL `v=blaze-2` (client hyper-opt) |

Earlier post-restart coldish jobs_first was **2.019s** (catalog adopt) then warm 0.09–0.10s — expected after peer restart, not a warm-path regression.

### Tailscale (warm, after catalog hot)

| path | result |
|------|--------|
| portal.html | ~0.09–0.15s / ~6.6KB gzip |
| portal.js stamped | ~0.12–0.19s / 31230B gzip; CC became `public, max-age=31536000, immutable` (no ETag; query-bust OK) |
| auth/me | ~0.10s |
| jobs80 | **0.15–0.18s** / 11586B gzip |
| jobs 304 | ~0.12–0.17s |
| catalog 200 | TTFB ~0.12s total **0.46–0.79s** (wire 1.11MB) |
| catalog 304 | ~0.10–0.11s |

### Issues found (measure)

1. **P0 keep-alive auth poison** — HTTP/1.1 Handler reused `_cached_portal_user` across requests. Loopback proof: auth 200 then empty/bogus Cookie on same connection still 200 same user; fresh TCP 401. Tailscale Serve multiplex showed unauth `/api/u/auth/me`, `/api/u/jobs`, `/api/u/state` returning another session's private JSON. Fix forked (hyper-opt claims closed by then).
2. Deploy churn — intermittent **502** while peers restarted web (~minutes).
3. Stamp drift — `speed=blaze-1` → live `v=blaze-2` mid-QA (expected client hyper-opt); first-paint path still present.
4. Static cache model change — stamped assets moved to long `immutable` without ETag (OK with `?v=` bust; curl INM no longer 304).

### Perf vs blaze-1

No warm-path perf regression. jobs80 wire gzip held (~11.6KB vs 12.8KB) and faster; catalog size held (~1.11MB / 6.42MB).

## Addendum

- 2026-12-04T12:18Z — forked fix-keepalive-auth-poison; measure left partial on security finding only.
