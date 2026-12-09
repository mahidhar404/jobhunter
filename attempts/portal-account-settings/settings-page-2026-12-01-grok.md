# settings-page-2026-12-01-grok

- **owner** — cursor:portal-settings
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/portal.html, dashboard/static/portal.js, dashboard/static/portal.css, dashboard/http_portal.py, dashboard/user_portal_db.py, dashboard/server.py, dashboard/portal_standalone.py, dashboard/test_portal_account_settings.py
- **since** — 2026-12-01T16:25-05:00

## Intent

Open a full OmniDex account settings panel from the profile menu, with the portal settings a signed-in user can actually change.

## Hypothesis

If Account settings sets `/portal#settings` and that hash shows `#portal-settings` (profile, preferences, resume, session, about) while the popover still has the theme select and sign out, then the settings marker count moves from 0 to at least the panel, the account-settings control, and the five section ids, portal pytest stays green, and a Pi `/portal` body contains those markers, without admin controls, a Stuck queue, or a fake notifications section.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — settings route/panel markers present, plus portal account tests
- **baseline** — no `#portal-settings` and no Account settings control (popover only)
- **target** — HTML has `portal-account-settings`, `portal-settings`, `portal-settings-profile`, `portal-settings-preferences`, `portal-settings-resume`, `portal-settings-session`, `portal-settings-about`, and `portal#settings`; omits a notifications section; `test_portal_account_settings.py` and `node --check dashboard/static/portal.js` pass; deployed `/portal` contains the panel markers
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; RBAC stays; popover theme + sign out stay; no Stuck option; no secrets files
- **repeat** — `.venv/bin/python -m pytest dashboard/test_portal_account_settings.py dashboard/test_portal_account_safety.py dashboard/test_portal_unified.py -q` and `node --check dashboard/static/portal.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Account settings opens `/portal#settings`, which replaces the job list with the settings panel. Popover still has theme and sign out. Added PATCH `/api/u/auth/me`, POST `/api/u/auth/password` (scrypt, current password, other sessions revoked), and POST `/api/u/auth/logout-all`. Resume uses the existing `/api/u/resume` API. Notifications omitted.

## Evidence

pass. Settings markers 0 → panel plus five sections on disk and on Pi `/portal` 200. Guardrail: held.

## Results (immutable)

2026-12-01T16:34-05:00 — `.venv/bin/python -m pytest dashboard/test_portal_account_settings.py dashboard/test_portal_account_safety.py dashboard/test_portal_unified.py -q` → 17 passed. `node --check dashboard/static/portal.js` exit 0.

Pi backup `/home/yoges/backup-portal-settings-1628/user_portal_db.py`. Rsynced `dashboard/user_portal_db.py` (portal HTML/JS/CSS and `http_portal.py` already matched Mac md5). `systemctl --user restart jobhunter-prod.service` → active. Loopback `GET /portal` 200, 25495 bytes, with `portal-account-settings`, `id="portal-settings"`, `portal-settings-profile`, `portal-settings-preferences`, `portal-settings-resume`, `portal-settings-session`, `portal-settings-about`, `portal-settings-1`, `portal-theme-toggle`, `id="portal-signout"`, `jd_format.js`, `skills_extract.js`. Absent: `value="stuck"`, `portal-settings-notifications`. Served `portal.js` contains `#settings`, `logout-all`, `/api/u/auth/password`, `/api/u/resume`. `GET /` 200.

## Addendum
