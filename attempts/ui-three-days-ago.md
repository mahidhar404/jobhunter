# Restore UI from ~2026-11-28

- **question** — Which backup or commit holds the OmniDex UI and features from about 2026-11-28, and can that tree be restored without weakening security or deleting Pi-only pages?
- **success** — Mac and Pi index.html/app.js md5 match one dated ~Nov 28 source, from the rejected 2026-11-27 palette baseline to that source present on both hosts
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (this task does not touch autofill). Keep CSP, cookies, gzip/ETag, portal RBAC. Do not delete Pi-only satellite HTML.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-01T13:25-05:00` **open** `cursor:ui-3d` node `find-and-restore-2026-12-01-grok` parent `none` files: `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/static/login.html`, `dashboard/static/*.css` (minimal only), Pi `dashboard/static` counterparts

## find-and-restore-2026-12-01-grok

- **status** — closed
- **owner** — cursor:ui-3d
- **files** — `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/static/login.html`, minimal CSS, Pi static counterparts
- **parent** — none
- **type** — change
- **intent** — Restore the ~2026-11-28 OmniDex UI from a dated backup or commit richer than the rejected Nov 27 palette.
- **hypothesis** — If the richest static tree dated 2026-11-28±2 days is copied onto Mac and the Pi live static dir, then index.html and app.js md5 match that source and Nov 28 feature markers are present, without breaking CSP, gzip/ETag, portal RBAC, or HTTP 200 on /, /portal, /api/jobs, and /api/system-health.
- **metric** — file match vs chosen source, unit md5; baseline rejected Nov 27 palette; target both hosts match source; guardrail security tests not newly failed
- **change** — none (no richer static tree than the rejected Nov 27 copies; live files not overwritten)
- **evidence** — partial, no Nov 28–30 index.html/app.js exists; live Mac and Pi md5 already match each other (`index` 8228c385, `app.js` 460c89b0) and equal the Nov 27 files plus the Dec 1 theme toggle
- **results** — `attempts/ui-three-days-ago/find-and-restore-2026-12-01-grok.md` section Results
- **documents** — `attempts/ui-three-days-ago/find-and-restore-2026-12-01-grok.md`

- `2026-12-01T13:32-05:00` **closed** `cursor:ui-3d` node `find-and-restore-2026-12-01-grok` evidence `partial`
- `2026-12-01T13:32-05:00` **open** `cursor:ui-win` node `windows-omnidex-2026-12-01-grok` parent `find-and-restore-2026-12-01-grok` files: `none`
- `2026-12-01T13:31-05:00` **open** `cursor:ui-beta` node `serve-omnidex-beta-2026-12-01-grok` parent `find-and-restore-2026-12-01-grok` files: `dashboard/http_static.py`, `dashboard/test_http_static_gzip.py`
- `2026-12-01T13:35-05:00` **closed** `cursor:ui-beta` node `serve-omnidex-beta-2026-12-01-grok` evidence `pass`

## serve-omnidex-beta-2026-12-01-grok

- **status** — closed
- **owner** — cursor:ui-beta
- **files** — `dashboard/http_static.py`, `dashboard/test_http_static_gzip.py`
- **parent** — find-and-restore-2026-12-01-grok
- **type** — change
- **intent** — Serve the on-disk `omnidex-beta.js` at `/omnidex-beta.js` with the same gzip, ETag, and cache policy as other static JavaScript.
- **hypothesis** — If `resolve_static` returns any safe existing file under `static/` and JavaScript or CSS outside the historical no-store names uses the build cache policy, then GET `/omnidex-beta.js` moves from HTTP 404 to 200 with a non-empty JavaScript body, without breaking satellite HTTP 200.
- **metric** — Pi `GET /omnidex-beta.js` HTTP status; baseline 404; target 200 and body length > 0; guardrail `/`, `/portal`, and satellite pages stay 200
- **change** — `resolve_static` serves any safe existing file under `static/` (login-gated `index.html` and `portal.html` stay on their old routes). JS/CSS other than the historical no-store names use the shell build cache. Pi `omnidex-beta.js` bytes were not replaced.
- **evidence** — pass, Pi `GET /omnidex-beta.js` and `?v=beta2` 404 → 200, body 7838 bytes, `application/javascript`, gzip 2188 bytes, `Cache-Control: public, max-age=0, must-revalidate`, ETag present. Guardrail held: `/` `/portal` `/market` `/hive` `/applicant/dashboard` `/tools` `/cover-letter` `/kit` `/app.js` `/satellite_nav.js` all 200; satellite_nav stays `no-store`.
- **results** — `attempts/ui-three-days-ago/serve-omnidex-beta-2026-12-01-grok.md` section Results
- **documents** — `attempts/ui-three-days-ago/serve-omnidex-beta-2026-12-01-grok.md`

- `2026-12-01T13:40-05:00` **closed** `cursor:ui-win` node `windows-omnidex-2026-12-01-grok` evidence `partial`

## windows-omnidex-2026-12-01-grok

- **status** — closed
- **owner** — cursor:ui-win
- **files** — none
- **parent** — find-and-restore-2026-12-01-grok
- **type** — probe
- **intent** — Find the Windows OmniDex static tree and report whether it is richer than the Pi and Mac copies from ~2026-11-28.
- **hypothesis** — If the Windows checkout at `C:\Users\yoges\job-hunter\dashboard\static` is reachable read-only, then its index.html and app.js mtime, size, and feature markers differ from the Pi live files enough to name a richer source, without starting Windows `:8787`.
- **metric** — Windows static inventory vs Pi; baseline Mac/Pi md5 match (`index` 8228c385, `app.js` 460c89b0); target a dated richer source or one unblock step
- **change** — none
- **evidence** — partial, Windows reached; static is 2026-11-23 and mixed (not richer than Pi); no copy, no deploy
- **results** — `attempts/ui-three-days-ago/windows-omnidex-2026-12-01-grok.md` section Results
- **documents** — `attempts/ui-three-days-ago/windows-omnidex-2026-12-01-grok.md`

## Stopped

- 2026-12-01 — stopped — no richer source than the rejected 2026-11-27 files; next fork would repeat that restore — satellites still HTTP 200, static md5 unchanged
- 2026-12-01 — windows probe closed partial — spiderman SSH ok; static dated 2026-11-23 and mixed vs Pi; nothing copied

- `2026-12-01T13:43-05:00` **open** `cursor:ui-winport` node `port-windows-controls-2026-12-01-grok` parent `windows-omnidex-2026-12-01-grok` files: `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/static/ops_filter_presets.js`, `dashboard/http_static.py`, `dashboard/http_jobs.py`, `dashboard/server.py`, `dashboard/jobs_list.py`, `dashboard/copy_kit.py`

## port-windows-controls-2026-12-01-grok

- **status** — closed
- **owner** — cursor:ui-winport
- **files** — `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/static/ops_filter_presets.js`, `dashboard/http_static.py`, `dashboard/http_jobs.py`, `dashboard/server.py`, `dashboard/jobs_list.py`, `dashboard/copy_kit.py`
- **parent** — windows-omnidex-2026-12-01-grok
- **type** — fork
- **intent** — Port ops presets, the deleted-queue tombstone head, dupes, and dummy keyword gap onto the current OmniDex and Pi.
- **hypothesis** — If those controls are added on the current shell and wired to live or restored routes, then Pi HTML contains the four control ids and the named security/HTTP tests stay green.
- **metric** — control ids in served HTML; baseline absent; target four ids present and tests pass; guardrail CSP, gzip/ETag, portal RBAC, never-submit
- **change** — ported ops presets, deleted tombstone head, dupes chip, and dummy keyword gap onto the current shell; added near-duplicates and keyword-gap routes
- **evidence** — pass, Pi GET / contains the four ids; near-duplicates 200 (1057 groups); pytest 86 passed
- **results** — `attempts/ui-three-days-ago/port-windows-controls-2026-12-01-grok.md` section Results
- **documents** — `attempts/ui-three-days-ago/port-windows-controls-2026-12-01-grok.md`

- `2026-12-01T13:50-05:00` **closed** `cursor:ui-winport` node `port-windows-controls-2026-12-01-grok` evidence `pass`

## Done

- 2026-12-01 — done — four Windows controls are on the current shell and Pi; satellites stayed 200
