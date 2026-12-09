# Portal themes

- **question** — Can the user portal offer more than a binary light/dark switch while Classic stays the default OmniDex look?
- **success** — portal theme ids with matching token blocks from 2 to 7, default classic, personal OmniDex without theme.js
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. Portal-only. Do not restyle personal OmniDex. Keep profile popover, filters, and jd_format.
- **status** — done

## Claims

- `2026-12-01T16:20-05:00` **open** `cursor:portal-theme` node `multi-theme-2026-12-01-grok` parent `none` files: `dashboard/static/theme.js`, `dashboard/static/theme.css`, `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/test_portal_b.py`
- `2026-12-01T16:25-05:00` **closed** `cursor:portal-theme` node `multi-theme-2026-12-01-grok` evidence `pass`

## multi-theme-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-theme
- **files** — `dashboard/static/theme.js`, `dashboard/static/theme.css`, `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/test_portal_b.py`, `dashboard/test_portal_unified.py`
- **parent** — none
- **type** — change
- **intent** — Portal Preferences offers a compact multi-theme picker that persists a theme id and restyles OmniDex tokens, with Classic unchanged as the default.
- **hypothesis** — If the portal select writes `jh_portal_theme` and `theme.css` overrides tokens for classic, dim, light, contrast, midnight, offwhite, and umber, then the portal document lists 7 theme ids and `theme.css` defines 7 `html[data-theme]` blocks, default resolve classic, without adding theme assets to personal OmniDex.
- **metric** — portal theme ids with matching token blocks, count; baseline 2; target 7; guardrail personal OmniDex theme-free
- **change** — Portal theme `<select>` persists `jh_portal_theme` and sets `data-theme`. Token blocks for 7 ids live in `theme.css`. Classic stays `#000`.
- **evidence** — pass. Theme ids 2 → 7. Live `/portal` and `/theme.css` include every id. Personal `/` has no `/theme.js`.
- **results** — `attempts/portal-themes/multi-theme-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-themes/multi-theme-2026-12-01-grok.md`

## Stopped

- 2026-12-01 — done — success metric met and guardrails held — 7 theme ids, default classic
