# measure-post-qa-retest-2026-12-04-cursor-grok47-perf

- **owner** — cursor:grok47-perf
- **status** — closed
- **parent** — fix-keepalive-auth-poison-2026-12-04-cursor-grok47-qa4
- **type** — measure
- **files** — none
- **since** — 2026-12-04T07:23:00-05:00

## Intent

Retest blazing-fast Pi timings after recent QA deploys against blaze-1 and server-hyper baselines.

## Hypothesis

If we re-time auth/me, jobs?limit=80, catalog warm/304, HTML gzip, and stamp poll on live Pi after QA deploys, then warm-path numbers still meet blaze-1/server-hyper bands (or clear regressions are named) without product edits.

Belief this fork changes: n/a — post-deploy retest measure.

## Metric

- **name** — smoke_vs_blaze1_post_qa
- **baseline** — blaze-1: jobs80 warm 0.24s/12.8KB gzip; catalog ~1.10MB gzip; auth/me loopback ~0.01s / TS ~0.13s. server-hyper: jobs warm 0.051s / 11.6KB; jobs 304 0.013s; catalog first/304 0.012/0.0055s. Prior smoke: jobs80 0.05–0.06s / 11.6KB; catalog 1.11MB; stamp idle ≤12 req/h
- **target** — no clear regression: jobs80 warm ≤0.5s with gzip; catalog warm 304 cheap; auth/me ≤~0.2s TS; HTML gzip; stamp 304 cheap / body off idle path
- **guardrail** — change=none; no scorecard file edits; never-submit; no secrets/PII in results
- **repeat** — Pi loopback + Tailscale curl with throwaway portal cookie; compare tables in this node Results

## Change

none

## Evidence

partial. Most blaze-1 bands held; jobs warm cache-hit ~0.11s (under 0.5s) but multi-second spikes under poll rev churn named as SWR lock-waiter gap. Guardrail: held (measure-only).

Verdict: partial. smoke_vs_blaze1_post_qa → auth/me, catalog gzip/304 (stable), HTML gzip, stamp 304 held; failed: jobs/catalog request threads can sync-rebuild 2–4s when queued behind `_build_lock` during rev churn. next: fix-swr-build-lock-waiter-2026-12-04-cursor-grok47-perf.

## Results (immutable)

Measured 2026-12-04 ~12:23–12:25Z on Pi `jobhunter-prod` (build started_at 2026-12-04T12:18:56Z). Throwaway portal user (cleaned after). Active poll: catalog_rev 44131→44146 in minutes; load avg ~4.5–5.5.

### Baselines

| metric | blaze-1 | server-hyper | prior smoke (qa4) |
|--------|---------|--------------|-------------------|
| jobs?limit=80 warm | 0.24s / 12.8KB gzip | 0.051s / 11.6KB | 0.048–0.061s / 11.6KB |
| jobs 304 | — | 0.013s | 0.014–0.022s |
| catalog gzip / decoded | 1.10MB / 6.37MB | — | 1.11MB / 6.42MB |
| catalog warm / 304 | — | 0.012 / 0.0055s | 0.039–0.059 / 0.010s |
| auth/me loopback | ~0.01s | — | 0.007–0.020s |
| stamp idle | — | — | ≤12 req/h (portal-live-4) |

### Loopback (stable / cache=hit)

| path | result |
|------|--------|
| `/api/u/auth/me` | 0.007–0.052s / 200 / 177B; **304** 0.007–0.012s |
| `/api/u/jobs?limit=80` warm cache=hit | **0.104–0.128s** p50 **0.112s** / **~11.6KB gzip** / 80 jobs total≈8437–8438 |
| jobs 304 (stable etag) | **304** 0.009–0.011s (occasional 0.225s under load) |
| `/api/u/catalog?region=all` warm | 0.010–0.056s / **~1.114MB gzip** / decoded **~6.43MB** / n≈8437 |
| catalog 304 (stable) | **304** 0.006–0.015s |
| `/api/u/stamp` | 0.010–0.054s / 130B; **304** 0.008–0.031s (8/8 when stable) |
| `/portal` HTML | **6588B gzip**; stamps blaze-1/2/3 + portal-live-4 + blaze-4 asset query |
| portal.js | 31586B gzip; INM **304** 0.004s when etag parsed |
| first-paint needles | fetchOpenPageFirstPaint, PAGE_SIZE, ensureJdTools, catalogPartial, syncAll, `/api/u/stamp`, LIVE_SYNC all True |

### Loopback under poll rev churn (regression)

| path | result |
|------|--------|
| jobs warm spikes | **2.2–4.1s** for several consecutive requests while scrape/poll held load≈5 and rev advanced |
| then settled | 0.12s once snapshot adopted |
| stamp during churn | intermittent 200 (etag advances with catalog_rev) — expected |

Root cause named: `get_snapshot` SWR only before `_build_lock`. Waiters that queued during a sync `_project_all_jobs` re-enter cold path for a newer rev and sync-rebuild again instead of serving the just-adopted stale snapshot + bg rebuild.

### Tailscale (warm)

| path | result |
|------|--------|
| portal.html | 0.10–0.12s / **6588B gzip** |
| auth/me | 0.10–0.27s; 304 present (TTFB noisy under load 1.3–2.7s) |
| jobs80 | 0.20–0.36s / 11592B gzip; **304** ~0.10–0.11s |
| catalog 200 | TTFB ~0.10–0.26s total **0.41–0.78s** / 1.11MB gzip |
| catalog 304 | **304** 0.13–0.81s (load noise) |
| stamp | 0.20s; 304 then 200 when rev bumped mid-poll |

### Perf vs baselines

- blaze-1 warm bands: **held** (jobs ≪0.5s when stable; gzip sizes held; HTML gzip; auth/me OK).
- server-hyper / prior smoke warm jobs ~0.05s: **partial miss** — stable ~0.11s under concurrent poll CPU; multi-second spikes = clear SWR waiter bug.

## Addendum

- 2026-12-04T07:26-05:00 — forked fix-swr-build-lock-waiter for `_build_lock` SWR re-check.
