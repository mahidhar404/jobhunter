# paper-contrast-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/theme.css, dashboard/static/theme.js, dashboard/static/index.html, dashboard/test_theme_contrast.js, dashboard/test_portal_b.py, dashboard/test_portal_unified.py
- **since** — 2026-12-03T19:10-05:00

## Intent

Ship a cream paper theme and other distinct themes whose chips, borders, fills, and JD highlights stay readable, with a persisting picker on portal and personal OmniDex.

## Hypothesis

If light, off-white, paper, and ink set dark chip tokens on `body` and both shells load `theme.js` with separate local keys, then chip text under 4.5:1 drops from 16 to 0 and paper is selectable, without changing classic `:root` meta hex.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — light-scheme chip text tokens under 4.5:1 against the composited chip fill
- **baseline** — 16. Measured on current `theme.css` before the edit: all 16 off-white meta text colors fail (YOE `#fde047` is 1.17:1 on `#f2f1ed`). Light YOE edge `#fde68a` is 1.19:1. No `paper` block.
- **target** — 0 failing text tokens on light, off-white, paper, and ink. Paper theme present. Both `index.html` and `portal.html` load `theme.js`.
- **guardrail** — classic `--bg: #000000` and `--meta-yoe: #fde047` stay. Never submit, never CAPTCHA, never guess EEO.
- **repeat** — `node dashboard/test_theme_contrast.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Added paper, slate, forest, and ink. Light, off-white, paper, and ink set dark chip and JD-highlight tokens on `body`. Portal keeps `jh_portal_theme`. Personal OmniDex loads `theme.js` and stores `jh_omnidex_theme`.

## Evidence

pass. Failing light-scheme chip tokens 16 → 0 (target 0). Light minimum 5.13:1 across 242 tokens. Guardrail held: classic `--meta-yoe: #fde047` and `--bg: #000000` remain.

## Results (immutable)

`node dashboard/test_theme_contrast.js` → `OK test_theme_contrast` / `checked 242 light-min 5.13`.

Baseline before the edit: 16 of 16 off-white meta text colors under 4.5:1 (YOE `#fde047` on `#f2f1ed` was 1.17:1). No paper block.

`pytest dashboard/test_portal_b.py::test_dark_light_theme_in_both_uis_and_portal_scope dashboard/test_portal_unified.py::test_shared_theme_zero_fowt_and_cross_tab_sync` → 2 passed.

Pi rsync `theme.css` and `theme.js` only. sha256 `6050e92b325dda00b3d4df167a88be3c1697d78134a24b4f84af56e2159d5556` and `d40d94fe4086969f088cff8937222fe6ad1a2b8cccc3a3a8f472a021ca09b33b` match Mac, Pi disk, and loopback `GET /theme.css?v=themes-paper-1` (200, 27219 bytes) and `GET /theme.js` (200, 7580 bytes). Both bodies contain `paper`, `#f4efe4`, `--meta-yoe: #6b3e0a`. `GET /` contains `themes-paper-1` twice. `GET /portal` contains `/theme.js`. Cache-Control `public, max-age=0, must-revalidate`. No service restart from this deploy. Index hash on Pi already matched the Mac file, so `index.html` was not recopied.

Spot check of salary, 8+ YRS, US, clearance, staffing, direct apply, expresskaam, and skill chips: paper is warm cream with dark ink chips and underlined source link; classic stays black with the bright meta chips.

## Addendum
