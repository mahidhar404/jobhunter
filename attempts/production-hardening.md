# Production hardening — HTTP security headers

- **question** — Can every dashboard response send company security headers and HTTPS-aware session cookies without breaking OmniDex or the user portal?
- **success** — pytest failures on the four named suites from unknown (headers absent) to 0, with the security-header assertions passing
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; do not change route authorization; local only
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-01T12:17-05:00` **open** `cursor:grok-sec` node `security-headers-2026-12-01-grok` parent `none` files: `dashboard/server.py`, `dashboard/dashboard_auth.py`, `dashboard/test_security_headers.py`
- `2026-12-01T12:25-05:00` **closed** `cursor:grok-sec` node `security-headers-2026-12-01-grok` evidence `pass`
- `2026-12-01T12:18-05:00` **open** `cursor:grok-portal` node `portal-instant-paint-2026-12-01-grok` parent `none` files: `dashboard/static/portal.js`, `dashboard/http_portal.py`, `dashboard/test_portal_unified.py`
- `2026-12-01T12:20-05:00` **closed** `cursor:grok-portal` node `portal-instant-paint-2026-12-01-grok` evidence `pass`
- `2026-12-01T12:21-05:00` **open** `cursor:grok-backup` node `sqlite-online-backup-2026-12-01-grok` parent `none` files: `scripts/backup_sqlite.py`, `scripts/test_backup_sqlite.py`
- `2026-12-01T12:27-05:00` **closed** `cursor:grok-backup` node `sqlite-online-backup-2026-12-01-grok` evidence `pass`
- `2026-12-01T12:21-05:00` **open** `cursor:grok-auth` node `account-safety-2026-12-01-grok` parent `none` files: `dashboard/user_portal_db.py`, `dashboard/test_portal_account_safety.py`
- `2026-12-01T12:22-05:00` **open** `cursor:grok-etag` node `api-etag-2026-12-01-grok` parent `none` files: `dashboard/http_system_health.py`, `dashboard/http_jobs.py`, `dashboard/http_ops.py`, `dashboard/static/app.js`, `dashboard/test_http_caching.py`, `dashboard/test_jobs_list_perf.py`, `dashboard/test_dashboard_bugs.py`
- `2026-12-01T12:26-05:00` **closed** `cursor:grok-etag` node `api-etag-2026-12-01-grok` evidence `pass`
- `2026-12-01T12:28-05:00` **closed** `cursor:grok-auth` node `account-safety-2026-12-01-grok` evidence `pass`
- `2026-12-01T12:31-05:00` **open** `cursor:grok-cache` node `static-gzip-2026-12-01-grok` parent `none` files: `dashboard/http_static.py`, `dashboard/test_http_static_gzip.py`
- `2026-12-01T12:36-05:00` **closed** `cursor:grok-cache` node `static-gzip-2026-12-01-grok` evidence `pass`

## security-headers-2026-12-01-grok

- **status** — closed
- **owner** — cursor:grok-sec
- **files** — `dashboard/server.py`, `dashboard/dashboard_auth.py`, `dashboard/test_security_headers.py`
- **parent** — none
- **type** — change
- **intent** — Security headers on every Handler response; session cookies HttpOnly, SameSite=Lax, Secure only on HTTPS.
- **hypothesis** — If `security_headers` is applied from `Handler.end_headers` and cookies use `format_session_cookie`, then the four headers are present and Secure is HTTPS-only, without failing auth, route-matrix, or HTTP route tests.
- **metric** — pytest failures (count); baseline headers absent; target 0 failures; guardrail route auth unchanged
- **change** — `dashboard_auth.security_headers` plus `Handler.end_headers`; session cookies via `format_session_cookie` (Secure only on HTTPS)
- **evidence** — pass. pytest failures 0; 75 passed. Guardrail: held.
- **results** — `attempts/production-hardening/security-headers-2026-12-01-grok.md` section Results
- **documents** — `attempts/production-hardening/security-headers-2026-12-01-grok.md`

## portal-instant-paint-2026-12-01-grok

- **status** — closed
- **owner** — cursor:grok-portal
- **files** — `dashboard/static/portal.js`, `dashboard/http_portal.py`, `dashboard/test_portal_unified.py`
- **parent** — none
- **type** — change
- **intent** — Paint the signed-in user's last portal catalog and state on reload, then revalidate, and never show that snapshot to a different user.
- **hypothesis** — If the portal stores a size-bounded session snapshot keyed by user id and clears it on logout, 401, and user change, and state plus jobs responses send Vary, then a reload paints only that user's list and revalidates with If-None-Match, and pytest plus `node -c` pass, without weakening 403 default-deny.
- **metric** — portal snapshot isolation and cache validators; baseline 0 sessionStorage portal snapshots and 0 Vary headers on `/api/u/state` and `/api/u/jobs`; target both present, pytest exit 0, `node -c` exit 0; guardrail 403 default-deny
- **change** — per-user session snapshot in `portal.js`; `Vary: Cookie` on `/api/u/state` and `/api/u/jobs`; explicit private Cache-Control replaces default no-store on those JSON bodies only
- **evidence** — pass. pytest 10 passed, exit 0; `node -c dashboard/static/portal.js` exit 0. 403 default-deny held.
- **results** — `attempts/production-hardening/portal-instant-paint-2026-12-01-grok.md` section Results
- **documents** — `attempts/production-hardening/portal-instant-paint-2026-12-01-grok.md`

## sqlite-online-backup-2026-12-01-grok

- **status** — closed
- **owner** — cursor:grok-backup
- **files** — `scripts/backup_sqlite.py`, `scripts/test_backup_sqlite.py`
- **parent** — none
- **type** — change
- **intent** — Back up a live WAL SQLite database through the online backup API and fail closed when the copy is not ok.
- **hypothesis** — If the script copies only through `sqlite3.Connection.backup()`, writes a timestamped file under the given directory (refusing `data/` unless `--allow-data-dest`, and refusing `-wal`/`-shm` sources), and exits non-zero unless `PRAGMA quick_check` is `ok`, then pytest goes from a missing module to 0 failed and an uncheckpointed WAL row is in the backup, without opening the real production databases.
- **metric** — pytest exit and WAL-only row; baseline script absent; target exit 0 and row present and `quick_check` ok; guardrail temp databases only, forbidden files untouched
- **change** — `scripts/backup_sqlite.py` online backup via `Connection.backup()`; tests in `scripts/test_backup_sqlite.py`
- **evidence** — pass. pytest 4 passed, exit 0. WAL-only row present; `quick_check` ok. Guardrail: held.
- **results** — `attempts/production-hardening/sqlite-online-backup-2026-12-01-grok.md` section Results
- **documents** — `attempts/production-hardening/sqlite-online-backup-2026-12-01-grok.md`

## account-safety-2026-12-01-grok

- **status** — closed
- **owner** — cursor:grok-auth
- **files** — `dashboard/user_portal_db.py`, `dashboard/test_portal_account_safety.py`
- **parent** — none
- **type** — change
- **intent** — Canonical emails, a 10-character scrypt password floor, a database login lockout, and 14-day session expiry enforced on lookup.
- **hypothesis** — If `user_portal_db` stores emails trimmed and lowercased, rejects passwords under 10 characters while keeping scrypt, records login failures in SQLite (8 failures / 15 minutes, cleared on success), and treats sessions as expired after 14 days on lookup (deleting expired rows), then `dashboard/test_portal_account_safety.py` passes and `dashboard/test_portal_unified.py` stays green, without storing plaintext passwords.
- **metric** — pytest failures (count); baseline password floor 8, no `login_failures` table, session TTL 7 days; target 0 failures; guardrail existing auth callers and scrypt hashes
- **change** — canonical email plus COLLATE NOCASE lookup; `MIN_PASSWORD_LEN` 10 with scrypt unchanged; `login_failures` rows (8 / 15 min, cleared on success); `SESSION_TTL_S` 14 days and expired session delete on lookup
- **evidence** — pass. pytest 14 passed, 0 failed. Guardrail: held.
- **results** — `attempts/production-hardening/account-safety-2026-12-01-grok.md` section Results
- **documents** — `attempts/production-hardening/account-safety-2026-12-01-grok.md`

## api-etag-2026-12-01-grok

- **status** — closed
- **owner** — cursor:grok-etag
- **files** — `dashboard/http_system_health.py`, `dashboard/http_jobs.py`, `dashboard/http_ops.py`, `dashboard/static/app.js`, `dashboard/test_http_caching.py`, `dashboard/test_jobs_list_perf.py`, `dashboard/test_dashboard_bugs.py`
- **parent** — none
- **type** — change
- **intent** — `/api/system-health` and `/api/status` revalidate with an ETag, and jobs, status, and system-health send private must-revalidate caching headers.
- **hypothesis** — If those GET responses send `ETag`, `Cache-Control: private, max-age=0, must-revalidate`, and `Vary: Accept-Encoding, Cookie`, and a matching `If-None-Match` returns 304 with an empty body, and the status poll drops `cache: "no-store"`, then conditional requests succeed and `fresh=1` still collects, without failing the named pytest files or `node -c`.
- **metric** — ETag and 304 empty body; baseline system-health has no ETag and status poll uses no-store; target 304 with empty body, cache headers on the three routes, pytest exit 0, `node -c` exit 0; guardrail fresh=1 still collects and `integrity_ok` is unchanged
- **change** — ETag plus private must-revalidate and Vary on system-health, status, and jobs list GET/HEAD; matching If-None-Match is 304 with an empty body; status poll no longer uses cache no-store and treats 304 as unchanged. fresh=1 still collects with use_cache=False. Jobs single-row writes untouched.
- **evidence** — pass. pytest 76 passed, exit 0; node -c exit 0. 304 body is empty. Guardrail: held (`fresh=1` collect `use_cache=False`, `integrity_ok` still on the 200 payload).
- **results** — `attempts/production-hardening/api-etag-2026-12-01-grok.md` section Results
- **documents** — `attempts/production-hardening/api-etag-2026-12-01-grok.md`

## static-gzip-2026-12-01-grok

- **status** — closed
- **owner** — cursor:grok-cache
- **files** — `dashboard/http_static.py`, `dashboard/test_http_static_gzip.py`
- **parent** — none
- **type** — change
- **intent** — Serve precomputed gzip for compressible static files when the client accepts gzip, and keep the existing static cache policy.
- **hypothesis** — If static responses gzip `.js`, `.css`, `.html`, `.svg`, and `.json` from an in-memory cache keyed by `(path, mtime_ns, size)` when `Accept-Encoding` allows gzip, and every static response sends `Vary: Accept-Encoding`, then `app.js` gzip size falls from 572744 bytes with no `Content-Encoding` to under 40% of the raw size, and `dashboard/test_http_static_gzip.py` plus `dashboard/test_system_health.py` pass, without dropping immutable `?v=<build>` caching or ETag/304 for a missing or stale `?v=`.
- **metric** — gzip size of `dashboard/static/app.js` / raw size, and pytest result; baseline 572744 bytes and no Content-Encoding; target under 0.40 and both modules passing; guardrail immutable vs revalidate cache rules and raw bytes when gzip is not accepted
- **change** — `http_static` caches gzip by `(path, mtime_ns, size)` for `.js` `.css` `.html` `.svg` `.json`. HEAD and gzip GET send `Content-Encoding: gzip`, `Vary: Accept-Encoding`, and the gzip `Content-Length`. Identity responses stay raw and still send `Vary`. `?v=<build>` stays immutable; a missing or stale `?v=` stays revalidate with ETag/304. Shell HTML is `?v=`-stamped and CSP-nonce-stamped before gzip.
- **evidence** — pass. app.js 572755 → gzip 147835 (ratio 0.258). pytest 44 passed. Guardrail: held.
- **results** — `attempts/production-hardening/static-gzip-2026-12-01-grok.md` section Results
- **documents** — `attempts/production-hardening/static-gzip-2026-12-01-grok.md`

## Stopped

- 2026-12-01 — done — success metric met, guardrails held — 75 passed / 0 failed

- 2026-12-01 — done — success metric met and guardrails held — pytest 10 passed, node -c exit 0

- 2026-12-01 — done — static gzip node pass, guardrails held — app.js gzip ratio 0.258 (147835/572755), pytest 44 passed

## Addendum — Pi deploy 2026-12-01

Deployed the six closed nodes to Orange Pi `yoges@100.126.51.72` `/home/yoges/job-hunter-staging`. Tailscale did not block. No commit, no push. `scripts/backup_sqlite.py` was copied only; it was not run against live `jobs.db`.

- **local check** — pytest 78 passed in 4.58s (`test_http_static_gzip`, `test_http_caching`, `test_system_health`, `test_status_single_row`, `test_security_headers`, `test_portal_unified`, `test_portal_account_safety`, `scripts/test_backup_sqlite.py`). `node -c` on `dashboard/static/app.js` and `dashboard/static/portal.js` exit 0.
- **backup** — `/home/yoges/backup-hardening-20261201-173957` (10 files). `scripts/backup_sqlite.py` was absent on the Pi, so nothing to back up.
- **uploaded** — `dashboard/http_static.py`, `dashboard/http_system_health.py`, `dashboard/http_jobs.py`, `dashboard/http_portal.py`, `dashboard/server.py`, `dashboard/dashboard_auth.py`, `dashboard/user_portal_db.py`, `dashboard/static/app.js`, `dashboard/static/portal.js`, `scripts/backup_sqlite.py`. `dashboard/http_ops.py` was not a wholesale Mac overwrite: the Pi copy kept `GET /api/open-employers`, `read_jobs_for_stats`, and heartbeat auth; only the `/api/status` branch now calls `send_revalidated_json`. `login.html` and `index.html` were not uploaded. Pi `server.py` had no route deletions versus Mac (security headers, cookie helper, HTML nonce stamp only).
- **compile / restart** — staging `.venv` `py_compile` ok on the 9 uploaded `.py` files. `systemctl --user restart jobhunter-prod.service` once. After restart: `jobhunter-prod.service` active, `jobhunter-linkedin-chrome.service` active (it was active before).
- **loopback `http://127.0.0.1:8788`** — `GET /` 200, body contains OmniDex, no Location redirect. `GET /portal` 200. `GET /theme.css` and versioned `GET /app.js?v=…`: `Accept-Encoding: gzip` → 200, `Content-Encoding: gzip`, `Vary: Accept-Encoding` (app.js gzip body 147835 bytes); identity → 200 raw, `Vary: Accept-Encoding`, no `Content-Encoding` (app.js 572755 bytes). `GET /api/jobs?queue=open&limit=5` 200 JSON, `jobs` length 5, ETag `"18ed320fd4bc3752-6f65-0-5-0-open"`; repeat with `If-None-Match` → 304, body 0 bytes. `GET /api/system-health` 200, `integrity_ok` true, `overall.score` 75, `overall.status` degraded. Only non-pass check: `pi_thermal` level `fail`, reason `max_temp_c=85.3`. `degraded_reasons` is that one item. Responses checked carry `X-Content-Type-Options: nosniff` and `Content-Security-Policy`. Health `sections.polling.sources`: 26 rows, 26 enabled. `logs/continuous_poll_sources.json` was not modified. `GET /api/open-employers` 200 (merge check).
