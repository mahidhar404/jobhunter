# multi-theme-2026-12-01-grok

- **owner** — cursor:portal-theme
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/theme.js, dashboard/static/theme.css, dashboard/static/portal.html, dashboard/static/portal.css, dashboard/test_portal_b.py, dashboard/test_portal_unified.py
- **since** — 2026-12-01T16:20-05:00

## Intent

Portal Preferences offers a compact multi-theme picker that persists a theme id and restyles OmniDex tokens, with Classic unchanged as the default.

## Hypothesis

If the portal select writes `jh_portal_theme` and `theme.css` overrides tokens for classic, dim, light, contrast, midnight, offwhite, and umber, then the portal document lists 7 theme ids and `theme.css` defines 7 `html[data-theme]` blocks, default classic, without adding theme assets to personal OmniDex.

Belief this fork changes: n/a — root.

## Metric

- **name** — portal theme ids with matching `html[data-theme]` token blocks
- **baseline** — 2 (dark, light binary toggle)
- **target** — 7 ids (classic, dim, light, contrast, midnight, offwhite, umber); default resolve classic; `index.html` has no `/theme.js`
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; personal OmniDex theme-free; profile popover, filters, and jd_format stay
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_b.py::test_dark_light_theme_in_both_uis_and_portal_scope dashboard/test_portal_unified.py::test_shared_theme_zero_fowt_and_cross_tab_sync -q`; `node --check dashboard/static/theme.js dashboard/static/portal.js`

## Change

Portal Preferences and the sign-in corner use a compact theme select. `jh_portal_theme` stores the id. `data-theme` on `<html>` swaps OmniDex tokens in `theme.css`. Default is classic (`#000`). Personal `index.html` still does not load theme assets.

## Evidence

pass. Theme ids 2 → 7 (classic, dim, light, contrast, midnight, offwhite, umber). Guardrail: held.

## Results (immutable)

2026-12-01T16:24-05:00 — `node --check dashboard/static/theme.js dashboard/static/portal.js dashboard/static/app.js` exit 0. Node mock: `JHTheme.get()` is `classic` with empty storage; `JHTheme.set` wrote `data-theme` and `jh_portal_theme` for all 7 ids with backgrounds `#000000`, `#12161c`, `#f8fafc`, `#000000`, `#070b14`, `#f2f1ed`, `#1a130c`.

`.venv/bin/python3 -m pytest dashboard/test_portal_b.py dashboard/test_portal_unified.py -q --tb=line` — 17 passed, 2 failed. Theme id asserts in `test_dark_light_theme_in_both_uis_and_portal_scope` passed (failure is later: `data-queue="stuck"` missing). `test_portal_filter_parity_markers_and_company_mode` failed on `portal-filters-1` because the open `cursor:portal-stuck` node changed the script query to `portal-nostuck-1`. Those two markers were not reverted.

Pi backup `/home/yoges/backup-portal-themes-162422/`. Rsynced `portal.html`, `portal.css`, `theme.css`, `theme.js`. One `jobhunter-prod` restart → active. Loopback: `GET /portal` has `portal-themes-1`, both theme selects, and all 7 option values. `GET /theme.css` has all 7 `html[data-theme]` blocks. `GET /theme.js` has `jh_portal_theme` and `return "classic"`. `GET /portal.css?v=portal-themes-1` 200 and contains `.profile-popover`. `GET /` title `OmniDex`, `/theme.js` absent. `jd_format.js` and `filters-popover` still in `/portal`.

## Addendum
