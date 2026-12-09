# User-centric portal features

- **question** — Can the signed-in portal explain matches, remember per-user hide/notes/follows, and offer the rest of the in-app list tools without another catalog download or outbound email?
- **success** — feature checks from 0 (no extras API, no match-reason row) to 15/15, with persistence and filter-math tests green
- **guardrails** — never submit, never CAPTCHA, never guess EEO or work-auth, dummy autofill only, no real profile PII in tests or attempts, no outbound email/push, no extra full catalog poll, portal users stay off personal OmniDex routes
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-03T19:25-05:00` **open** `cursor:grok47/ux` node `ship-extras-2026-12-03-cursor-grok47-ux` parent `none` files: `dashboard/portal_extras_logic.py`, `dashboard/user_job_notes.py`, `dashboard/http_user_extras.py`, `dashboard/http_portal.py`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_user_job_notes.py`, `dashboard/test_portal_extras.js`, `attempts/user-centric-features.md`, `attempts/user-centric-features/REPORT.md`
- `2026-12-03T19:45-05:00` **open** `cursor:grok47/ux` node `ship-extras-2026-12-03-cursor-grok47-ux` parent `none` files: `dashboard/user_job_files.py`, `dashboard/test_user_job_files.py`, `dashboard/server.py`, `dashboard/portal_standalone.py`, `dashboard/http_user_extras.py`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.html`
- `2026-12-03T19:55-05:00` **closed** `cursor:grok47/ux` node `ship-extras-2026-12-03-cursor-grok47-ux` evidence `pass`
- `2026-12-04T00:07-05:00` **open** `cursor:grok47` node `tuck-extras-2026-12-04-cursor-grok47` parent `ship-extras-2026-12-03-cursor-grok47-ux` files: `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- `2026-12-04T00:15-05:00` **closed** `cursor:grok47` node `tuck-extras-2026-12-04-cursor-grok47` evidence `pass`

## ship-extras-2026-12-03-cursor-grok47-ux

- **status** — closed
- **owner** — cursor:grok47/ux
- **files** — `dashboard/portal_extras_logic.py`, `dashboard/user_job_notes.py`, `dashboard/http_user_extras.py`, `dashboard/http_portal.py`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_user_job_notes.py`, `dashboard/test_portal_extras.js`, `attempts/user-centric-features/REPORT.md`
- **parent** — none
- **type** — change
- **intent** — Ship the 15 in-app list tools on the portal, persisted per user, without a second catalog download.
- **hypothesis** — If the extras module owns match/filter math and `user_portal.db` notes, then feature checks move from 0 to 15/15 and `test_user_job_notes.py` plus `test_portal_extras.js` pass without breaking never-submit, portal RBAC, or the 30s catalog poll.
- **metric** — feature checks, count; baseline 0 (portal list has no match-reason row and no `/api/u/extras`); target 15/15 and both test files exit 0; guardrail portal allowlist still rejects `/app.js` and extras GET without a session is 401
- **change** — extras module plus per-job resume and JD files in user_portal.db
- **evidence** — pass. 6 pytest + node extras test. Pi `jobhunter-prod.service` active.
- **results** — `attempts/user-centric-features/ship-extras-2026-12-03-cursor-grok47-ux.md` section Results
- **documents** — `attempts/user-centric-features/ship-extras-2026-12-03-cursor-grok47-ux.md`, `attempts/user-centric-features/REPORT.md`

## tuck-extras-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- **parent** — ship-extras-2026-12-03-cursor-grok47-ux
- **type** — change
- **intent** — Move list utilities into Filters and remove the debug keyboard sentence from the list.
- **hypothesis** — If those controls live only inside Filters, the list no longer shows a permanent action strip or JH_GLOBE_ROUTE, and the extras node test still exits 0.
- **metric** — list chrome; baseline `#ux-bar` above the list with the JobsMap sentence; target no list strip and no debug shortcut string; guardrail map files untouched
- **change** — utilities live in the Filters popover; list strip and debug shortcut sentence removed
- **evidence** — pass. node extras test ok. Pi cache `user-centric-3`
- **results** — `attempts/user-centric-features/tuck-extras-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/user-centric-features/tuck-extras-2026-12-04-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — 16/16 feature checks, tests green, Pi unit active 
