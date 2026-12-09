# port-windows-controls-2026-12-01-grok

- **owner** — cursor:ui-winport
- **status** — closed
- **parent** — windows-omnidex-2026-12-01-grok
- **type** — fork
- **files** — `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/static/ops_filter_presets.js`, `dashboard/http_static.py`, `dashboard/http_jobs.py`, `dashboard/server.py`, `dashboard/jobs_list.py`, `dashboard/copy_kit.py`
- **since** — 2026-12-01T13:43-05:00

## Intent

Put the useful Windows-only OmniDex controls (ops presets, deleted-queue tombstone head, dupes, keyword gap) on the current Mac UI and the Pi, without dropping health, portal, theme, India region, or search highlighting.

## Hypothesis

If those four controls are wired to APIs that already exist or to a small on-demand near-duplicate and dummy-fixture keyword-gap route, then the served index contains `ops-preset-select`, `deleted-queue-head`, `stat-dupes`, and `keyword-gap-btn`, and GET `/`, `/portal`, and satellite pages stay 200, without breaking CSP, gzip/ETag, or portal RBAC.

Belief this fork changes: the Nov 23 Windows tree is not a richer whole UI, but those four controls are still worth porting onto the current Pi/Mac shell.

## Metric

- **name** — ported control ids present in Pi-served HTML, plus named pytest files and `node --check`
- **baseline** — Mac/Pi index md5 `8228c385` has no `ops-preset-select`, `deleted-queue-head`, `stat-dupes`, or `keyword-gap-btn`; Pi has filter-presets and `build_dummy_keyword_gap` but no `/api/jobs/near-duplicates` or `/api/jobs/<id>/keyword-gap`
- **target** — those four ids in Pi `GET /` HTML; pytest files named in the task pass; `node --check` on changed JS passes; `/`, `/portal`, and satellites 200
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (no autofill/PartyRock/experimental demo UI). No whole-dashboard rsync. No Windows `:8787`. CSP nonces, gzip, ETag, portal RBAC stay.
- **repeat** — `pytest dashboard/test_http_routes.py dashboard/test_system_health.py dashboard/test_http_caching.py dashboard/test_portal_unified.py dashboard/test_security_headers.py`; `node --check dashboard/static/app.js dashboard/static/ops_filter_presets.js`; Pi `curl` `/` and grep the four ids

## Change

Added ops-preset controls (localStorage plus existing `/api/applicant/filter-presets`), the deleted-queue tombstone head, a Dupes chip backed by new `GET /api/jobs/near-duplicates`, and a dossier keyword-gap button backed by new `GET /api/jobs/<id>/keyword-gap` (dummy fixture only). Left autofill, PartyRock, and experimental demo gates out. Did not deploy `copy_kit.py` or `dashboard_auth.py` (Pi copies differ; Pi already has `build_dummy_keyword_gap`).

## Evidence

Verdict: pass. Served Pi `GET /` contains `ops-preset-select`, `deleted-queue-head`, `stat-dupes`, and `keyword-gap-btn`, and `ops_filter_presets.js?v=` is stamped. Baseline: those ids absent. Guardrail: held.

## Results (immutable)

2026-12-01. Windows excerpts in `/tmp/win-omnidex/` (static only). Pi already had `POST/GET /api/applicant/filter-presets` and `build_dummy_keyword_gap`. Mac/Pi had no `/api/jobs/near-duplicates` or `/api/jobs/<id>/keyword-gap`.

Ported controls:
- Ops presets: `ops-preset-select`, Apply/Save/Restore/Delete. Backend: existing Pi applicant filter-presets; localStorage if the mirror 401/404s.
- Deleted queue: `deleted-queue-head` tombstone count on the existing Deleted queue (`/api/jobs?queue=deleted`, empty-deleted). Not a second queue.
- Dupes: `stat-dupes` chip. Backend: new on-demand `GET /api/jobs/near-duplicates` (not on the stamp list). Pi 200, groups_total 1057, jobs_total 2555, 500 groups shown. Members render from that payload; no full-job slim (that helper is server-adopted and NameError'd outside it).
- Keyword gap: `keyword-gap-btn` in served index and in `/app.js`. Backend: `GET /api/jobs/<id>/keyword-gap` calls `build_dummy_keyword_gap` (dummy fixture text only). Unknown id returns 404 `{"error":"not found"}`.

Skipped: autofill, PartyRock, `data-beta-feature` experimental links. Not copied as a whole tree.

Tests: `pytest` of `test_http_routes.py`, `test_system_health.py`, `test_http_caching.py`, `test_portal_unified.py`, `test_security_headers.py` — 86 passed. `node --check` on `app.js` and `ops_filter_presets.js` passed.

Deploy: backup `/home/yoges/backup-ui-winport-184656/`. Copied index.html, app.js, ops_filter_presets.js, http_static.py, http_jobs.py, server.py, jobs_list.py. Restarted `jobhunter-prod` (active). `GET /` 200 with the four ids and `?v=` on the presets script. `GET /portal`, `/market`, `/hive`, `/applicant/dashboard` 200. Also `/tools`, `/cover-letter`, `/kit`, `/ops_filter_presets.js`, `/app.js` 200.

## Addendum
