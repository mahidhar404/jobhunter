# best-of-three-2026-12-01-cursor-portal

- **owner** — cursor:portal
- **status** — closed
- **parent** — none
- **type** — change
- **files** — `dashboard/portal_catalog.py`, `dashboard/http_portal.py`, `dashboard/user_portal_db.py`, `dashboard/portal_standalone.py` (new), `dashboard/test_portal_unified.py` (new), `dashboard/server.py` (surgical: portal mount + RBAC only), `dashboard/static/app.js` (surgical: theme sync only)
- **since** — 2026-12-01T06:55-05:00

## Intent

One mounted User Portal (Competitor B base) that also carries C's strict read-only `jobs.db` access + standalone runner and A's default-deny RBAC, dual IP/email rate limit, and paginated per-query ETag, with zero loss of the uncommitted OmniDex work.

## Hypothesis

If B's `http_portal` / `portal_catalog` / `user_portal_db` become the only mounted portal, with C's `mode=ro` + `query_only` + `mmap_size=0` catalog reader, a C-style standalone runner, and A's RBAC / dual rate limit / pagination merged in, then `dashboard/test_portal_unified.py` passes (0 failures) and the 5 existing suites stay at 112 passed / 0 failed, without breaking never-submit or the owner OmniDex routes.

## Metric

- **name** — pytest failures across `test_portal_unified.py` + 5 required suites; node JS checks exit code
- **baseline** — required 5 suites: 112 passed, 0 failed (2026-12-01 06:52). `test_portal_unified.py` does not exist. Current `server.py` mounts all three portals; a logged-in B portal user's `POST /api/u/jobs/<id>/status` gets 403 from the `parts[:2] != ["api","portal"]` gate (bug).
- **target** — 0 failures, all new unified tests pass, JS `node -c` + 2 node tests exit 0; benchmark lines printed (cold build ms, warm hit ms, 304 ms, WAL FULL write ms, chmod 444 proof)
- **guardrail** — owner OmniDex routes unchanged (test_http_routes / test_route_auth_matrix / test_dashboard_auth / test_system_health / test_status_single_row stay green); portal code never opens `jobs.db` RW; no portal user can mutate `jobs.status`; no autofill / poll / PartyRock / LinkedIn code touched
- **repeat** — `.venv/bin/python -m pytest -q -s dashboard/test_portal_unified.py dashboard/test_system_health.py dashboard/test_dashboard_auth.py dashboard/test_route_auth_matrix.py dashboard/test_http_routes.py dashboard/test_status_single_row.py`; `node -c dashboard/static/theme.js && node -c dashboard/static/portal.js && node -c dashboard/static/app.js && node dashboard/test_non_us_location.js && node dashboard/test_source_filter_catalog.js`

## Change

B is the single mounted portal; C and A features merged into B's modules.

- `portal_catalog.py` (C): `connect_jobs_db_ro` = URI `file:…?mode=ro` + `PRAGMA query_only=ON` + `mmap_size=0`; own public-columns-only SQL (`read_public_jobs_ro`, `read_revision_ro`) replaces `jobs_db.list_stamps`; `PortalCatalogCache(jobs_db_path=…)`; pagination adds `has_more` / `next_offset` (A).
- `user_portal_db.py` (A): `AuthRateLimiter.check_dual` — IP + normalized-email sliding windows checked atomically, nothing recorded on reject.
- `http_portal.py` (A): dual limits on register (IP 10 / email 3 per 600 s), login (IP 20 / email 8 per 60 s), verify GET+POST (IP 20 / 60 s), `429` + `Retry-After` + `scope`; `X-Forwarded-For` trusted only from a loopback peer; `is_portal_allowed_path(parts, method)` default-deny — mutations allowed on `/api/u/*` only.
- `server.py` (surgical): removed the A (`users_portal_http`) and C (`portal_app`) mounts/imports; `do_POST` gate now B's method-aware RBAC (fixes portal users' own `/api/u/*` writes being 403'd by the old `!= ["api","portal"]` gate); DELETE gate passes `method="DELETE"`; `/api/u/*` bodies > 64 KiB → 413. No other server lines touched.
- `portal_standalone.py` (C, new): isolated `ThreadingHTTPServer` wrapping `http_portal` + `portal_catalog` + `user_portal_db`; only `/`, `/portal`, `/app`, `/api/u/*`, theme/portal assets; everything else 404; same-origin check.
- `static/app.js` (surgical): `toggleTheme` delegates to `JHTheme.set`; listens to `jh-theme-change` so cross-tab sync updates the OmniDex button.
- `test_portal_unified.py` (new): 9 tests.

A/C modules (`users_db.py`, `users_portal_http.py`, `portal_app.py`, `portal_db.py`, `static/user_portal.*`) left on disk unmounted; trashing them needs Yogesh's OK.

## Evidence

Verdict: pass. pytest failures across unified + 5 required suites: baseline 112 passed / 0 failed (unified absent) → 121 passed / 0 failed (target 0 failures). JS checks exit 0. Guardrail: held (owner suites green; chmod 444 jobs.db sha256 unchanged; portal writes never touch jobs.db).

## Results (immutable)

Command: `.venv/bin/python -m pytest -q dashboard/test_portal_unified.py dashboard/test_system_health.py dashboard/test_dashboard_auth.py dashboard/test_route_auth_matrix.py dashboard/test_http_routes.py dashboard/test_status_single_row.py` → `121 passed in 4.23s`.

JS: `node -c theme.js / portal.js / app.js` ok; `node dashboard/test_non_us_location.js` → `ok: non-US location`; `node dashboard/test_source_filter_catalog.js` → `ok: source filter catalog stable at 26`.

Benchmarks (Mac, 2000-row dummy fixture jobs.db, chmod 444):
- chmod 444 proof: sha256 unchanged, `query_only=1`, `mmap_size=0`, `UPDATE` → `attempt to write a readonly database`, wal_bytes=0
- cold catalog build (RO SQL + project + json + gzip): 60.98 ms (1,026,153 B json → 34,784 B gzip)
- warm pre-gzipped hit (HTTP route incl. session resolve): median 0.709 ms, p95 0.952 ms; 0 `json.dumps` / 0 `gzip.compress` (patched to raise)
- catalog ETag 304: median 0.731 ms, 0 body bytes; `/api/u/jobs` paginated ETag 304: 1.683 ms
- single-row WAL `synchronous=FULL` status write (HTTP route): median 1.497 ms, p95 1.717 ms

Regression sweep (each test file that loads server.py / portal modules, 180 s timeout): 51/55 files pass. Not caused by this node, all reproduced against the pre-edit `server.py` rebuilt from `git diff` in a /tmp symlink tree: `test_jobs_export.py` 2 failed (401 on export routes); `test_discovery_backfill_jd_skip.py`, `test_discovery_parallel_speedups.py`, `test_discovery_startup_recovery.py` time out at 180 s.

Competitor suites: `test_portal_b.py` 8/8 pass. `test_portal.py` (C) 2 fail (both failed at baseline too). `test_users_portal.py` (A) 1 fail: `test_strict_rbac_separation_and_redirects` asserts A's now-unmounted `/api/portal/*` + `/portal/login` routes (superseded by design).

## Addendum

- `2026-12-01T12:11-05:00` **Pi deploy & live verification:** Trashed 8 unmounted Competitor A/C files locally (`63 passed` in `test_portal_unified.py`, `test_system_health.py`, `test_status_single_row.py`, `test_ats_board_activity.py`). Diffed all 9 modified target files against `/home/yoges/job-hunter-staging` on Pi (`yoges@100.126.51.72`); preserved Pi-only `.login-brand`, Orbitron font, and `omnidex-beta.js` in merged `dashboard/static/login.html` (zero Pi-only routes or satellite files lost). Backed up all 9 overwritten Pi files to `/home/yoges/backup-unified-deploy-20261201-121022/`. Deployed 18 exact files (Unified User Portal + Dark/Light Mode, single-row status update fix, `ats_board_activity.json` batching). `py_compile` passed on all 10 deployed `.py` files. Restarted `jobhunter-prod.service` once; live checks on `127.0.0.1:8788`: `GET /`, `/portal`, `/theme.css`, `/theme.js`, `/portal.css`, `/portal.js`, `/api/jobs?queue=open&limit=5` (5 returned, 11,997 total) all HTTP 200; `GET /api/system-health?fresh=1` HTTP 200, `db_integrity` pass (`PRAGMA quick_check: ok`), `fail_count: 0`, `score: 90` (`amber` solely from transient post-restart `pi_thermal max_temp_c=76.6`); `jobhunter-prod` and `jobhunter-linkedin-chrome` both `active`; `26/26` poll sources enabled.
