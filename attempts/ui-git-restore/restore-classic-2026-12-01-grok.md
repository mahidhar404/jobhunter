# restore-classic-2026-12-01-grok

- **owner** — cursor:ui-git
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/index.html, dashboard/static/app.js, dashboard/static/login.html, dashboard/test_portal_unified.py
- **since** — 2026-12-01T14:23-0500

## Intent

Put the personal OmniDex shell back on the October git UI and drop session light-theme chrome.

## Hypothesis

If `index.html` is restored from HEAD `c27b451` and theme.css/theme.js/light boot are removed from the OmniDex and login load path, then the shell shows classic `--bg`/`--panel` `#000000` with no light-first paint, and the listed dashboard pytest modules stay green.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — classic index markers plus listed pytest result
- **baseline** — working tree `index.html` sha256 `bb0910bbe2974458097c8313c3546c62cd22c7ecbbebe6f66cb29cf8717388a0` (196988 bytes) links `/theme.css` and boots `jh_theme`; HEAD blob sha256 `9c6957c64e6ae74b9fed15046e2a81c8170baf70c648ea739b8141350a7e0b4d` (156862 bytes), last touched by `c27b451` 2026-10-13
- **target** — index title `OmniDex`, `--bg: #000000`, `--panel: #000000`, no `/theme.css` and no `jh_theme` in index or login; listed pytest modules pass
- **guardrail** — portal files and Python security/caching stay; no submit/CAPTCHA/EEO
- **repeat** — `shasum -a 256 dashboard/static/index.html`; `rg -n "theme.css|jh_theme|--bg:|--panel:" dashboard/static/index.html dashboard/static/login.html`; `.venv/bin/python -m pytest -q dashboard/test_http_caching.py dashboard/test_system_health.py dashboard/test_portal_unified.py dashboard/test_security_headers.py dashboard/test_http_static_gzip.py dashboard/test_http_routes.py`

## Change

Restored `dashboard/static/index.html` from git HEAD blob last committed in `c27b451` (2026-10-13), then re-added only the ops-preset controls, Dupes chip, `ops_filter_presets.js`, and hidden keyword-gap slot. Removed the OmniDex/login theme.css and theme.js tags and the `app.js` light-theme toggle. Login keeps Orbitron, `.login-brand`, and `omnidex-beta.js`. Portal theme files were left in place. `test_portal_unified.py` and `test_portal_b.py` now require the classic dark shell on index.

## Evidence

pass. Classic markers present on disk and on Pi `GET /` 200. Listed pytest 94 passed. Guardrail held: `/portal` 200, six satellite routes 200, Python security files untouched.

## Results (immutable)

Classic commit: `c27b451` 2026-10-13 06:49:23 -0400 (`Ship uncommitted poll, dashboard, PartyRock, and Windows runtime work...`). Repo HEAD remains `51f2148`. HEAD index sha256 `9c6957c64e6ae74b9fed15046e2a81c8170baf70c648ea739b8141350a7e0b4d` (156862 bytes). Restored working index sha256 `5ac1554b0036d01fc66a412bb1fbbe469b3c4cf69a782050cdc60f6a7384b399` (158192 bytes) after the four feature hooks.

Session UI removed from the OmniDex load path: `/theme.css`, `/theme.js`, inline `jh_theme` boot, `:root[data-theme="light"]` / `#f6f8fa` / `#f8fafc`, and `app.js` `applyTheme` / `JHTheme`. Login dropped the same theme tags. Kept: ops presets, Dupes chip, keyword-gap hook, login Orbitron / `.login-brand` / `omnidex-beta.js?v=beta2`, portal link.

`node --check` on `app.js`, `theme.js`, `ops_filter_presets.js`, `portal.js`: exit 0.

`.venv/bin/python -m pytest -q dashboard/test_http_caching.py dashboard/test_system_health.py dashboard/test_portal_unified.py dashboard/test_security_headers.py dashboard/test_http_static_gzip.py dashboard/test_http_routes.py` → 94 passed in 11.59s.

Pi backup: `/home/yoges/backup-ui-git-restore-192529/` (pre-restore index 196988 bytes, app.js 591343, login 6315). Deployed index.html, app.js, login.html. `systemctl --user restart jobhunter-prod.service` → active.

Pi `GET http://127.0.0.1:8788/` 200, 158922 bytes (nonce + `?v=` stamp). Markers true: `<title>OmniDex</title>`, `--bg: #000000;`, `--panel: #000000;`, `color-scheme:dark;background:#000000`. Absent: `/theme.css`, `/theme.js`, `jh_theme`, `data-theme="light"`, `#f6f8fa`, `#f8fafc`. Stamped app.js `?v=51f2148-5ac1554b-e08d5467-...`. `/login` 200 with Orbitron, login-brand, omnidex-beta.js, no theme.css. `/portal` 200. Satellites 200: `/market`, `/hive`, `/applicant/dashboard`, `/pipeline-demo`, `/cover-letter`, `/tools`. Satellite HTML files were not deleted.

## Addendum
