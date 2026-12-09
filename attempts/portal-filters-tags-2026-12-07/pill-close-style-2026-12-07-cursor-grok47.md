# pill-close-style-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — banner-overlay-other-roles-2026-12-07-cursor-grok47 (`attempts/portal-filters-tags-2026-12-07/banner-overlay-other-roles-2026-12-07-cursor-grok47.md`)
- **type** — change
- **files** — `dashboard/static/portal_extras.css`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- **since** — 2026-12-07T08:10-05:00

## Intent

Yogesh's screenshot shows the × on the floating "N new since last visit" pill drawing a blue circle/ring that sticks out past the pill's rounded end.
- The × becomes a plain cross: muted by default; on hover and on `:focus-visible` it only turns red (theme `--red`, ~120 ms transition, slightly bolder). There is no ring, outline, shadow, border or background circle in any state.
- Show / Show all and the live chip's Show keep their look, but any focus/hover ring must stay inside the pill (inset).
- Pill size, position and CLS are unchanged.

## Preflight

- **`portal_extras.css` `.ux-banner .ux-banner-x:hover, :focus-visible`:**
  - colour `--text`, background `--hover`, `outline: 2px solid var(--blue)`, `outline-offset: 1px`. The pill rule `#ux-banner-slot > #ux-banner .ux-banner-x` makes it an 18×16 `border-radius: 999px` box, so the hover/focus background plus the outline read as a blue circle past the pill's 4 px right padding.
- **`portal.css` `#portal-app .live-chip-btn:hover, :focus-visible`:** `outline: 2px solid var(--blue)` with `outline-offset: 1px`; the 16 px button sits in a 20 px pill, so the ring reaches 1 px outside the pill border.
- **Banner Show (`.ux-banner .ux-btn`):** no focus rule, so the UA `outline: auto` applies on `:focus-visible`.
- **Live chip:** it has no ×; its only button is Show/Refresh.
- **Theme:** `--red` exists per theme (dark `#e05555`, light `#c62828`, contrast `#ff7373`, …).

## Hypothesis

If the × drops its outline, background and radius-box states and only changes `color` to `var(--red)` (with `font-weight: 700`) on `:hover`/`:focus-visible`, and the pill's Show buttons use an inset focus ring (`outline-offset: -2px`), then:
- in every × state (default, hover, focus-visible, active), computed outline is none or 0, box-shadow none, border 0, background transparent;
- × colour equals `--red` on hover and focus-visible;
- the × box, and the Show outline box, sit inside the pill box;
- pill 20 px tall at the same position, CLS 0, at 1440 and 800, dark and light.

## Metric

Fixture `/tmp/portal-pill` (dummy `pill1@example.test`, previous visit reset so the pill shows). Headless Chrome at 1440 and 800, themes dark and light.
- **×, per state** (default, hover, keyboard focus via Tab from Show, active via mouse-down):
  - computed `outline-style` none or `outline-width` 0px;
  - `box-shadow` none;
  - `border-*-width` 0px;
  - `background-color` alpha 0;
  - `color` (red on hover and focus-visible, computed equals the theme `--red`);
  - `:focus-visible` matched on the keyboard state.
- **Containment:** × rect plus outline extent ⊆ pill rect (±0.5 px). Same for the focused Show (rect expanded by outline width + offset when outline is not none).
- **Pill:** h 20; x/y unchanged before → after; CLS 0 across hover/focus/active.
- **Suites:**
  - `node --check` on changed JS;
  - `test_portal_extras.js` (plus a check on the new × states), `test_filter_drawer.js`, `test_jobs_map.js`, `test_list_search.js` (run only);
  - other `dashboard/test_*.js` with no new failures (four already failing).
- **baseline** — Results, "Measure".
- **guardrail** — never submit; fixture/dummy only; `list_search.js` untouched; static-only deploy, no restart, sha256 match.

## Change

- **`portal_extras.css`:**
  - `.ux-banner .ux-banner-x` base adds `outline: none; box-shadow: none; transition: color 120ms ease`. (`border: 0` and `background: transparent` were already there.)
  - New `:hover, :focus-visible, :active` rule: `background: transparent; outline: none; box-shadow: none`.
  - `:hover, :focus-visible` is now `color: var(--red, #e5484d); font-weight: 700`. Before: `--text` colour, `--hover` background, `outline: 2px solid var(--blue)` at offset 1px.
  - Pill × box `border-radius: 999px` → `0`.
  - New `#ux-banner-slot > #ux-banner .ux-btn:focus-visible { outline: 2px solid var(--blue); outline-offset: -2px }` (Show / Show all inset ring instead of the UA `auto` ring).
- **`portal.css`:** `#portal-app .live-chip-btn:hover, :focus-visible` `outline-offset` 1px → −2px (inset). The live chip has no ×.
- **Stamps:** `portal.html` css/js `&amp;pc=pill-close-1`; `portal.js` extras css `&pc=pill-close-1`.
- **`test_portal_extras.js`:** asserts no ring/background/blue in any `.ux-banner-x` rule, `var(--red)` on `:hover, :focus-visible`, and the inset Show focus ring.

## Evidence

`pass`:
- × in every state (default/hover/keyboard focus/active) × 1440/800 × dark/light: outline none, box-shadow none, border 0, background alpha 0, box inside the pill, centred (dy 0);
- colour = theme `--red` on hover and focus-visible (dark rgb(224,85,85), light rgb(166,45,39)), weight 700, transition `color 0.12s`;
- Show and live Show focus rings inset (−2px) and inside the pill;
- pill rect unchanged; CLS 0;
- 24/24 assertion groups pass;
- no new suite failures; Pi sha256 match, no restart.

## Results (immutable)

### Measure (this node is the baseline)

Fixture `/tmp/portal-pill` (`build_pill.py`: 1208 jobs, BASE_REV 774500, `pill1@example.test`, previous visit reset to 2026-12-07T12:00Z). Command `.venv/bin/python3 /tmp/portal-pill/measure_pill.py before`, at 1440/800 and dark/light:
- **× default:** outline none, colour muted (dark rgb(82,88,96), light rgb(100,116,139)), inside the pill.
- **× hover, keyboard focus (`:focus-visible` true) and active:** `outline: 2px solid` offset 1px, background `--hover` (rgba 0.03 / 0.043), colour `--text`. `inside: false`: the ring extends past the pill edge, as in Yogesh's screenshot.
- **Show keyboard focus:** UA `outline: auto` 1px.
- **Live chip Show:** derived from CSS, `outline: 2px` offset +1px on a 16px button in a 20px pill, so 3px past the button and outside the pill.
- **Pill:** 219.1×20 at (59.9, 94.8) at 1440 and (290.4, 130) at 800; CLS 0.
- **Screenshots:** `/tmp/portal-pill/before-{1440,800}_{dark,light}-{default,x-hover,x-focus,show-focus}.png`.

### After

Command `measure_pill.py after`. A first run reported light `isRed: false` because the harness read `--red` at `:root` (#c62828). `theme.css` overrides `--red` to #a62d27 below the root for light themes. The harness now resolves `var(--red)` in the pill's scope, and that second run is the record.
- **× default:** outline none, box-shadow none, border 0 on all sides, background rgba(0,0,0,0), muted colour, inside, centre dy 0.
- **× hover:** same box with colour = `--red` (dark rgb(224,85,85), light rgb(166,45,39)), weight 700, inside.
- **× keyboard focus** (Tab from Show; `:focus-visible` true): same as hover, red and bold, no ring, inside.
- **× active** (mouse down): no ring, no background, inside. Releasing outside did not dismiss (banner still present).
- **Show keyboard focus:** `outline: 2px solid` offset −2px, inside. **Live chip Show** (synthetic chip with the live markup, keyboard focus): offset −2px, inside.
- **Pill:** rect identical to before at both widths; CLS 0 in all 4 contexts.
- 24 assertion groups (4 contexts × 6 checks), 0 failures (script in node run log).
- **Screenshots:** `/tmp/portal-pill/after-{1440,800}_{dark,light}-{default,x-hover,x-focus,show-focus,live-show-focus}.png`.

### Suites

- `node --check` passes on portal.js and test_portal_extras.js.
- `test_portal_extras.js` ok (with the new × / Show ring assertions); `test_filter_drawer.js` pass 32; `test_jobs_map.js` checks 80; `test_list_search.js` pass 51 (run only).
- All other `dashboard/test_*.js` are green except the same four already failing.
- `pytest dashboard/test_portal*.py`: 70 passed.

### Deploy

- Pi pre-hashes matched the Mac baselines from the last deploy (portal.js `d30c4401…`, portal.css `b90eb968…`, portal.html `9ab62ce2…`, portal_extras.css `1a6acc9b…`).
- Backup: `/home/yoges/job-hunter-staging/backup-pre-pill-close-2026-12-07/dashboard/static/`.
- scp of the 4 files; sha256 identical on both sides:
  - portal.js `6641e0a8…`
  - portal.css `a041c994…`
  - portal.html `25f5bbf9…`
  - portal_extras.css `4cb828d2…`
- Checks:
  - `/portal` 200 with 2 `pc=pill-close-1` stamps; the portal.js extras CSS stamp has `pc=pill-close-1`, and that URL returns 200 with the red rule.
  - `/api/u/auth/me` 401 without a cookie; `/api/stats` 200 on loopback.
  - `system-health?fresh=1` integrity_ok True; Tailscale `/portal` 200 from the Mac; service active. No restart.
- Cleanup: fixture server stopped; fixture snaps (`r42-*`, `r774501-*`) and `data/jd_work_mode_cache.json` (301 `job-*` keys) trashed.

## Addendum
