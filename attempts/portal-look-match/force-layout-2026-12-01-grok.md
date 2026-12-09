# force-layout-2026-12-01-grok

- **owner** — cursor:portal-look2
- **status** — closed
- **parent** — match-omnidex-2026-12-01-grok
- **type** — fork
- **files** — dashboard/static/portal.html, dashboard/static/portal.css, dashboard/static/portal.js
- **since** — 2026-12-01T15:00-05:00

## Intent

Make the signed-in portal shell use the OmniDex command-center structure, and make a reload show that shell instead of a cached older page.

## Hypothesis

If the signed-in shell is the OmniDex ops-shell (boxed queue chips, Orbitron wordmark, filters rail, SELECT A CASE) with a new `?v=omni-portal-2` and jobhunter-prod is restarted once, then loopback `/portal` HTML contains `ops-shell` and `SELECT A CASE` and not the old top-search placeholder, the body md5 matches the Mac file, and portal pytest stays green, without admin controls.

Belief this fork changes: the prior pass assumed a disk rsync without a process restart was enough for browsers to paint the new shell. The running process keeps `DASHBOARD_BUILD_ID` in the HTML ETag, so a reload 304s the previous document.

## Metric

- **name** — live `/portal` shell markers plus portal tests
- **baseline** — disk HTML (md5 `40e0c6819e81e2ef35ae544f77838fa6`) already has `mstat` and `SELECT A CASE`, but the signed-in screenshot is still the old pill header and top search; process ETag can 304 that older body. No `ops-shell`. Cache query `20261201look`.
- **target** — portal.html has `ops-shell`, Orbitron wordmark, four queue chips only, `SELECT A CASE`, `?v=omni-portal-2`; loopback body contains those markers and not `Search title, company, location`; Content-Length/md5 matches Mac after restart; pytest dashboard/test_portal_unified.py dashboard/test_portal_account_safety.py pass; node --check portal.js passes
- **guardrail** — never submit, never CAPTCHA, never guess EEO; no personal OmniDex edit; no admin controls; RBAC and account-safety tests stay green
- **repeat** — pytest dashboard/test_portal_unified.py dashboard/test_portal_account_safety.py; node --check dashboard/static/portal.js; curl -sS http://127.0.0.1:8788/portal on the Pi

## Change

Rebuilt the signed-in shell as `ops-shell` (Orbitron “Job Hunter”, four boxed `mstat` chips, filters rail, `SELECT A CASE`, no top search). Cache query `?v=omni-portal-2`. Portal.js no longer auto-opens the first row. Restarted `jobhunter-prod` once so the process ETag changed.

## Evidence

Verdict: pass. Live shell markers absent on the cached page → present on loopback `/portal` after restart. Guardrail: held.

## Results

2026-12-01 before (loopback, no restart): disk HTML md5 `40e0c6819e81e2ef35ae544f77838fa6` already had `mstat` and `SELECT A CASE` and `?v=20261201look`, and it did not contain `ops-shell` or `Search title, company, location`. Signed-in screenshot was still the old pill header and top search. HTML ETag was the process `DASHBOARD_BUILD_ID` plus CSP nonce (`…d0b50e97-cda08518-069ce047.<nonce>`). A reload with that ETag is a 304, so the browser kept the pre-rsync document. `index.html` mtime stayed `2026-12-01 19:25:29Z`.

After: Mac and Pi disk md5 `portal.html` `88a0754e076a7c08d07293ad452a7222` (9581 bytes), `portal.css` `fc047302fa7b4169f201034ed7e08a74` (16046), `portal.js` `db2704c88822f9d832db9d609a6ec079` (27466). Backup `/home/yoges/backup-portal-look2-150300/`. `systemctl --user restart jobhunter-prod.service` once → active, NRestarts=0.

`GET http://127.0.0.1:8788/portal` 200, Content-Length 9781 (file 9581 plus script nonce). Body hits: `ops-shell`, `SELECT A CASE`, `omni-portal-2`, `mstat queue-tab`, Orbitron, `Job Hunter`. Misses: `Search title, company, location`, `portal-shell`, `queue-tabs`. New ETag tail `745d9783-68ac0b46-b1e82c1f`. Old ETag revalidated as 200, not 304. `/portal.css?v=omni-portal-2` and `/portal.js?v=omni-portal-2` md5 match the files (`ops-shell`, `border-radius: 0`, `font-size: 12px`, `#000000`, `SELECT A CASE` in js).

Pytest `dashboard/test_portal_unified.py` `dashboard/test_portal_account_safety.py`: 14 passed. `node --check dashboard/static/portal.js` exit 0. Unauthenticated chromium shot is the sign-in card. Unhidden shell shot shows boxed chips, orange Open, FILTERS rail, search under it, and `SELECT A CASE`. No admin controls. `index.html` not deployed.
