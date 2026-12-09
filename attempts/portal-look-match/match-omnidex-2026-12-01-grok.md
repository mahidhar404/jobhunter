# match-omnidex-2026-12-01-grok

- **owner** — cursor:portal-look
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/portal.html, dashboard/static/portal.css, dashboard/static/portal.js
- **since** — 2026-12-01T14:32-05:00

## Intent

Make the signed-in user portal use the same classic OmniDex command-center chrome, without admin tools.

## Hypothesis

If portal shell markup and CSS copy classic OmniDex tokens and chrome (pitch black, Orbitron mark, mstat queue chips, filters+search rail, job-row tags, SELECT A CASE), then the portal HTML/CSS exposes those markers and the portal test suite stays green, without adding admin routes or controls.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — classic chrome markers present and portal tests green
- **baseline** — portal uses pill queue tabs, 13px body, no Orbitron, empty copy is “Select a job…”, no mstat chips
- **target** — portal.html has Orbitron, four mstat queues only, filters toggle, SELECT A CASE; portal.css body is 12px on var(--bg); pytest dashboard/test_portal_unified.py dashboard/test_portal_account_safety.py dashboard/test_security_headers.py pass; node --check portal.js passes; prod /portal 200 with those markers and / still OmniDex --bg #000000
- **guardrail** — never submit, never CAPTCHA, never guess EEO; no personal OmniDex edit; no admin strings (system-health, beta menu, poll, partyrock); RBAC 403 unchanged
- **repeat** — pytest dashboard/test_portal_unified.py dashboard/test_portal_account_safety.py dashboard/test_security_headers.py; node --check dashboard/static/portal.js

## Change

Restyled portal.html / portal.css / portal.js to classic OmniDex chrome: pitch-black shell, Orbitron + IBM Plex, mstat queue chips (Open / In Progress / Stuck / Applied only), filters toggle + search rail, job-row tags, SELECT A CASE. Personal index.html untouched. Cache query `?v=20261201look`.

## Evidence

Verdict: pass. Classic chrome markers absent → present on prod `/portal` 200 (Orbitron, mstat, SELECT A CASE, `#000000`, 12px). Guardrail: held.

Markers present. Tests: 20 passed (portal unified, account safety, security headers) plus theme-scope 1 passed; node --check portal.js exit 0. No admin strings. index.html not deployed.

## Results (immutable)

2026-12-01 local pytest: `20 passed in 9.19s` for dashboard/test_portal_unified.py dashboard/test_portal_account_safety.py dashboard/test_security_headers.py. `node --check dashboard/static/portal.js` exit 0. `test_dark_light_theme_in_both_uis_and_portal_scope` 1 passed.

Prod (no service restart): backup `/home/yoges/backup-portal-look-143535/` (portal.html, portal.css, portal.js). rsync of those three files only.

`GET https://orangepizero3w.tail393012.ts.net/portal` 200. Body contains `background:#000000`, Orbitron + IBM Plex link, `mstat` queues open/in_progress/stuck/applied, `SELECT A CASE`, `/portal.css?v=20261201look`.

`GET /portal.css?v=20261201look` 200. Contains `background: #000000`, `font-size: 12px`, Orbitron, `var(--bg)`.

`GET /` 200 anonymous login shell still `--bg: #000000` and Orbitron (title `OmniDex · Login`). Personal index.html was not in the rsync.

## Addendum

2026-12-01T14:36-05:00 — Pi `index.html` mtime 19:25:29Z (before this deploy), still contains `<title>OmniDex</title>`, `--bg: #000000;`, `--panel: #000000;`. `portal.css` mtime 19:34:32Z.
