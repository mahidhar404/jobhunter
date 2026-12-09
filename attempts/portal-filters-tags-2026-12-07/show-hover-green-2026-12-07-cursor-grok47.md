# show-hover-green-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — hide-removal-title-hover-pill-2026-12-07-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal_extras.css`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- **since** — 2026-12-07T09:00-05:00

## Intent

The text of both pill Show buttons turns the theme green on hover and keyboard focus. The buttons are the "N new since last visit" notice Show (including its active Show all state) and the live "N new jobs" chip Show.

## Hypothesis

If `.ux-banner-show` and `.live-chip-btn[data-live="show"]` get `color: var(--green)` on `:hover` / `:focus-visible` with a 120 ms colour transition, then:
- the Show text colour goes from `--text` (dark rgb(210,214,220), light rgb(15,23,42)) to `--green`, the same variable as the "N new" count (dark rgb(61,191,138) #3dbf8a, light rgb(20,101,44) #14652c), on hover and focus-visible at 1440/800 in dark and light;
- the button bounding boxes stay identical across rest, hover and focus-visible, and CLS stays 0;
- border, background, inset focus ring and the × stay unchanged.

## Metric

- **name** — computed `color` of each Show button (notice, notice Show all, live chip) at rest, hover and focus-visible; bounding box per state; CLS; × colour unchanged; light-theme contrast of the green against the pill background.
- **baseline** — measured by this node before the change, recorded in Results.
- **target**
  - hover and focus-visible colour = the resolved `--green` (equal to the `.ux-banner-fresh` / `.live-chip-n` colour) in all 12 cases (3 buttons × 2 themes × 2 widths);
  - rest colour unchanged;
  - bounding boxes identical within 0.1 px; CLS 0;
  - light contrast ≥ 4.5:1.
- **guardrail** — never submit; fixture DB plus a dummy `@example.test` account in `/tmp` only; × behaviour unchanged; inset focus rules unchanged; list_search.js untouched; deploy only changed files with a sha256 match; no restart (no Python).
- **repeat** — `.venv/bin/python3 /tmp/portal-show-green/measure_sg.py <before|after>`; `node dashboard/test_portal_extras.js`.

## Change

- `dashboard/static/portal_extras.css`:
  - `.ux-banner .ux-banner-show { transition: color 120ms ease; }`;
  - `.ux-banner .ux-banner-show:hover, .ux-banner .ux-banner-show:focus-visible { color: var(--green, #3ecf8e); }`.
  - This covers the notice Show and its pressed Show all state, which is already green at rest.
- `dashboard/static/portal.css`: the same two rules on `#portal-app .live-chip-btn[data-live="show"]`. Refresh is not included.
- Nothing else changed: border, background, size, the inset focus rules and the × rules are untouched.
- The same `--green` the "N new" count uses. No light override was needed: light resolves to #14652c, 7.17:1 on the white pill.
- Stamps: `sg=show-green-1` on portal.css and portal.js in `portal.html`, and on the portal_extras.css load in `portal.js`.
- `dashboard/test_portal_extras.js`: asserts both hover/focus-visible rules set only `color: var(--green…)` and that both have the 120 ms colour transition.

## Evidence

pass:
- Show text equals the "N new" green on hover and focus-visible in 12 of 12 cases (3 buttons × dark/light × 1440/800): dark rgb(61,191,138), light rgb(20,101,44).
- Rest colour unchanged.
- Border, background, shadow, outline, button box, pill box and font weight are identical to the baseline (268 fields, 0 diffs).
- CLS over the state changes is 0. The × is unchanged.
- 4 files deployed with matching sha256; no restart.

## Results (immutable)

### Baseline (`/tmp/portal-show-green/before.json`, `before.log`)

Fixture `/tmp/portal-show-green` (BASE_REV 775900, dummy `sg1@example.test`), headless Chrome, 1440/800 × dark/light:
- Notice Show and live Show text = `--text` at rest, hover and focus-visible: dark rgb(210,214,220), light rgb(15,23,42).
- Show all = green in every state.
- `transition: all 0s`.
- Boxes identical across states (notice 46.55×16, Show all 61.53×16, live 46.55×16).
- CLS over the rest/hover/focus sequence 0.
- × rest/hover: dark rgb(82,88,96) → rgb(224,85,85); light rgb(100,116,139) → rgb(166,45,39).
- Reference "N new" green: dark rgb(61,191,138), light rgb(20,101,44).

### After (`after.json`, `after.log`; `measure_sg.py after`)

| width / theme | notice Show rest → hover / focus-visible | Show all (rest / hover / focus) | live Show rest → hover / focus-visible | "N new" green |
|---|---|---|---|---|
| 1440 dark | rgb(210,214,220) → rgb(61,191,138) / rgb(61,191,138) | rgb(61,191,138) ×3 | rgb(210,214,220) → rgb(61,191,138) / rgb(61,191,138) | rgb(61,191,138) |
| 1440 light | rgb(15,23,42) → rgb(20,101,44) / rgb(20,101,44) | rgb(20,101,44) ×3 | rgb(15,23,42) → rgb(20,101,44) / rgb(20,101,44) | rgb(20,101,44) |
| 800 dark | as 1440 dark | as 1440 dark | as 1440 dark | rgb(61,191,138) |
| 800 light | as 1440 light | as 1440 light | as 1440 light | rgb(20,101,44) |

- Transition `color 0.12s` on all three buttons.
- Before vs after, comparing `border`, `bg`, `shadow`, `outline`, `box`, `pill` and `weight` for 3 buttons × 3 states × 4 runs, plus the × colour at rest and hover: 268 fields, 0 diffs. Bounding boxes are identical across states, and focus-visible keeps the inset 1px blue ring.
- CLS over each rest/hover/focus sequence: 0 in all 12.
- Whole-run CLS is 0.0001–0.0004, before and after alike. It comes from the Show all click re-filtering the list, not from the pill.
- Contrast: light #14652c on #fff = 7.17:1; on the Show all tint ≈ 6.18:1; dark #3dbf8a on #000 = 9.02:1.
- Screenshots: `/tmp/portal-show-green/after-{1440,800}_{dark,light}-{notice,showall,live}-{rest,hover,focus}.png`, plus the matching `before-*`.

### Suites

- `test_portal_extras.js` (including the new hover-colour checks), `test_filter_drawer.js`, `test_jobs_map.js`, `test_list_search.js` exit 0.
- Still failing, unrelated and unchanged: `test_jobs_paging` (hideClearanceFilter), `test_list_seen_label` and `test_list_tag_dedupe` (jobShowsUnresolvedUrlBadge), `test_source_filter_catalog` (document.createElement).
- `node --check portal.js` ok. No Python touched, so no pytest run.

### Deploy (Pi `/home/yoges/job-hunter-staging/dashboard/static`)

- Pi pre-hashes equal the previous deploy (portal.css 10e4e9d1…, portal_extras.css 044804f3…, portal.js c5efa5fa…, portal.html 8cd4c8b9…). The Mac diffs vs those copies contain only this node's edits.
- Backup: `backup-pre-show-green-2026-12-07/dashboard/static/{portal.css, portal_extras.css, portal.js, portal.html}`.
- sha256 matched on Mac and Pi for all 4:
  - `portal.css` 98cac61c2a01a969fd0082859e676568304448d4b63bedbc4b4977c4e256719a
  - `portal_extras.css` 0cf9f96ba2c11b15fbcbe9558636dd3122169f702f3ce2f2e73bedcbb8dd1828
  - `portal.js` 815e9d3279ce33dc7cc81ac824595164c42ec74b135b34db208f12085cb5c193
  - `portal.html` fae5d0822c065c54da37b492331c97de85bc7f4f4c226f1245c41a3e45b92d12
- Post checks: `/portal` 200 with 2 `sg=show-green-1` stamps; `/api/u/auth/me` 401 without a cookie; `/api/stats` 200 on loopback; both new CSS rules served; `/api/system-health?fresh=1` integrity_ok True; Tailscale `/portal` 200 from the Mac.
- No restart (CSS/JS/HTML only).
- Cleanup: fixture server on :8797 stopped; trashed `data/portal_catalog_snap/r775912-*` and `r775913-*`, plus the fixture-only `data/jd_work_mode_cache.json`.

## Addendum
