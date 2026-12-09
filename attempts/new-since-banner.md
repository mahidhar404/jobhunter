# New since last visit banner — one line

- **question** — Can the “new since last visit” strip be one brief line (green N new + since last visit + Show) instead of stacked Show these / Dismiss?
- **success** — banner is one visual/DOM line with green count, Show button, optional ×; stamp new-since-1; findbar left alone if already Search|Filters one row on disk
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; do not expand into unrelated portal chrome beyond banner (+ findbar only if still broken)
- **status** — solving

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-05T11:04-05:00` **open** `cursor:grok47` node `banner-oneline-2026-12-05-cursor-grok47` parent `none` files: `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.js`, `dashboard/test_portal_extras.js`
- `2026-12-05T11:06-05:00` **closed** `cursor:grok47` node `banner-oneline-2026-12-05-cursor-grok47` evidence `partial`

## banner-oneline-2026-12-05-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — dashboard/static/portal_extras.js, dashboard/static/portal_extras.css, dashboard/static/portal.js, dashboard/static/portal.html, dashboard/test_portal_extras.js
- **parent** — none
- **type** — change
- **intent** — One-line dense “N new since last visit [Show] [×]” banner
- **hypothesis** — If paintBanner + #ux-banner CSS become one nowrap row with green count and Show (+×), then multi-line Show these/Dismiss stacking goes away without touching findbar (already OK on disk) or PLAYBOOK rules.
- **metric** — banner one-line markup+CSS; stamp new-since-1; extras tests still pass; baseline multi-line Show these/Dismiss
- **change** — paintBanner one-line green N new + Show + ×; CSS nowrap flex; cache new-since-1; findbar untouched
- **evidence** — partial, Mac tests+stamps ok; Pi offline so live stamp pending
- **results** — `attempts/new-since-banner/banner-oneline-2026-12-05-cursor-grok47.md` section Results
- **documents** — `attempts/new-since-banner/banner-oneline-2026-12-05-cursor-grok47.md`

## Stopped

- 2026-12-05 — solving (await Pi) — Mac banner metric met; Pi SSH/Tailscale timed out after retry — deploy via `/tmp/new-since-banner-deploy.sh` when online
