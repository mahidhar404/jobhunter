# Portal profile menu

- **question** — Can the signed-in portal replace the flat account strip with a compact OmniDex profile symbol that expands on hover?
- **success** — profile menu markers from absent to present in portal HTML, with portal pytest green and `node --check portal.js` exit 0
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (this task does not fill). No admin OmniDex tools. Keep RBAC. Do not read secrets. Leave `jd_format` wiring intact if present. Do not edit personal `index.html`.
- **status** — stopped

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-01T15:34-05:00` **open** `cursor:portal-profile` node `hover-menu-2026-12-01-grok` parent `none` files: `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`
- `2026-12-01T15:40-05:00` **closed** `cursor:portal-profile` node `hover-menu-2026-12-01-grok` evidence `partial`

## hover-menu-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-profile
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`
- **parent** — none
- **type** — change
- **intent** — Replace the signed-in name / theme / sign-out strip with a compact OmniDex profile symbol whose hover panel groups account, preferences, sign out, and About / Contact.
- **hypothesis** — If the header profile control uses the brand-popover hover and focus-within pattern, then `/portal` HTML contains `profile-menu` and `profile-popover`, portal pytest stays green, and `node --check portal.js` exits 0, without adding admin tools or a password endpoint.
- **metric** — profile menu markers present, portal tests green, JS syntax ok; baseline flat header strip; target `profile-menu` plus green pytest and node check; guardrail no admin controls and no password fiction
- **change** — profile menu markup landed in portal.html; behavior and filter parity moved to `attempts/portal-parity.md`
- **evidence** — partial. Markup only (`profile-menu` in portal.html). CSS, JS, and filters not measured here.
- **forked-by** — `thorough-fix-2026-12-01-grok`
- **results** — `attempts/portal-profile-menu/hover-menu-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-profile-menu/hover-menu-2026-12-01-grok.md`

## Stopped

- 2026-12-01 — stopped — scope moved to portal-parity before this node’s metric was run — markup only 
