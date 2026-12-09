# UI baseline restore

- **question** — Can OmniDex and the user portal default to the pre-session look while keeping every original control and the current security and cache behavior?
- **success** — default-palette mismatches from the OS-light default plus drifted dark tokens to 0, and baseline controls missing stays 0
- **guardrails** — never submit, never CAPTCHA, never guess EEO; no autofill, fastfill, PartyRock, or LinkedIn-resolve edits; do not weaken CSP, auth cookies, ETag/304, gzip, account safety, or portal RBAC
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-01T13:15-05:00` **open** `cursor:ui-baseline` node `restore-baseline-2026-12-01-grok` parent `none` files: `dashboard/static/index.html`, `dashboard/static/login.html`, `dashboard/static/theme.css`, `dashboard/static/theme.js`
- `2026-12-01T13:20-05:00` **closed** `cursor:ui-baseline` node `restore-baseline-2026-12-01-grok` evidence `pass`

## restore-baseline-2026-12-01-grok

- **status** — closed
- **owner** — cursor:ui-baseline
- **files** — `dashboard/static/index.html`, `dashboard/static/login.html`, `dashboard/static/theme.css`, `dashboard/static/theme.js`
- **parent** — none
- **type** — change
- **intent** — Restore the pre-session default palette and login brand, with light mode opt-in only.
- **hypothesis** — If the default theme ignores `prefers-color-scheme` and the dark tokens match the 2026-11-27 production `:root`, then default-palette mismatches fall to 0 and baseline controls missing stays 0 without breaking auth, CSP, or caching.
- **metric** — default-palette mismatches, count; baseline OS-light default plus `--panel-2: #0a0a0a`; target 0; guardrail auth and CSP unchanged. Controls missing, count; baseline 0; target 0.
- **change** — Default theme is dark unless `jh_theme` is `light`. Dark tokens match the Nov 27 `:root`. Login brand restored.
- **evidence** — pass, palette mismatches 0, controls missing 0
- **results** — `attempts/ui-baseline-restore/restore-baseline-2026-12-01-grok.md` section Results
- **documents** — `attempts/ui-baseline-restore/restore-baseline-2026-12-01-grok.md`

## Stopped

- 2026-12-01 — done — success metric met and guardrails hold — palette mismatches 0, controls missing 0
