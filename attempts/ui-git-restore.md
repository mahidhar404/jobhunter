# Restore classic OmniDex UI from git

- **question** — Can the personal OmniDex shell match the long-standing git UI (commit c27b451, 2026-10-13) after session theme and light-mode chrome is removed?
- **success** — classic markers on `dashboard/static/index.html` (title OmniDex, `--bg: #000000`, `--panel: #000000`, no `/theme.css`) from working-tree hash `bb0910bb` (theme.css + light boot present) to HEAD classic plus only ops-preset, dupes chip, and keyword-gap hooks; listed pytest green; live `GET /` 200 with those markers.
- **guardrails** — never submit, never CAPTCHA, never guess EEO, no autofill, no secrets, no commit/push. Keep portal backend, CSP, gzip, ETag/304, account safety. Do not delete Pi satellite pages. Portal may keep its own theme.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-01T14:23-0500` **open** `cursor:ui-git` node `restore-classic-2026-12-01-grok` parent `none` files: `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/static/login.html`, `dashboard/test_portal_unified.py`
- `2026-12-01T14:30-0500` **closed** `cursor:ui-git` node `restore-classic-2026-12-01-grok` evidence `pass`

## restore-classic-2026-12-01-grok

- **status** — closed
- **owner** — cursor:ui-git
- **files** — `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/static/login.html`, `dashboard/test_portal_unified.py`
- **parent** — none
- **type** — change
- **intent** — Put the personal OmniDex shell back on the October git UI and drop session light-theme chrome.
- **hypothesis** — If `index.html` is restored from HEAD `c27b451` and theme.css/theme.js/light boot are removed from the OmniDex and login load path, then the shell shows classic `--bg`/`--panel` `#000000` with no light-first paint, and the listed dashboard pytest modules stay green.
- **metric** — classic marker set (title, `--bg`, `--panel`, absence of `/theme.css` on index) plus pytest pass count; baseline working tree index sha256 `bb0910bbe2974458097c8313c3546c62cd22c7ecbbebe6f66cb29cf8717388a0` links `/theme.css` and paints `jh_theme`; target HEAD classic markers and listed tests pass; guardrail portal `GET /portal` 200 and satellite HTML files untouched.
- **change** — index.html restored from `c27b451` plus ops-preset, Dupes, and keyword-gap hooks; theme.css/theme.js and app.js light toggle removed from the OmniDex and login load path
- **evidence** — pass. Pi `GET /` 200 with classic `--bg`/`--panel` `#000000` and no `/theme.css`; pytest 94 passed
- **results** — `attempts/ui-git-restore/restore-classic-2026-12-01-grok.md` section Results
- **documents** — `attempts/ui-git-restore/restore-classic-2026-12-01-grok.md`

- `2026-12-01T14:30-0500` **closed** `cursor:ui-git` node `restore-classic-2026-12-01-grok` evidence `pass`

## Stopped

- 2026-12-01 — done — success metric met and guardrails held — classic markers on Pi `GET /` 200, pytest 94 passed
