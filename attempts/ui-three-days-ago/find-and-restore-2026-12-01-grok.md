# find-and-restore-2026-12-01-grok

- **owner** — cursor:ui-3d
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/index.html, dashboard/static/app.js, dashboard/static/login.html, dashboard/static/*.css (minimal), Pi /home/yoges/job-hunter-staging/dashboard/static (same files; never delete Pi-only satellites)
- **since** — 2026-12-01T13:25-05:00

## Intent

Restore the OmniDex UI and features that were live around 2026-11-28, using a dated backup or commit that is richer than the rejected 2026-11-27 palette.

## Hypothesis

If the richest static tree dated 2026-11-28±2 days is copied onto the Mac tree and the Pi live static dir, then index.html and app.js on both hosts match that source (same md5) and the Nov 28 feature markers are present, without breaking CSP, gzip/ETag, portal RBAC, or HTTP 200 on /, /portal, /api/jobs, and /api/system-health.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — restored static files match the chosen ~Nov 28 source, and feature markers from that source are present on disk
- **baseline** — previous worker restored a 2026-11-27 palette from backup-unified-deploy-20261201-121022; Yogesh rejected it
- **target** — one source with path+mtime or SHA identified; Mac and Pi index.html/app.js md5 match that source; security tests not newly failed
- **guardrail** — never submit, never CAPTCHA, never guess EEO; no autofill/fastfill/PartyRock/LinkedIn edits; CSP, cookies, ETag/gzip, portal RBAC unchanged; Pi-only satellite HTML not deleted
- **repeat** — md5 of index.html and app.js vs chosen source; pytest dashboard/test_http_caching.py dashboard/test_system_health.py dashboard/test_portal_unified.py dashboard/test_security_headers.py dashboard/test_http_static_gzip.py; curl -s -o /dev/null -w '%{http_code}' on /, /portal, /api/jobs?queue=open&limit=5, /api/system-health

## Change

none

## Evidence

Verdict: partial. No dated ~Nov 28 static source exists, so nothing was copied. Live Mac and Pi `index.html` / `app.js` / `login.html` already share md5 `8228c385` / `460c89b0` / `2c886838`. Those files are the 2026-11-27 backup plus the Dec 1 theme toggle. Guardrail: held (no deploy, no security edits).

passed: inventory of every backup; satellite routes still 200. failed: no richer restore source. next: stop.

## Results (immutable)

Backups under `/home/yoges` (directory mtime): `backup-unified-deploy-20261201-121022` (Dec 1 17:10 UTC), `backup-ui-baseline-181713` (Dec 1 18:17), `backup-hardening-20261201-173957` (Dec 1 17:39), `backup-linkedin-prune-20261127-113504`, `backup-resolver-on-pi-20261127-110659`, `backup-systemd-user-20261127-100222` (Nov 23 contents), plus two LinkedIn unit-file copies. No `backup-*` holds `index.html` or `app.js` with mtime Nov 28, 29, or 30. Full find of `index.html` / `app.js` / `omnidex-beta.js` under `/home/yoges` (resumes and listings pruned):

| copy | mtime | bytes | md5 |
|---|---|---|---|
| unified-deploy `index.html` | 2026-11-27 09:11:38Z | 188527 | 8dbd6b884a2c90baeaf1593819e41492 |
| unified-deploy `app.js` | 2026-11-27 11:03:45Z | 571359 | 98f0c8665191ba8117e395bc384d77dc |
| unified-deploy `login.html` | 2026-11-23 16:22:23Z | 6098 | 9bfbf80fb13a077f6fa8d4e2edead523 |
| live `index.html` | 2026-12-01 18:17Z | 192046 | 8228c385e0671f635e9cd05d657496ce |
| live `app.js` | 2026-12-01 17:40Z | 572755 | 460c89b014a44e2b0d8a11548bbbdbac |
| ui-baseline `index.html` | 2026-12-01 17:10Z | 191917 | 54f703d1c612bf2f33e60b6529706d2f |
| hardening `app.js` | 2026-12-01 17:10Z | 572744 | 5fb076fc973ab574f57bbff87b6c336a |

Git `51f2148` is 2026-10-13, older than the Pi UI. Mac Cursor history has no Nov 26–30 `index.html`. Windows `spiderman` (100.105.181.12) is on Tailscale; SSH key was denied, so that tree was not read. No service was started.

Diff live vs Nov 27: `index.html` adds `data-theme`, light-theme CSS, `/theme.css`, `/theme.js`, and `#theme-toggle-btn`. `app.js` adds `applyTheme` / `toggleTheme` and a 304 early-return (36 changed lines, 14264 → 14298). Filter ids match (region, source, search, sort, mode, YOE, posted, salary, flags, queues, beta menu, system health). Highlight helpers stay at 45 hits in both `app.js`. Pi satellite HTML (market, hive, applicant_*, tools, kit) is Oct 30 and still on disk. `GET /market`, `/market/explore`, `/hive`, `/applicant/dashboard`, `/tools`, `/tools/glossary`, `/cover-letter`, `/kit` all 200. `GET /omnidex-beta.js` is 404; the file is on disk (2026-11-23, 7838 bytes) but neither live nor the Nov 27 `http_static.py` routes it. Login has referenced it since the Nov 23 login copy.

No files copied. No Pi backup dir created. No restart. Pytest not re-run because no product file changed. Mac md5 equals live Pi for `index.html`, `app.js`, and `login.html`.

## Addendum
