# restore-baseline-2026-12-01-grok

- **owner** — cursor:ui-baseline
- **status** — closed
- **parent** — none
- **type** — change
- **files** — `dashboard/static/index.html`, `dashboard/static/login.html`, `dashboard/static/theme.css`, `dashboard/static/theme.js`
- **since** — 2026-12-01T13:15-05:00

## Intent

Make the default OmniDex and user-portal render use the pre-session palette and fonts, with light mode only as an explicit toggle, and keep every baseline control.

## Hypothesis

If the default theme ignores `prefers-color-scheme` and the dark tokens match the 2026-11-27 production `:root`, then default-palette mismatches fall from the OS-light override plus `--panel-2: #0a0a0a` to 0, and baseline controls missing stays 0, without weakening auth, CSP, or caching.

Belief this fork changes: n/a — root.

## Metric

- **name** — default-palette mismatches vs the 2026-11-27 production `:root`, plus in-scope baseline controls missing
- **baseline** — this node measures before the edit: OS light is the unset default; `--panel-2` is `#0a0a0a` in `theme.css`; login on the Mac tree dropped Orbitron / `.login-brand` / `omnidex-beta.js?v=beta2`; control ids missing vs the Nov 27 index is 0
- **target** — 0 default-palette mismatches and 0 missing baseline controls
- **guardrail** — never submit, never CAPTCHA, never guess EEO; no autofill, fastfill, PartyRock, or LinkedIn-resolve edits; CSP nonces, auth cookies, ETag/304, gzip, account safety, and portal RBAC unchanged
- **repeat** — compare `/tmp/ui-baseline-20261127/index.html` `:root` to `theme.css` `html[data-theme="dark"]` and to `index.html` `:root`; `node --check` on changed JS; pytest list in the task

## Change

Default theme no longer follows the OS. Dark tokens match the 2026-11-27 `:root` (`--panel-2: #000000`; dark `--surface-2` removed). Login brand restored. Light mode stays opt-in.

## Evidence

Verdict: pass. Default-palette mismatches 2 → 0 (target 0). Baseline controls missing 0 → 0 (target 0). Guardrail: held.

## Results (immutable)

Baseline: Pi copies in `/home/yoges/backup-unified-deploy-20261201-121022/dashboard/static/` with preserved mtimes `index.html` 2026-11-27 09:11:38Z, `app.js` 2026-11-27 11:03:45Z, `login.html` 2026-11-23 16:22:23Z. The backup directory was created 2026-12-01 during the session, but those mtimes are the last production UI before any Dec 1 write. No older dashboard backup exists (`backup-*` before that date is systemd/LinkedIn only). Git `51f2148` is 2026-10-13 and is older than the UI that was on the Pi. No `portal.html` in that backup or in git history. Portal case: new this session.

Before: index ids 120 vs baseline 118; only additions `theme-toggle-btn` and `omnidex-theme-color`. JS functions only in baseline: 0. Onclicks only in baseline: 0. Style block equal to baseline after removing the light override (157759 vs 155881 bytes). Drift: unset theme followed `prefers-color-scheme`; `theme.css` dark `--panel-2` was `#0a0a0a` and dark `--surface-2` was `#14161a`; Mac `login.html` had dropped Orbitron, `.login-brand`, and `/omnidex-beta.js?v=beta2`.

After: unset `jh_theme` resolves to `dark`. Dark `--panel-2` is `#000000`. Dark `--surface-2` is unset, matching the baseline index rule that referenced it. Login has Orbitron, `.login-brand`, and `omnidex-beta.js?v=beta2`, plus the existing portal link and the `theme.css`/`theme.js` links the tests require. Light blocks and the toggle remain.

| feature | baseline | before | after |
|---|---|---|---|
| Region, source, search, highlight, sort, mode, YOE, posted, salary, flags | present | present | present |
| Queue tabs, pagination, JD view, status actions, Restore, Cart, Applied edit | present | present | present |
| System Health, Beta menu, poll, prune | present | present | present |
| Login Orbitron / `.login-brand` / beta script | present | missing on Mac tree | present |
| Light theme | absent | OS default | opt-in toggle |
| User portal | absent | new page | kept; default palette matches OmniDex |

Tests: `.venv/bin/python -m pytest -q` on the eight requested files plus `dashboard/test_portal_b.py` — 111 passed, 0 failed, 5.83s. `node --check dashboard/static/theme.js` exit 0. No other JS file changed.

Deploy backup: `/home/yoges/backup-ui-baseline-181713/`. Uploaded the four static files. sha256 prefixes match Mac and Pi (`index` a332cc8b, `login` 7af545b6, `theme.css` 08acc716, `theme.js` bd5b32ec). One `systemctl --user restart jobhunter-prod.service` so the process-cached build id picked up the new static digest. `jobhunter-linkedin-chrome.service` stayed active. Loopback: `GET /` 200, `GET /portal` 200, `GET /api/jobs?queue=open&limit=5` 200, `GET /api/system-health` 200. Served stamp `51f2148-a332cc8b-…-08acc716-…-bd5b32ec-…`. `/theme.js` contains `return readStoredTheme() || "dark"`. `/theme.css` contains `--panel-2: #000000`. `/` no longer contains `prefers-color-scheme`.

## Addendum
