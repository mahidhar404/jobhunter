# api-etag-2026-12-01-grok

- **owner** — cursor:grok-etag
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/http_system_health.py, dashboard/http_jobs.py, dashboard/http_ops.py, dashboard/static/app.js, dashboard/test_http_caching.py, dashboard/test_jobs_list_perf.py, dashboard/test_dashboard_bugs.py
- **since** — 2026-12-01T12:21-05:00

## Intent

`/api/system-health` and `/api/status` revalidate with an ETag, and `/api/jobs`, `/api/status`, and `/api/system-health` send private must-revalidate caching headers.

## Hypothesis

If those GET responses send `ETag`, `Cache-Control: private, max-age=0, must-revalidate`, and `Vary: Accept-Encoding, Cookie`, and a matching `If-None-Match` returns 304 with an empty body, and the status poll drops `cache: "no-store"`, then conditional requests succeed and `fresh=1` still collects, without failing the named pytest files or `node -c`.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — ETag present on system-health and status; 304 empty body on If-None-Match; private Cache-Control and Vary on jobs, status, and system-health; status poll without no-store
- **baseline** — system-health has no ETag; status poll uses cache no-store
- **target** — matching If-None-Match is 304 with `body_bytes == b""`; the three routes send the cache headers; pytest exit 0; `node -c dashboard/static/app.js` exit 0
- **guardrail** — fresh=1 still calls `collect_system_health(use_cache=False)` and the payload still carries `integrity_ok`; jobs single-row status writes unchanged; never submit, never CAPTCHA, never guess EEO, dummy autofill only
- **repeat** — `.venv/bin/python -m pytest -q dashboard/test_http_caching.py dashboard/test_system_health.py dashboard/test_status_single_row.py dashboard/test_http_routes.py` and `node -c dashboard/static/app.js`

## Change

ETag plus `Cache-Control: private, max-age=0, must-revalidate` and `Vary: Accept-Encoding, Cookie` on GET `/api/system-health`, GET `/api/status`, and GET/HEAD `/api/jobs`. A matching If-None-Match on health and status (and the existing jobs match) returns 304 with `body_bytes == b""`. `fresh=1` still calls `collect_system_health(use_cache=False)` before the ETag is taken. `pollStatus` dropped `cache: "no-store"` and returns on 304. Jobs single-row status writes were not edited.

## Evidence

pass. Named pytest 76 passed, exit 0. `node -c dashboard/static/app.js` exit 0. Baseline (no system-health ETag; status poll `no-store`) → ETag and empty 304 body. Guardrail: held (`fresh=1` observed `use_cache=False`; 200 payload still has `integrity_ok`).

Verdict: pass. ETag 304 empty body and cache headers absent → present (target pytest exit 0 and node -c exit 0). Guardrail: held.

## Results (immutable)

2026-12-01T12:26-05:00 `.venv/bin/python -m pytest -q dashboard/test_http_caching.py dashboard/test_system_health.py dashboard/test_status_single_row.py dashboard/test_http_routes.py` → `76 passed in 0.68s`, exit 0. `node -c dashboard/static/app.js` exit 0. `test_system_health_fresh_still_collects_and_keeps_integrity` saw `use_cache=False` twice (second call 304, empty body) and `integrity_ok` true on the 200. `test_status_etag_304_and_guest_owner_differ` 304 `body == b""`.

## Addendum
