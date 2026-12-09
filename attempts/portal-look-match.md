# Portal look match

- **question** — Can the user portal (/portal, /app) use the same classic OmniDex visual language without admin tools?
- **success** — classic chrome markers (Orbitron, mstat chips, filters rail, SELECT A CASE, 12px on pitch black) from absent to present, with portal pytest green
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (this task does not fill). Users only see Open / In Progress / Stuck / Applied. No personal OmniDex edits. RBAC, CSP, gzip, ETag, account safety stay.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-01T14:32-05:00` **open** `cursor:portal-look` node `match-omnidex-2026-12-01-grok` parent `none` files: `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`
- `2026-12-01T14:36-05:00` **closed** `cursor:portal-look` node `match-omnidex-2026-12-01-grok` evidence `pass`
- `2026-12-01T15:00-05:00` **open** `cursor:portal-look2` node `force-layout-2026-12-01-grok` parent `match-omnidex-2026-12-01-grok` files: `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`
- `2026-12-01T15:04-05:00` **closed** `cursor:portal-look2` node `force-layout-2026-12-01-grok` evidence `pass`
- `2026-12-01T15:12-05:00` **open** `cursor:portal-subtract` node `feature-subtract-2026-12-01-grok` parent `force-layout-2026-12-01-grok` files: `dashboard/static/omnidex-shell.css`, `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/http_portal.py`, `dashboard/portal_standalone.py`, `dashboard/http_static.py`, `dashboard/server.py`, `dashboard/dashboard_auth.py`
- `2026-12-01T15:20-05:00` **closed** `cursor:portal-subtract` node `feature-subtract-2026-12-01-grok` evidence `pass`
- `2026-12-01T15:29-05:00` **open** `cursor:portal-logo` node `omnidex-logo-2026-12-01-grok` parent `feature-subtract-2026-12-01-grok` files: `dashboard/static/portal.html`, `dashboard/static/portal.css`
- `2026-12-01T15:31-05:00` **closed** `cursor:portal-logo` node `omnidex-logo-2026-12-01-grok` evidence `pass`

## match-omnidex-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-look
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`
- **parent** — none
- **type** — change
- **intent** — Make the signed-in user portal use the same classic OmniDex command-center chrome, without admin tools.
- **hypothesis** — If portal shell markup and CSS copy classic OmniDex tokens and chrome (pitch black, Orbitron mark, mstat queue chips, filters+search rail, job-row tags, SELECT A CASE), then the portal HTML/CSS exposes those markers and the portal test suite stays green, without adding admin routes or controls.
- **metric** — classic chrome markers present and portal tests green; baseline pill tabs / 13px / no Orbitron; target markers plus pytest green; guardrail no admin controls and index.html untouched
- **change** — portal.html, portal.css, portal.js restyled to classic OmniDex chrome; `?v=20261201look`
- **evidence** — pass. Prod `/portal` 200 with Orbitron, mstat chips, SELECT A CASE, `#000000`. Pytest 20 passed. Pi index.html untouched.
- **results** — `attempts/portal-look-match/match-omnidex-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-look-match/match-omnidex-2026-12-01-grok.md`
- forked-by: `force-layout-2026-12-01-grok`

## force-layout-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-look2
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`
- **parent** — match-omnidex-2026-12-01-grok
- **type** — fork
- **intent** — Make a reload paint the OmniDex command-center shell instead of a cached older portal page.
- **hypothesis** — If the signed-in shell is ops-shell chrome with `?v=omni-portal-2` and jobhunter-prod restarts once, loopback `/portal` shows `ops-shell` and `SELECT A CASE` (not the old top search), md5 matches Mac, and portal pytest stays green.
- **metric** — live shell markers plus portal tests; baseline disk restyle still screenshotted as pill header / top search; target ops-shell markers, md5 match, pytest green
- **change** — ops-shell rebuild, `?v=omni-portal-2`, one `jobhunter-prod` restart
- **evidence** — pass. Loopback `/portal` 200 contains `ops-shell` and `SELECT A CASE`, not the old top-search placeholder; disk md5 matches Mac; pytest 14 passed
- **results** — `attempts/portal-look-match/force-layout-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-look-match/force-layout-2026-12-01-grok.md`
- forked-by: `feature-subtract-2026-12-01-grok`

## feature-subtract-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-subtract
- **files** — `dashboard/static/omnidex-shell.css`, `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/http_portal.py`, `dashboard/portal_standalone.py`, `dashboard/http_static.py`, `dashboard/server.py`, `dashboard/dashboard_auth.py`
- **parent** — force-layout-2026-12-01-grok
- **type** — fork
- **intent** — Make signed-in /portal a feature subtraction of personal OmniDex, using the same shell CSS and class names.
- **hypothesis** — If the portal loads a verbatim copy of the OmniDex style block and the signed-in DOM uses those class names with admin nodes omitted, then portal CSS exposes `--radius-sm: 4px` and `.mstat` `border-radius: var(--radius-sm)`, portal HTML has no Coverage/Dupes/Ready chip ids, and the portal pytest modules stay green, without changing index.html.
- **metric** — shared radius and chip/list markers, admin chip ids absent, pytest green; baseline portal.css `border-radius: 0` on chips and rows; target verbatim shell CSS, no zeroed radii, no admin chip ids
- **change** — verbatim OmniDex style block as `omnidex-shell.css`; signed-in DOM uses those classes; admin chips and timeline not mounted; `?v=portal-subtract-1`; one prod restart
- **evidence** — pass. Served CSS has `--radius-sm: 4px` / `--radius-md: 8px` / `--radius-lg: 12px`; portal.css `border-radius: 0` count 0; no `stat-discovery` / `stat-dupes` / `stat-ready`; pytest 20 passed
- **results** — `attempts/portal-look-match/feature-subtract-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-look-match/feature-subtract-2026-12-01-grok.md`
- forked-by: `omnidex-logo-2026-12-01-grok`

## omnidex-logo-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-logo
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.css`
- **parent** — feature-subtract-2026-12-01-grok
- **type** — fork
- **intent** — Restore the portal brand wordmark to OmniDex, matching the personal Orbitron mark.
- **hypothesis** — If the signed-in and signed-out portal marks say OmniDex in the Orbitron stack used by personal `.brand .mark`, then loopback `/portal` HTML contains OmniDex as the wordmark and does not use Job Hunter as that mark, while `GET /` stays 200 and `index.html` is untouched.
- **metric** — portal wordmark string; baseline Job Hunter marks; target both `.mark` nodes OmniDex, no Job Hunter wordmark, `GET /` 200
- **change** — portal.html marks and title OmniDex; portal.css auth mark Orbitron; `?v=portal-omnidex-1`; one restart
- **evidence** — pass. `/portal` 200, two OmniDex marks, Job Hunter count 0; `/` 200
- **results** — `attempts/portal-look-match/omnidex-logo-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-look-match/omnidex-logo-2026-12-01-grok.md`

## Stopped

- 2026-12-01 — done — success metric met and guardrails hold — prod /portal 200 classic black markers, pytest 20 passed
- 2026-12-01 — done — ops-shell on loopback after one restart; old ETag no longer 304s; pytest 14 passed
- 2026-12-01 — done — portal loads verbatim OmniDex radii; admin chips absent; pytest 20 passed; one restart
- 2026-12-01 — done — portal wordmarks OmniDex; Job Hunter count 0 on `/portal`; `/` 200; one restart
