# Theme picker shows every shipped theme

- **question** — Do Account Theme and Settings pickers list every shipped theme with correct labels (and cheap colorful previews) on portal and OmniDex?
- **success** — picker choice count equals `THEME_ORDER.length` (11) on portal settings radios + both portal selects + OmniDex select; labels match ORDER; cache query bumped; chromatic chip tokens from themes-color-2 unchanged
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. Only edit `theme.js`, `theme.css`, and cache-bust queries on `portal.html`/`index.html`. Do not regress themes-color-2 chromatic chip palettes. Surgical Pi deploy only.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-04T00:14-05:00` **open** `cursor:grok47` node `picker-complete-2026-12-04-cursor-grok47` parent `none` files: `dashboard/static/theme.js`, `dashboard/static/theme.css`, `dashboard/static/portal.html`, `dashboard/static/index.html`
- `2026-12-04T00:16-05:00` **closed** `cursor:grok47` node `picker-complete-2026-12-04-cursor-grok47` evidence `pass`

## picker-complete-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/theme.js`, `dashboard/static/theme.css`, `dashboard/static/portal.html`, `dashboard/static/index.html`
- **parent** — none
- **type** — change
- **intent** — Rebuild theme selects/radios from THEME_ORDER with labels and cheap swatch previews so every shipped theme appears on Account and Settings.
- **hypothesis** — If theme.js rebuilds select options and settings radios from THEME_ORDER with swatch CSS vars (and HTML only cache-busts), then shown theme count moves from ~7 static / append-only to 11 labeled choices with previews, without changing chromatic chip token blocks.
- **metric** — theme choices shown (settings radios + portal selects + OmniDex select), count; baseline ~7 static options (Paper/Slate/Forest/Ink missing until append); target 11 matching THEME_ORDER labels; guardrail themes-color-2 chip palettes (classic `--meta-yoe` / light chromatic edges) untouched; cache query returned
- **change** — Rebuild selects/radios from THEME_ORDER with swatch vars; additive picker CSS; cache `themes-picker-1`; Pi surgical rsync
- **evidence** — pass. Shown themes 7 → 11. Contrast light-min 4.62; accents 7/7/7/6 held. Cache themes-picker-1 live on Pi.
- **results** — `attempts/theme-picker-complete/picker-complete-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/theme-picker-complete/picker-complete-2026-12-04-cursor-grok47.md`

## Stopped

- 2026-12-04 — done — success metric met — 11 themes shown; cache themes-picker-1; chromatic chips held

