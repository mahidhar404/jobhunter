# Portal account settings

- **question** — Where does a portal user change account, preferences, resume, and sessions after signing in?
- **success** — settings route/panel markers from no `#portal-settings` (popover only) to a `/portal#settings` panel with profile, preferences, resume, session, and about, tests green, and those markers on the deployed portal
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. RBAC stays. Popover keeps quick theme and sign out. No Stuck queue. No fake notifications. No secrets files. Do not revert parallel portal theme, resume, skills, stuck-removal, or detail work.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-01T16:25-05:00` **open** `cursor:portal-settings` node `settings-page-2026-12-01-grok` parent `none` files: `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/http_portal.py`, `dashboard/user_portal_db.py`, `dashboard/server.py`, `dashboard/portal_standalone.py`, `dashboard/test_portal_account_settings.py`
- `2026-12-01T16:34-05:00` **closed** `cursor:portal-settings` node `settings-page-2026-12-01-grok` evidence `pass`

## settings-page-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-settings
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/http_portal.py`, `dashboard/user_portal_db.py`, `dashboard/server.py`, `dashboard/portal_standalone.py`, `dashboard/test_portal_account_settings.py`
- **parent** — none
- **type** — change
- **intent** — Open a full OmniDex account settings panel from the profile menu.
- **hypothesis** — If Account settings sets `/portal#settings` and that hash shows `#portal-settings` (profile, preferences, resume, session, about) while the popover still has the theme select and sign out, then the settings marker count moves from 0 to at least the panel, the account-settings control, and the five section ids, portal pytest stays green, and a Pi `/portal` body contains those markers, without admin controls, a Stuck queue, or a fake notifications section.
- **metric** — settings route/panel markers; baseline no panel; target markers plus green pytest and deployed `/portal`; guardrail RBAC, popover theme and sign out, no Stuck
- **change** — `/portal#settings` panel; PATCH display name; POST password; POST logout-all; resume via `/api/u/resume`
- **evidence** — pass — markers on Pi `GET /portal` 200; pytest 17 passed
- **results** — `attempts/portal-account-settings/settings-page-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-account-settings/settings-page-2026-12-01-grok.md`

## Stopped

- 2026-12-01 — done — success metric met and guardrails held — Pi `/portal` has the settings panel markers; pytest 17 passed
