# tab-counts-cart-2026-11-24-grok2

- **owner** — cursor:grok/2
- **status** — open
- **parent** — none
- **type** — change
- **files** — dashboard/jobs_store.py, dashboard/jobs_list.py, dashboard/http_jobs.py, dashboard/static/app.js, dashboard/static/index.html, dashboard/test_jobs_list_perf.py, dashboard/test_dashboard_bugs.py, dashboard/test_jobs_paging.js
- **since** — 2026-11-24T12:00-05:00

## Intent

Fix tab badge zeros for inactive queues and add an In Progress cart dossier action.

## Hypothesis

If SQL counts hydrate synchronously on stamp list miss and cached bodies get memo-injected counts, then tab badges stay correct without re-fetching each queue tab.

## Metric

- **name** — multi-queue counts in one GET body
- **baseline** — first GET could return all-zero counts while memo empty; inactive tabs showed 0
- **target** — `counts.open` and `counts.applied` both reflect SQL in one response; cart sets `resume_ready`
- **guardrail** — never-submit, no autofill changes
- **repeat** — `dashboard/test_jobs_list_perf.py` stamp count tests; Pi `curl /api/jobs?limit=1&queue=open`

## Change

- `jobs_store._stamp_jobs_list_page`: synchronous `count_jobs_by_queue` on cold memo; `stamp_queue_counts_snapshot` + `merge_store_counts_into_payload`
- `jobs_list`: inject memo counts on cache hits; `unchanged` payloads include counts
- `app.js`: `mergeJobsListCounts` lossless client merge; cart button + `cartJobToProgress` → POST `/cart`
- `http_jobs._handle_cart`: parks Open → `resume_ready`

## Evidence

pass. Mac: `test_stamp_counts_refresh_replaces_zero_cache`, `test_jobs_paging.js`. Pi cold GET `queue=open`: open=10803 applied=57 deleted=25014 on first body. Guardrails: no autofill paths touched.

## Results

### Before

- Tab badges used per-queue cached bodies with all-zero `counts` until visiting that tab (stamp-counts async warm-up).
- Pi first `curl /api/jobs?limit=1&queue=open` could return six zeros.
- Dossier had Mark applied only; no cart to park Open jobs in In Progress.

### After

- Server always attaches SQL memo counts on stamp miss and re-injects on list cache hits / `unchanged` polls.
- Client refuses to downgrade a warm badge to zero from a partial stamp body.
- Cart icon (left of Finish/Mark applied) POSTs `/api/jobs/<id>/cart` → `resume_ready`.

Verdict: **pass**. Metric: Pi first GET counts `open=10803`, `applied=57` same response.