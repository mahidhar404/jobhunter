# fix-swr-build-lock-waiter-2026-12-04-cursor-grok47-perf

- **owner** — cursor:grok47-perf
- **status** — closed
- **parent** — measure-post-qa-retest-2026-12-04-cursor-grok47-perf
- **type** — change
- **files** — `dashboard/portal_catalog.py`, `dashboard/test_portal_unified.py`
- **since** — 2026-12-04T07:26:30-05:00

## Intent

Stop `_build_lock` waiters from sync-rebuilding on a newer revision when a stale snapshot is already available.

## Hypothesis

If `get_snapshot` re-checks SWR after acquiring `_build_lock` (serve `_current_rev` snapshot + background rebuild instead of another `_project_all_jobs`), then concurrent jobs under rev churn stay ≪1s without breaking exact-hit/304/gzip guards.

Belief this fork changes: SWR applied only before the build lock; lock waiters still sync-rebuild.

## Metric

- **name** — jobs_warm_under_churn_s
- **baseline** — observed 2.2–4.1s consecutive spikes on Pi during poll rev churn
- **target** — after fix: unit test proves lock-waiter returns stale without extra sync build; Pi warm jobs p50 ≤0.25s and no multi-second spike streak in a 20-sample window during live poll
- **guardrail** — never-submit; no scorecard edits; no portal.js; 304/gzip still correct
- **repeat** — `pytest dashboard/test_portal_unified.py::test_catalog_swr_build_lock_waiter -q`; Pi urllib jobs×20 after surgical deploy

## Change

`portal_catalog.py`: extract `_serve_stale`; after acquiring `_build_lock`, re-check SWR when `_current_rev != rev` and a snapshot exists — return stale + bg rebuild instead of chaining `_project_all_jobs`. Test `test_catalog_swr_build_lock_waiter`. Surgical Pi deploy of `portal_catalog.py` only.

## Evidence

pass. jobs_warm_under_churn_s: unit waiter SWR with builds==1; Pi post-deploy jobs×25 p50 0.093s max 0.16s gt0.5=0; churn sample jobs 0.05–0.17s across rev 44149→44150; final×20 p50 0.124s max 0.795s (single post-restart) gt1=0. 304/gzip held. Guardrail: held (no scorecard/portal.js).

Verdict: pass. jobs_warm_under_churn_s 2.2–4.1s spikes → no multi-second streak (p50≤0.25s). Guardrail: held.

## Results (immutable)

### Unit

`pytest dashboard/test_portal_unified.py::test_catalog_swr_build_lock_waiter ::test_catalog_swr_rev_memo_and_http11 ::test_list_apis_gzip_and_304_content_length` → **3 passed**.

### Pi deploy

- md5 `portal_catalog.py` Mac↔Pi MATCH `2b568e89821c7b42e5b5762c3857dbb9`
- `_serve_stale` / `stale_after_wait` present on Pi after peer web restart

### Pi loopback after fix (quiet, load≈1.5)

| sample | jobs warm |
|--------|-----------|
| ×25 | min 0.085 / p50 **0.093** / p90 0.108 / max **0.160**; gt0.5=0 gt1=0; cache=hit; ~11.6KB gzip |
| me / 304 | 0.048s / **0.010s** |
| stamp / 304 | 0.053s / **0.006s** |
| catalog / 304 | 0.013s / **1.114MB gzip** / **0.004s** |

### Pi under rev bump (44149→44150)

Interleaved jobs+stamp: jobs **0.052–0.173s** (no multi-second spike) while rev advanced. Mid-run peer restart caused ConnectionReset/502 (unrelated).

### Pi final×20 (after peer restart 12:27:49Z)

jobs p50 **0.124s** max 0.795s (1 sample >0.5 during settle) gt1=0; jobs 304 **0.005–0.008s**; catalog 304 **0.005s**; stamp 304 **0.005s**; HTML gzip on.

### Tailscale final

| path | result |
|------|--------|
| auth/me | 0.09–0.14s |
| jobs80 | 0.15–0.27s / 11599B gzip; 304 ~0.10–0.12s |
| catalog | total ~0.38s / 1.11MB gzip; 304 ~0.09s |
| stamp / 304 | ~0.10s / ~0.13s |
| HTML | ~0.13s / ~6.7KB gzip |

Throwaway sessions logged out; no secrets in results.

## Addendum
