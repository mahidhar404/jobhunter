# Paper and multi-theme contrast

- **question** — Can OmniDex and the portal offer a cream paper theme plus other distinct themes whose chips, borders, and JD highlights stay readable and keep real color personality?
- **success** — light-scheme chip text ≥ 4.5:1 on fill (0 failures), and each light theme shows ≥ 3 distinct non-gray chromatic accents (header blue + meta hues), with paper present and both shells loading theme.js
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. Classic pitch-black `:root` meta hex stays. Do not replace the Pi `index.html` wholesale. No secrets. Do not edit portal.js / jd_format.js / skills_extract.js while other agents own them.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-03T19:10-05:00` **open** `cursor:grok47` node `paper-contrast-2026-12-03-cursor-grok47` parent `none` files: `dashboard/static/theme.css`, `dashboard/static/theme.js`, `dashboard/static/index.html`, `dashboard/test_theme_contrast.js`, `dashboard/test_portal_b.py`, `dashboard/test_portal_unified.py`
- `2026-12-03T19:25-05:00` **closed** `cursor:grok47` node `paper-contrast-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T19:33-05:00` **open** `cursor:grok47` node `color-richness-2026-12-03-cursor-grok47` parent `paper-contrast-2026-12-03-cursor-grok47` files: `dashboard/static/theme.css`, `dashboard/static/index.html`, `dashboard/static/portal.html`, `dashboard/test_theme_contrast.js`
- `2026-12-03T19:40-05:00` **closed** `cursor:grok47` node `color-richness-2026-12-03-cursor-grok47` evidence `pass`

## paper-contrast-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/theme.css`, `dashboard/static/theme.js`, `dashboard/static/index.html`, `dashboard/test_theme_contrast.js`, `dashboard/test_portal_b.py`, `dashboard/test_portal_unified.py`
- **parent** — none
- **type** — change
- **intent** — Ship paper and more themes with ink-on-light chips, and persist a picker on portal and personal OmniDex.
- **hypothesis** — If light, off-white, paper, and ink set dark chip tokens on `body` and both shells load `theme.js` with separate local keys, then chip text under 4.5:1 drops from 16 to 0 and paper is selectable, without changing classic `:root` meta hex.
- **metric** — light-scheme chip text tokens under 4.5:1 vs composited fill, count; baseline 16 (all 16 off-white meta colors; paper absent); target 0 on light, off-white, paper, and ink; guardrail classic `--meta-yoe: #fde047` and `--bg: #000000` remain
- **change** — Paper, slate, forest, and ink palettes. Light, off-white, paper, and ink set dark chip ink on `body`. Portal stores `jh_portal_theme`. OmniDex stores `jh_omnidex_theme` and loads `theme.js`.
- **evidence** — pass. Failing light-scheme chip tokens 16 → 0. Light minimum 5.13:1. 242 tokens checked. Classic `--meta-yoe: #fde047` kept.
- **results** — `attempts/multi-theme-paper/paper-contrast-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/multi-theme-paper/paper-contrast-2026-12-03-cursor-grok47.md`
- **forked-by:** `color-richness-2026-12-03-cursor-grok47`

## color-richness-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/theme.css`, `dashboard/static/index.html`, `dashboard/static/portal.html`, `dashboard/test_theme_contrast.js`
- **parent** — paper-contrast-2026-12-03-cursor-grok47
- **type** — fork
- **intent** — Restore saturated per-theme chip borders, fills, and meta hues on light themes without losing chip-text contrast.
- **hypothesis** — If each light theme sets dark jewel meta text plus vivid mid-tone edges and chromatic dim fills (instead of text=edge charcoal), then every light theme keeps chip text ≥ 4.5:1 on fill and shows ≥ 3 distinct non-gray chromatic accents, without changing classic `--meta-yoe: #fde047` or `--bg: #000000`.
- **metric** — light-min contrast ≥ 4.5 with 0 failing chip tokens; ≥ 3 non-gray chromatic accents per light theme; guardrail classic YOE + black bg
- **change** — Per-theme body palettes from Flexoki / Solarized / Latte / Primer token model; chip borders use `-edge`; cache `themes-color-2`
- **evidence** — pass. light-min 4.62; accents 7/7/7/6; classic YOE + black held
- **results** — `attempts/multi-theme-paper/color-richness-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/multi-theme-paper/color-richness-2026-12-03-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — light-min 4.62; ≥3 chromatic accents per light theme; cache themes-color-2
