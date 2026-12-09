# Portal QA — performance + regression smoke

- **question** — Do live Pi portal timings still meet blaze-1 numbers for jobs?limit=80, catalog warm/304, first-paint path, auth/me, and repeat static cache while hyper-opt peers deploy?
- **success** — smoke_metrics table vs blaze-1; flag regressions (jobs80 warm >0.5s or no gzip, catalog warm 200 ≫~0.1s TS / miss 304, auth/me ≫~0.15s TS, static repeat misses cache/304); clear breakages fixed only in free files
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; no secrets; do not edit paths on open hyper-opt / map / filter claims while those claims are open; measure-first; fix only clear breakages in free files
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-04T07:12:44-05:00` **open** `cursor:grok47-qa4` node `measure-blaze1-smoke-2026-12-04-cursor-grok47-qa4` parent `none` files: `none`
- `2026-12-04T07:17:52-05:00` **closed** `cursor:grok47-qa4` node `measure-blaze1-smoke-2026-12-04-cursor-grok47-qa4` evidence `partial`
- `2026-12-04T07:17:52-05:00` **open** `cursor:grok47-qa4` node `fix-keepalive-auth-poison-2026-12-04-cursor-grok47-qa4` parent `measure-blaze1-smoke-2026-12-04-cursor-grok47-qa4` files: `dashboard/http_portal.py`, `dashboard/server.py`, `dashboard/portal_standalone.py`, `dashboard/test_portal_account_safety.py`
- `2026-12-04T07:19:00-05:00` **closed** `cursor:grok47-qa4` node `fix-keepalive-auth-poison-2026-12-04-cursor-grok47-qa4` evidence `pass`
- `2026-12-04T07:23:00-05:00` **open** `cursor:grok47-perf` node `measure-post-qa-retest-2026-12-04-cursor-grok47-perf` parent `fix-keepalive-auth-poison-2026-12-04-cursor-grok47-qa4` files: `none`
- `2026-12-04T07:26:30-05:00` **closed** `cursor:grok47-perf` node `measure-post-qa-retest-2026-12-04-cursor-grok47-perf` evidence `partial`
- `2026-12-04T07:26:30-05:00` **open** `cursor:grok47-perf` node `fix-swr-build-lock-waiter-2026-12-04-cursor-grok47-perf` parent `measure-post-qa-retest-2026-12-04-cursor-grok47-perf` files: `dashboard/portal_catalog.py`, `dashboard/test_portal_unified.py`
- `2026-12-04T07:30:30-05:00` **closed** `cursor:grok47-perf` node `fix-swr-build-lock-waiter-2026-12-04-cursor-grok47-perf` evidence `pass`

## measure-blaze1-smoke-2026-12-04-cursor-grok47-qa4

- **status** — closed
- **owner** — cursor:grok47-qa4
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Record live Pi smoke numbers vs blaze-1 and name any regressions without fighting hyper-opt open claims.
- **hypothesis** — If we time `/api/u/jobs?limit=80`, catalog warm/304, first-paint path, `/api/u/auth/me`, and repeat static asset cache on Pi (throwaway session) against blaze-1 baselines, then regressions are flaggable without product edits.
- **metric** — smoke_vs_blaze1; multi-metric TTFB/total/bytes/status; baseline blaze-1 (jobs80 warm 0.24s/12.8KB gzip; catalog gzip ~1.10MB; auth/me ~0.01s loopback / ~0.13s TS; static cacheable); target no clear regression vs those bands; guardrail change=none, no hyper-opt file edits while claimed
- **change** — none
- **evidence** — partial — warm perf held/improved; P0 keep-alive auth poison found
- **results** — `attempts/portal-qa-perf/measure-blaze1-smoke-2026-12-04-cursor-grok47-qa4.md` section Results
- **documents** — `attempts/portal-qa-perf/measure-blaze1-smoke-2026-12-04-cursor-grok47-qa4.md`
- forked-by: `fix-keepalive-auth-poison-2026-12-04-cursor-grok47-qa4`

## fix-keepalive-auth-poison-2026-12-04-cursor-grok47-qa4

- **status** — closed
- **owner** — cursor:grok47-qa4
- **files** — `dashboard/http_portal.py`, `dashboard/server.py`, `dashboard/portal_standalone.py`, `dashboard/test_portal_account_safety.py`
- **parent** — measure-blaze1-smoke-2026-12-04-cursor-grok47-qa4
- **type** — change
- **intent** — Stop HTTP/1.1 keep-alive from leaking the previous request's portal user across Cookie changes.
- **hypothesis** — If portal user memo is cookie-keyed and cleared each handle_one_request, then auth→empty/bogus Cookie on one connection returns 401 without breaking guards.
- **metric** — keepalive_auth_isolation; baseline poison 200/200/200; target 200/401/401 + pytest pass; guardrail never-submit
- **change** — cookie-keyed memo + clear_portal_user_request_cache on each request; Pi surgical deploy
- **evidence** — pass — Pi r1=200 r2=401 r3=401; TS unauth 401; 5 tests passed
- **results** — `attempts/portal-qa-perf/fix-keepalive-auth-poison-2026-12-04-cursor-grok47-qa4.md` section Results
- **documents** — `attempts/portal-qa-perf/fix-keepalive-auth-poison-2026-12-04-cursor-grok47-qa4.md`

## measure-post-qa-retest-2026-12-04-cursor-grok47-perf

- **status** — open
- **owner** — cursor:grok47-perf
- **files** — none
- **parent** — fix-keepalive-auth-poison-2026-12-04-cursor-grok47-qa4
- **type** — measure
- **intent** — Retest blazing-fast Pi timings after recent QA deploys against blaze-1 and server-hyper baselines.
- **hypothesis** — If we re-time auth/me, jobs?limit=80, catalog warm/304, HTML gzip, and stamp poll on live Pi after QA deploys, then warm-path numbers still meet blaze-1/server-hyper bands (or clear regressions are named) without product edits.
- **metric** — smoke_vs_blaze1_post_qa; multi-metric TTFB/total/bytes/status; baseline blaze-1 + server-hyper + prior smoke; target no clear regression; guardrail change=none, no scorecard edits
- **change** — none
- **evidence** — partial — blaze-1 bands held when stable; SWR lock-waiter sync spikes under poll churn
- **results** — `attempts/portal-qa-perf/measure-post-qa-retest-2026-12-04-cursor-grok47-perf.md` section Results
- **documents** — `attempts/portal-qa-perf/measure-post-qa-retest-2026-12-04-cursor-grok47-perf.md`
- forked-by: `fix-swr-build-lock-waiter-2026-12-04-cursor-grok47-perf`

## fix-swr-build-lock-waiter-2026-12-04-cursor-grok47-perf

- **status** — open
- **owner** — cursor:grok47-perf
- **files** — `dashboard/portal_catalog.py`, `dashboard/test_portal_unified.py`
- **parent** — measure-post-qa-retest-2026-12-04-cursor-grok47-perf
- **type** — change
- **intent** — Stop `_build_lock` waiters from sync-rebuilding on a newer revision when a stale snapshot is already available.
- **hypothesis** — If get_snapshot re-checks SWR after acquiring `_build_lock`, then concurrent jobs under rev churn stay ≪1s without breaking guards.
- **metric** — jobs_warm_under_churn_s; baseline 2.2–4.1s spikes; target unit stale≪50ms + Pi p50≤0.25s no multi-s streak; guardrail no scorecard/portal.js
- **change** — `_serve_stale` + SWR re-check after `_build_lock`; test + Pi surgical deploy
- **evidence** — pass — unit builds==1; Pi jobs p50 0.093–0.124s, no multi-s streak; 304/gzip held
- **results** — `attempts/portal-qa-perf/fix-swr-build-lock-waiter-2026-12-04-cursor-grok47-perf.md` section Results
- **documents** — `attempts/portal-qa-perf/fix-swr-build-lock-waiter-2026-12-04-cursor-grok47-perf.md`

## Addendum — post-QA blazing-fast retest (cursor:grok47-perf)

### Metrics vs blaze-1 / server-hyper

| metric | blaze-1 | server-hyper | prior smoke (qa4) | post-QA (before fix) | post-fix (Pi loopback) | Tailscale post-fix |
|--------|---------|--------------|-------------------|----------------------|-------------------------|---------------------|
| auth/me | ~0.01s lb | — | 0.007–0.020s | 0.007–0.052s; 304 ok | 0.048s; 304 **0.004–0.010s** | 0.09–0.14s |
| jobs?limit=80 warm | 0.24s / 12.8KB gzip | **0.051s** / 11.6KB | 0.05–0.06s / 11.6KB | stable ~0.11s; **spikes 2.2–4.1s** under poll churn | p50 **0.093–0.124s** / ~11.6KB gzip; max≤0.80s settle; **no multi-s streak** | 0.15–0.27s / 11.6KB |
| jobs 304 | — | 0.013s | 0.014–0.022s | 0.009–0.011s stable | **0.005–0.008s** | ~0.10–0.12s |
| catalog warm gzip | 1.10MB / 6.37MB | 0.012s | 1.11MB / 6.42MB; 0.04–0.06s | ~1.11MB / 6.43MB; 0.01–0.06s | 0.012–0.013s / **~1.11MB** | ~0.38s total |
| catalog 304 | — | 0.0055s | 0.010s | 0.006–0.015s stable | **0.004–0.005s** | ~0.09s |
| HTML gzip | — | — | ~6.6KB | **6588B gzip** | gzip on | ~6.7KB gzip |
| stamp poll | — | — | portal-live-4 ≤12 req/h | 130B; 304 when stable | 304 **0.005–0.006s** | ~0.10s / 304 ~0.13s |

### Fix shipped

SWR re-check after `_build_lock` in `dashboard/portal_catalog.py` (waiters no longer chain sync `_project_all_jobs`). Scorecard files untouched.

## Stopped

- 2026-12-04 — done — post-QA retest: blaze-1 bands held; SWR lock-waiter spikes fixed + verified on Pi
