# color-richness-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — paper-contrast-2026-12-03-cursor-grok47
- **type** — fork
- **files** — dashboard/static/theme.css, dashboard/static/index.html, dashboard/static/portal.html, dashboard/test_theme_contrast.js
- **since** — 2026-12-03T19:33-05:00

## Intent

Restore saturated per-theme chip borders, fills, and meta hues on light/paper/off-white/ink without losing chip-text contrast.

## Hypothesis

If each light theme sets dark jewel meta text plus vivid mid-tone edges and chromatic dim fills (instead of text=edge charcoal), then every light theme keeps chip text ≥ 4.5:1 on fill and shows ≥ 3 distinct non-gray chromatic accents, without changing classic `--meta-yoe: #fde047` or `--bg: #000000`.

Belief this fork changes (forks only): readable contrast does not require flattening edges and fills to the same dark ink as the text.

## Metric

- **name** — light-scheme chip text vs fill contrast minimum; distinct non-gray chromatic chrome accents per light theme (header `--blue` + meta text hues with chroma > 20)
- **baseline** — contrast pass (light-min 5.13, 0 failures) but body override sets edge=text for all light themes (visually charcoal); chromatic accent count treated as collapsed (shared drab body block)
- **target** — light-min ≥ 4.5 and 0 failing chip tokens; each of light/offwhite/paper/ink has ≥ 3 distinct non-gray chromatic accents among `--blue` and meta text tokens; classic YOE and black bg unchanged
- **guardrail** — classic `--meta-yoe: #fde047` and `--bg: #000000`; never submit / CAPTCHA / EEO; do not edit portal.js, jd_format.js, skills_extract.js
- **repeat** — `node dashboard/test_theme_contrast.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Split the shared charcoal body override into four research-backed palettes. Token model from Flexoki (600 text / 400 edge on cream), Primer (fg + muted/subtle fill), Catppuccin Latte (cool light accents), Solarized Light (warm cream accents), Radix (step scales). Chip/JD borders use `-edge`. Cache `themes-color-2`.

Sources: https://stephango.com/flexoki , https://catppuccin.com/palette/ , https://ethanschoonover.com/solarized/ , https://www.primer.style/product/primitives/color/

## Evidence

pass. light-min 4.62 (≥4.5). Accents light/offwhite/paper=7, ink=6 (≥3). Classic `--meta-yoe: #fde047` and `--bg: #000000` held. Pi sha256 theme.css matches; `GET /theme.css?v=themes-color-2` 200.

## Results (immutable)

Research: Flexoki light uses 600 accents for text and 400 for lighter UI; Primer pairs dark `fg` with chromatic `muted`/`subtle` fills; Latte keeps peach/teal/mauve/blue distinct on cool base; Solarized Light keeps eight wheel accents on cream base3. Raw Flexoki/Solarized 600 often fail our stricter text-on-fill check, so text is darkened from those hues while edges stay 400/mid.

`node dashboard/test_theme_contrast.js` → `OK test_theme_contrast` / `checked 242 light-min 4.62 accents {"light":7,"offwhite":7,"paper":7,"ink":6}`.

Pi deploy: rsync `theme.css` + cache-bust `index.html`/`portal.html`. sha256 `b8d69f80425a292ef921d570038bb198e3e4a8cd4bd83b02d98317723ce1e538`. Served `theme.css?v=themes-color-2` (37325 bytes). No service restart.

## Addendum
