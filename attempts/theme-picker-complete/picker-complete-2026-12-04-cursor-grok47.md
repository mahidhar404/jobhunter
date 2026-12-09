# picker-complete-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/theme.js, dashboard/static/theme.css, dashboard/static/portal.html, dashboard/static/index.html
- **since** — 2026-12-04T00:14-05:00

## Intent

Rebuild Account/Settings theme pickers from THEME_ORDER so every shipped theme shows with correct labels and cheap colorful swatches on portal and OmniDex.

## Hypothesis

If theme.js rebuilds select options and settings radios from THEME_ORDER with swatch CSS vars (and HTML only cache-busts), then shown theme count moves from ~7 static options to 11 labeled choices with previews, without changing chromatic chip token blocks from themes-color-2.

Belief this fork changes (forks only): n/a — root

## Metric

- **name** — theme choices shown (settings radios + portal/auth selects + OmniDex select)
- **baseline** — ~7 static HTML options; Paper/Slate/Forest/Ink only via append
- **target** — 11 choices, labels match THEME_ORDER, swatches present on settings radios
- **guardrail** — do not alter per-theme chromatic chip/meta token blocks; surgical Pi deploy; never-submit / CAPTCHA / EEO / dummy-only
- **repeat** — count `JHTheme.ORDER.length` and DOM `[data-theme-choice]` / select options after bind; curl theme assets with new cache query; `node --test dashboard/test_theme_contrast.js`

## Change

theme.js rebuilds selects and `#portal-settings-themes` radios from THEME_ORDER (11) with labels + per-theme swatch CSS vars. theme.css adds `.jh-theme-swatch` / `.jh-theme-choice` only (no palette token edits). portal.html + index.html cache-bust `themes-color-2` → `themes-picker-1`. Surgical Pi rsync of those four files.

## Evidence

Verdict: pass. theme choices 7 static → 11 shown (target 11). Guardrail: held (contrast light-min 4.62; accents 7/7/7/6; classic black + paper edges intact; sha Mac=Pi).

## Results (immutable)

- `THEME_ORDER` length **11**: Classic, Dim, Slate, Midnight, Forest, Umber, Contrast, Light, Off-white, Paper, Ink
- `node --test dashboard/test_theme_contrast.js` → OK; checked 242; light-min **4.62**; accents light/offwhite/paper=7, ink=6
- Cache query: **`themes-picker-1`** (`theme.css?v=themes-picker-1`, `theme.js?v=themes-picker-1`)
- Pi loopback + Tailscale: portal/index serve `themes-picker-1`; `GET /theme.js?v=themes-picker-1` 200; sha256 theme.css/js Mac=Pi `2a5eef59…` / `40e83e09…`
- Live `/portal` auth Theme accessible name lists all 11 concatenated (Classic…PaperInk)
- Static HTML radios remain 7 (cache-bust-only constraint); runtime `fillRadios`/`fillSelect` rebuild to 11 with swatches

## Addendum
