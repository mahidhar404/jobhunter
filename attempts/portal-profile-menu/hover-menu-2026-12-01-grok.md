# hover-menu-2026-12-01-grok

- **owner** — cursor:portal-profile
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/portal.html, dashboard/static/portal.css, dashboard/static/portal.js
- **since** — 2026-12-01T15:34-05:00

## Intent

Replace the signed-in name / theme / sign-out strip with a compact OmniDex profile symbol whose hover panel groups account, preferences, sign out, and About / Contact.

## Hypothesis

If the header profile control uses the brand-popover hover and focus-within pattern, then `/portal` HTML contains `profile-menu` and `profile-popover`, portal pytest stays green, and `node --check portal.js` exits 0, without adding admin tools or a password endpoint.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — profile menu markers present, portal tests green, JS syntax ok
- **baseline** — header is `#portal-user-email` plus `#portal-theme-toggle` plus `#portal-signout` with no `profile-menu`
- **target** — `id="profile-menu"` and `id="profile-popover"` in portal.html; pytest `test_portal_unified.py` and `test_portal_account_safety.py` pass; `node --check portal.js` return code 0; prod `GET /portal` 200 contains `profile-menu`
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (this task does not fill); no admin OmniDex controls; `jd_format` wiring left intact if present; no secrets; RBAC unchanged; `index.html` not edited
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_unified.py dashboard/test_portal_account_safety.py -q` and `node --check dashboard/static/portal.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Profile menu markup is in `portal.html`. CSS, JS behavior, and filter parity were not finished on this node.

## Evidence

Verdict: partial. `id="profile-menu"` is in portal.html. pytest and `node --check` were not run on this node. Guardrail: held (no admin controls, no password endpoint).

passed: HTML marker. failed: behavior, tests, deploy. next: thorough-fix-2026-12-01-grok.

## Results (immutable)

2026-12-01T15:40-05:00 — `portal.html` contains `id="profile-menu"`, `id="profile-popover"`, `id="portal-signout"`, `id="portal-theme-toggle"`, About and Contact dialogs. `portal.css` and `portal.js` had no `profile-menu` rules or handlers at close. Metric not fully run. Forked to `attempts/portal-parity/thorough-fix-2026-12-01-grok.md`.

## Addendum

Empty unless a later note is required.
