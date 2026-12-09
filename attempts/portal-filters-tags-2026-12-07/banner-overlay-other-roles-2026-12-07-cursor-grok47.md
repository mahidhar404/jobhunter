# banner-overlay-other-roles-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — location-title-hover-2026-12-07-cursor-grok47 (`attempts/portal-filters-tags-2026-12-07/location-title-hover-2026-12-07-cursor-grok47.md`)
- **type** — change
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- **since** — 2026-12-07T07:10-05:00

## Intent

Two changes from Yogesh's screenshots.

1. **Blank strip → overlay pill.**
   - `#ux-banner-slot` is a fixed 26 px strip with a bottom border between the search row and the first job row. It reserves space even when the "N new since last visit" notice is dismissed or absent.
   - The slot takes zero layout space (height, margin and border all 0).
   - The notice (and the live "N new jobs · Show" chip, sharing the same spot so there is only one pill) renders as a small rounded floating pill over the top of the list. Theme-aware background, border, shadow; ~26 px tall.
   - Appearing, disappearing or changing text moves nothing.
   - Show / Show all / × / live Show behaviour unchanged.
2. **"N other roles at company" next to the action buttons.**
   - The toggle moves from its own block under the actions row into `.actions-row`, after the status buttons, with `.act`-family styling (same height, radius and font size). It keeps the count badge, label and chevron.
   - The roles table (dropdown) still opens below the row and works the same.
   - No toggle and no gap when the company has no other roles. Appending it at the end never moves the existing buttons.

## Preflight

- **Slot:**
  - `portal.html` has `<div class="ux-banner-slot" id="ux-banner-slot">` between `.list-search` and `#job-list`.
  - `portal.css` `.ux-banner-slot` has height 26 px plus `border-bottom`; at ≤900 it is `grid-area: msg`. `.has-live > #ux-banner { display: none }`.
  - `portal_extras.css` sets `#ux-banner-slot > #ux-banner` to height 100%.
  - `portal_extras.js` `paintBanner` inserts `#ux-banner` into the slot, and `portal.js` `paintLiveChip` appends `#live-chip` to the slot, so live already replaces the banner there (one strip).
- **Other roles:** `portal.js` `sameCompanyHtml(job)` returns `.portal-roles` (toggle `data-act="same-co"` plus the table when `state.sameCoFor === job.id`). `renderDetail` puts it after `.actions-row` in `.path-band`. The click handler is on `#dossier` `[data-act]`.
- **Tests:** `test_portal_extras.js` checks `ux-banner-fresh`/`ux-banner-x` markup and `#ux-banner … display: flex`. No test references `ux-banner-slot` height or `portal-roles`.

## Hypothesis

If the slot becomes a zero-height, overflow-visible, pointer-events-none flex box and its single visible child (banner or live chip) is a ~26 px rounded pill hanging over the list top, then:
- the gap from the search row bottom to the first row top drops from 26 px (plus border) to 0;
- the pill shows on load and both themes and at 800 px;
- ×, Show, Show all and live keep their behaviour, with one pill at a time and CLS 0.

If `sameCompanyHtml` is split so the toggle renders as the last child of `.actions-row` (`.act`-styled, same height as the status buttons) and the table stays below, then:
- the toggle sits on the button row at 1440 (one line);
- the row wraps without overflow at 900 and 800;
- there is no toggle and no gap for a company with no other roles;
- the dropdown still opens and selects a role, with CLS 0.

## Metric

Fixture `/tmp/portal-bo` (dummy `bo1@example.test`, previous visit reset so the banner shows).
- **R1:**
  - gap in px = first `.job-row` top − `.list-search` bottom, with the banner shown, after × and after reload; baseline → target 0 (±0.5) in every state;
  - slot height 26 → 0; slot border 1 → 0;
  - pill height 24–28 px with border-radius ≥ 10 px; pill rect does not intersect the first row's `.ttl` (the title);
  - one visible pill when the live chip is active (banner hidden, chip shown);
  - × (has `aria-label`), Show and live Show reachable by keyboard focus;
  - CLS on load, ×, Show, Show all, live → 0 (the load figure may keep baseline's pre-existing value);
  - widths 1440 and 800, dark and light.
- **R2:**
  - toggle parent is `.actions-row` and it is the last child;
  - toggle height equals the status button height (±1 px);
  - row line count: 1 at 1440, no horizontal overflow (`scrollWidth ≤ clientWidth`) at 900 and 800;
  - no `.portal-roles-toggle` and no empty `.portal-roles` for a no-other-roles company;
  - dropdown opens (table rows > 0), clicking a role selects it (detail title changes);
  - status button x-positions unchanged before → after the toggle appears; CLS 0.
- **Load requests** unchanged (13).
- **Suites:**
  - `node --check` on changed JS;
  - `test_portal_extras.js`, `test_filter_drawer.js`, `test_jobs_map.js`, `test_list_search.js` (run only);
  - other `dashboard/test_*.js` with no new failures (four already-failing suites may stay failing).
- **baseline** — Results, "Measure".
- **guardrail** — never submit; fixture/dummy only; `list_search.js` untouched; static-only deploy (no restart) with sha256 match.

## Change

- **R1, `portal.css` `#portal-app .ux-banner-slot`:**
  - Before: a fixed 26 px strip with a bottom border.
  - After: `position: relative; z-index: 30;` zero height, margin, padding and border; `overflow: visible`; `pointer-events: none`; a flex row that centres its child.
  - New `.ux-banner-slot > #ux-banner, .ux-banner-slot > .live-chip` pill: 20 px tall, `margin-top: 1px`, `border-radius: 999px`, `--border-hi` border, `--bg-elev` background, shadow (lighter on light/offwhite), `pointer-events: auto`.
  - `.live-chip` drops `height: 100%`; `.live-chip-btn` becomes a 16 px rounded button.
  - The existing `.has-live > #ux-banner { display: none }` keeps it to one pill.
  - z-index 30 stays under the sticky `#jh-findbar` (35), which holds the search suggestions and the Filters drawer. That rules out overlapping the findbar, so the pill is 20 px (not 26–28): the gap from the first row's top to its title is 21.9 px.
- **R1, `portal_extras.css`:** the leftover `#ux-banner-slot > #ux-banner { height: 100% … }` slot rule is removed. Show/Show all are 16 px rounded; × is 18×16 round with no auto margin.
- **R2, `portal.js`:**
  - `sameCompanyHtml` → `sameCompanyParts(job)` returns `{toggle, table}` or null.
  - `renderDetail` appends `sameCo.toggle` as the last child of `.actions-row` (class `act portal-roles-toggle`; badge, label, chevron, `data-act="same-co"` unchanged). The open table renders in `.portal-roles` right after the row.
  - No other roles → nothing rendered.
- **R2, `portal.css`:**
  - `#dossier .actions-row .portal-roles-toggle` uses the `.act` box with a 4 px vertical padding and a 14 px badge, so it matches neighbours at 24 px (36 px at ≤900 from `.act`).
  - Label ellipsis with `max-width: 40ch`; `.portal-roles` margin 0.
  - ≤900: `.status-seg` changes from `flex: 1 1 auto` to `0 1 auto` so the toggle sits next to Applied instead of at the far right.
- **Stamps:** `portal.html` css/js `&amp;bo=banner-overlay-1`; `portal.js` extras css `&bo=banner-overlay-1`.
- **`test_portal_extras.js`:** asserts the slot is zero-height/borderless/pointer-events none, the shared 999px pill rule, and the toggle as the last `.act` in `.actions-row`. No existing test asserted the old slot.

## Evidence

`pass`:
- search→first-row gap 26 → 0 px in every state and width;
- slot 26 px + 1 px border → 0/0;
- pill 20 px tall, radius 999px, title overlap 0;
- one pill when live is active;
- CLS 0 for Show, Show all, live, live Show and ×; load 0.0003 (= baseline);
- toggle last in `.actions-row` at 24/36 px = status height, 1 line at 1440/900/800, no overflow, wraps at 420;
- buttons never move;
- dropdown opens (10 rows) and selects a role;
- 13 requests;
- no new suite failures;
- Pi sha256 match, no restart.

## Results (immutable)

### Measure (this node is the baseline)

Fixture `/tmp/portal-bo` (rebuilt from `build_bo.py`: 1208 jobs, BASE_REV 774300, plus `job-five9b` so five9 has 1 other role; `bo1@example.test`; previous visit reset to 2026-12-07T12:00Z). Command: `.venv/bin/python3 /tmp/portal-bo/measure_bo.py before` (1440) and `before-narrow --narrow` (900/800).
- **R1:**
  - Gap 26 px in every state: load, Show, Show all, live, ×, reload-dismissed, at 1440/900/800. The strip stays after ×.
  - Slot h 26 plus border-bottom 1 px; banner a full-width row (radius 0, transparent).
  - CLS: load 0.0003 (`job-row is-new` decoration, pre-existing); Show / Show all / live / × all 0.
  - 13 load requests.
- **R2:**
  - The toggle sits in its own `.portal-roles` block under `.actions-row` (32.4 px tall, radius 8, 12 px font). Status buttons are 24 px (36 px at ≤900).
  - No toggle for Country Only Fixture. Dropdown 10 rows; picking job-1036 selects it. CLS 0.
- Screenshots `/tmp/portal-bo/before-r1-*.png`, `before-r2-*.png`, `before-narrow-r1-*`, `before-narrow-r2-*`.

### After

Fixture rebuilt and server restarted; stale fixture snaps trashed. Command `measure_bo.py after`; narrow re-run `after-narrow --narrow` after the `.status-seg` fix.
- **R1, 1440 dark:**
  - load: gap 0, slot h 0 (borders 0, position relative), pill 219×20 at y 94.8 (1 px under the findbar), radius 999px, shadow, `pillOverTtl` 0, CLS 0.0003 (= baseline, same source);
  - Show → "Show all", CLS 0; Show all → "Show", CLS 0;
  - live arrival: pills = [`live-chip`] only ("1 new job · Show"), CLS 0; live Show → banner back, CLS 0;
  - ×: pills [], gap 0, CLS 0; reload: still dismissed, gap 0.
- **R1, other themes and widths:** 1440 light has the pill background rgb(255,255,255). At 900/800 dark and light: gap 0, pill 20 px centred in the list drawer, title overlap 0, load CLS 0 (800-dark 0.0002 `mstat` header, also in baseline).
- **R1, focus:** Show and × take focus (`aria-label="Dismiss"`); live Show takes focus.
- **R1, stacking** (`probe2.py`, `elementFromPoint` at the pill centre):
  - 800 Filters open → `jh-fd-label` (drawer above the pill);
  - search typing → `jh-search-label` (search UI above);
  - account menu doesn't reach the pill;
  - 1440 drawer docks beside the list, no overlap.
- **R1, overlap:** the pill covers the first row's company line (98.8–115.7) for its width while visible; title clear. Clicks on the covered company text hit the pill; the rest of the row selects.
- **R2:**
  - 1440 dark/light: toggle in the row and last, h 24 = status 24, radius 4px and font 10px = status; lines 1; overflow false. Xs [356, 484.3, 599.8, 687.7] with the toggle vs [356, 484.3, 599.8] without, so appending never moves buttons.
  - Dropdown open: 10 table rows under the row, CLS 0. Pick → "ML Engineer 1036".
  - No other roles: no toggle, no `.portal-roles`.
  - 900/800 dark/light (after the `.status-seg` fix): toggle h 36 = status 36, xs [12, 136.3, 251.8, 339.7], lines 1, overflow false, CLS 0.
  - 420 (extra check): wraps to line 2, no overflow.
  - The label at `40ch` is not clipped (scrollWidth = clientWidth, `probe3.py`).
- Load requests 13 (= baseline).
- Screenshots `/tmp/portal-bo/`:
  - R1: `after-r1-load-1440-{dark,light}.png`, `after-r1-show-1440-dark.png`, `after-r1-live-1440-dark.png`, `after-r1-dismissed-1440-dark.png`, `after-narrow-r1-load-{900,800}-{dark,light}.png`, `after-r1-filters-{1440,800}.png`, `after-r1-profile-{1440,800}.png`;
  - R2: `after-r2-1440-{dark,light}-{one,none,many}.png`, `after-r2-1440-{dark,light}-dropdown.png`, `after-narrow-r2-{900,800}-{dark,light}-{one,many,none}.png`, `after-r2-420-dark-many.png`.

### Suites

- `node --check` passes on portal.js, portal_extras.js and test_portal_extras.js.
- `test_portal_extras.js` ok (with the new slot/pill/toggle assertions); `test_filter_drawer.js` pass 32; `test_jobs_map.js` checks 80; `test_list_search.js` pass 51 (run only).
- All other `dashboard/test_*.js` are green except the same four already failing (`test_jobs_paging`, `test_list_seen_label`, `test_list_tag_dedupe`, `test_source_filter_catalog`).
- `pytest dashboard/test_portal*.py`: 70 passed (`portal-roles-3` stamp kept).

### Deploy

- Pi pre-hashes matched the Mac baselines from the last deploy (portal.js `4ea341cf…`, portal.css `3edda021…`, portal.html `f489093f…`). Pi `portal_extras.css` (`2439c435…`) diffed against the Mac copy shows only this node's hunk.
- Backup: `/home/yoges/job-hunter-staging/backup-pre-banner-overlay-2026-12-07/dashboard/static/`.
- scp of the 4 files; sha256 identical on both sides:
  - portal.js `d30c4401…`
  - portal.css `b90eb968…`
  - portal.html `9ab62ce2…`
  - portal_extras.css `1a6acc9b…`
- Checks:
  - `/portal` 200 with 2 `bo=banner-overlay-1` stamps.
  - The stamped portal.js is 200 (has `sameCompanyParts` and the bumped extras CSS stamp); portal.css 200 (pill rule); bumped portal_extras.css 200.
  - `/api/u/auth/me` 401 without a cookie; `/api/stats` 200 on loopback.
  - `system-health?fresh=1` integrity_ok True; Tailscale `/portal` 200 from the Mac; service active. No restart (static only).
- Cleanup: fixture server stopped; fixture snaps (`r42-*`, `r774302-*`) and `data/jd_work_mode_cache.json` (301 `job-*` fixture keys) trashed.

### Not fixed here (pre-existing)

Region-filter CLS 0.1383 (location-title-hover node), sources `job-row is-new` ×3 twice. Best guess:
- The keyed list patch keeps surviving row nodes and moves them to new indices when rows above them drop out.
- The full-catalog fetch that the region change triggers lands outside the 500 ms input-exclusion window, so the reorder counts as layout shift.
- Candidate fix (own node): a scroll-to-top / fresh render on filter change, or patching rows without reusing moved nodes.

## Addendum
