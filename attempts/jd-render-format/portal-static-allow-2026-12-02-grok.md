# portal-static-allow-2026-12-02-grok

- **owner** — cursor:portal-static
- **status** — closed
- **parent** — amazon-wall-visible-2026-12-02-grok
- **type** — change
- **files** — dashboard/http_portal.py, dashboard/portal_standalone.py, dashboard/test_portal_unified.py
- **since** — 2026-12-02T11:26-05:00

## Intent

Let a signed-in portal user load every local script and stylesheet that portal.html requests.

## Hypothesis

If every same-origin script and stylesheet referenced by `portal.html` is on the portal-user static allowlist, then a simulated portal session GET of each one moves from any 403 to 200, while `GET /app.js` stays 403.

Belief this fork changes: `jd_format.js` was the only missing formatter; the shell still requests `skills_extract.js`, which is not on the allowlist.

## Metric

- **name** — HTTP status for each same-origin `src`/`href` in `portal.html` under a dummy portal session, plus `GET /app.js`
- **baseline** — `skills_extract.js` absent from `_PORTAL_ALLOWED_STATIC` (`is_portal_allowed_path` false); the other shell assets already true; `app.js` false
- **target** — every portal.html same-origin asset 200; `app.js` 403
- **guardrail** — portal user still denied `/app.js` and `/api/profile`; no jobs.db write; never submit
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_unified.py::test_portal_shell_static_allowed_for_signed_in_user -q --tb=line`

## Change

Added `skills_extract.js` to `_PORTAL_ALLOWED_STATIC` and to the standalone static map. Restarted `jobhunter-prod.service` once.

## Evidence

pass. Same-origin portal.html assets under a dummy portal session: 8/8 HTTP 200 (`skills_extract.js` was the only allowlist miss, false → allowed). `GET /app.js` and `GET /api/profile` stayed 403. Guardrail: held.

## Results (immutable)

Baseline `is_portal_allowed_path` on `portal.html` same-origin refs: `/theme.css` `/theme.js` `/omnidex-shell.css` `/portal.css` `/portal.js` `/jd_format.js` `/api/u/resume/file` true; `/skills_extract.js` false. `/app.js` false.

`.venv/bin/python3 -m pytest dashboard/test_portal_unified.py::test_portal_shell_static_allowed_for_signed_in_user dashboard/test_portal_unified.py::test_portal_user_allowlist_includes_jd_formatter -q --tb=short` → 2 passed. Dummy user `shell-assets@example.test` in a temp db, remote host, cookie session: each static ref 200 and body not an error JSON; `/app.js` 403; `/api/profile` 403.

Deploy: rsync `dashboard/http_portal.py` and `dashboard/portal_standalone.py` to `/home/yoges/job-hunter-staging/dashboard/`. One `systemctl --user restart jobhunter-prod.service` → active at 2026-12-02 16:29:21 UTC. Pi file contains `skills_extract.js`. Simulated portal user on the deployed module: those seven static names `rejected=False`; `app.js` `rejected=True` status 403. Loopback `GET` of the seven assets on `:8788` all 200. `skills_extract.js` present on the Pi. jobs.db not written.

## Addendum
