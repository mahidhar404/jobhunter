# glitch-hardening-2026-12-06-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — findbar-list-tweaks-2026-12-06-cursor-grok47
- **type** — change
- **files** — dashboard/static/portal.js, dashboard/static/portal.css, dashboard/static/portal.html, dashboard/static/portal_extras.js, dashboard/static/portal_extras.css, dashboard/static/jobs_map.js, dashboard/static/jobs_map.css, dashboard/test_portal_extras.js, dashboard/test_jobs_map.js
- **since** — 2026-12-06T09:24-05:00

## Intent

Put the row region inline (green plain text, right of the title) and remove the measurable glitches in the /portal Open list, the "N new since last visit" banner, the top status counts, and the Map/Open active state.

## Hypothesis

If each glitch's root cause (found by measurement first) gets the smallest fix and the region moves onto the title line with the virtual row height constant kept equal to the real DOM row height, then: layout-shift (CLS) after first paint during the scripted scenarios drops to ≤ 0.01, row/banner/count DOM text mutations with unchanged values drop to 0, the Map button is active whenever the map is open (and Open when the list is), without console errors or broken JS/Python tests.

Belief this fork changes (forks only): n/a — child of a closed pass node; new variable set.

## Metric

Measured with headless system Chrome via Playwright against `dashboard/portal_standalone.py` serving a fixture `jobs.db` + dummy `@example.test` account under `/tmp/portal-glitch/` (no real data, no prod).

- **name**
  1. Region inline: region element on the title line (|Δtop| ≤ 2 px vs title), computed colour = theme green, background transparent, border 0; title `text-overflow: ellipsis`; region never wraps.
  2. Row height: measured DOM height of unselected rows vs the portal.js virtual row height constant (mismatch px; count of rows whose height ≠ constant).
  3. List glitch: CLS (PerformanceObserver `layout-shift`, `hadRecentInput=false`) summed after first paint per scenario; count of `.job-row` element replacements (MutationObserver childList on the list container) during idle stamp polls / extras idle start with no data change.
  4. Banner: number of banner text/visibility mutations whose value did not change; banner appear/disappear shift (px of list top offset change).
  5. Counts: sequence of values shown for each top status count across load + clicks; count of text mutations that do not change the value; intermediate values seen.
  6. Map/Open active state: Map button active class/aria when map open, Open active when list open, across initial load, reload on map, back/forward, `/portal?job=<id>`, 10× toggle.
  7. Console errors (count).
- **baseline** — measured by this node before any edit (Results § Baseline)
- **target** — (1) all four region conditions true at 1280/1440/1920; (2) mismatch 0 px; (3) CLS ≤ 0.01 per scenario after first paint, 0 row replacements during idle polls; (4) 0 no-op banner mutations, 0 px list shift from banner toggles; (5) one value per count per data state, 0 no-op mutations, 0 intermediate values; (6) active state correct in every listed case; (7) 0 console errors
- **guardrail** — `node --check` on changed JS; `node dashboard/test_list_search.js`, `test_portal_extras.js`, `test_filter_drawer.js`, `test_jobs_map.js`; portal pytest (`test_portal_unified.py`, `test_portal_b.py`, `test_portal_audit_api.py`, `test_portal_account_safety.py`, `test_portal_detail_parity.py`) pass; row density not reduced below 97.2 px unless reported; never-submit / no PII untouched
- **repeat** — `/tmp/portal-glitch/measure.py` (Playwright; scenario list in Results) against `portal_standalone.py --port 8792 --jobs-db /tmp/portal-glitch/jobs.db --portal-db /tmp/portal-glitch/user_portal.db`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Files edited (jobs_map.js/css and both tests listed on the claim were not needed and stay untouched):

- `dashboard/static/portal.js`
  - Region inline: `jobRowHtml` wraps the title in `.ttl-line` with `<span class="row-region">` from `regionChipLabel(job)`.
  - Virtual list: `ROW_EST_PX` 58 → 97 (estimate only). New `rowHeights` cache filled by `measureRowHeights()` after each paint and reset on list width change. `render()` computes start, topPad and bottomPad from measured heights.
  - Write skip: `render()` skips `listEl.innerHTML` when the HTML equals `listHtmlWritten`.
  - Scroll repaint: virtOnly renders that do write call `uxAfterRender(..., {rowsOnly:true})` so extras row decorations are reapplied.
  - Counts: count spans are written only when the text changes. While `catalogPartial`, they paint `state.serverCounts` (from `/api/u/jobs` `data.counts`, with stuck folded into in_progress) only when no filters are active; otherwise they are left unpainted.
  - Queue tabs: a click while partial calls `ensureFullCatalog("queue")`.
  - Map: `bindPortalMap()` helper plus `restoreMapView()`, called from `finishBootChrome()` and on `popstate`. Reload, back or forward to `?view=map` loads map tools, and `JobsMap.bind` opens the map from the URL.
  - Stamps: extras stamps `&glitch=glitch-1`.
- `dashboard/static/portal_extras.js`
  - `afterRender` supports `ctx.rowsOnly` (paintList only).
  - `paintBar` skips `paintBanner` while `ctx.partial`.
  - `paintBanner` returns early when the `data-paint` key (label|Show) is unchanged.
  - `quietListBits` drops the matched-region reason when the job has a region, since it is now inline. `matchReasons` itself is unchanged.
  - `paintList` writes `.ux-reasons` only on change; `paintHideControl` writes text only on change.
- `dashboard/static/portal.css`
  - `.ttl-line` / `.ttl-line .ttl` (nowrap, ellipsis) / `.row-region` (`var(--green)`, no background, border 0, `margin-left: auto`).
  - First-paint `#portal-app .job-row .meta-line` and `.tag` now match portal_extras.css (wrap, gap 7, margin-top 5, tag 10px/21px, 2-row cap `max-height: 49px`).
  - `body.jobs-map-open #map-toggle` uses the Open tab's orange-edge/orange-dim (`!important` beats the inline style); `body.jobs-map-open #portal-app .mstat.queue-tab.active` goes neutral.
- `dashboard/static/portal_extras.css`
  - Meta-line `overflow: visible` → `max-height: 49px; overflow: hidden`.
  - `#queue-pane > #ux-banner` is an absolute floating bar at the bottom of the list pane, with `:where(#queue-pane){position:relative}` (zero specificity, so the narrow layout's `position:absolute` still wins). `#job-list` gets `padding-bottom: 44px` while the banner is shown.
- `dashboard/static/portal.html`
  - Count placeholders `0` → `—` (OmniDex convention), so a false 0 never shows before boot.
  - Stamps: portal.css `&glitch=glitch-1`, portal.js `&glitch=glitch-1`.

## Evidence

pass. Every number below is baseline → after.

- **Region:** dTop 71.4px, grey, separate line → dTop 0, same line, `rgb(61,191,138)` (classic) / `rgb(20,101,44)` (light), transparent background, border 0, title ellipsis, no wrap.
- **Row height:** 111.7px with 80/80 mismatching the constant 58 → 97.2px, 0/80 mismatch against 97. The 97.2px density floor holds.
- **CLS:** load 0.0665 → 0 and reload 0.0665 → 0; every other scenario stays 0.
- **Scroll drift:** 5173px (64/75 steps) → 0 (0/118). Idle-poll row replacements stay 0.
- **No-op writes:** banner no-op mutations 24 → 0 and count no-op mutations 104 → 0.
- **Load sequences:** counts `0 → 80/0/0 → 375/15/10` → `— → 375/15/10`; banner "80 new" then "125 new" → "125 new" once.
- **Map active state:** 0/10 → 10/10 toggles, and correct on reload-on-map, back, forward and `?job=`.
- **Console errors:** none from product code. The only errors are 6 fixture-only `/api/session` 404s, which were present in the baseline; the Pi serves 200.
- **Guardrails:** tests green.
- **Deploy:** live on the Pi, sha256 match, no restart.

## Results (immutable)

### Baseline (before any edit) — `/tmp/portal-glitch/baseline.json`, `.log`

- **load:** CLS 0.0665 (0.0622 from job-rows growing when extras CSS wraps the meta line and adds `.ux-reasons`; 0.0042 from job-list when the banner is inserted). Counts `0 → 80/0/0 (×5) → 375/15/10`, countNoop 14. Banner "80 new" → "125 new", bannerNoop 1. listWrites 6.
- **rows (region filter us):** 80 × 111.7px against ROW_EST_PX 58 (mismatch 80). Region shown as `.ux-why` "US", dTop 71.4, grey `rgb(82,88,96)`. Title `text-overflow: clip`.
- **reload:** CLS 0.0665.
- **scroll:** 75 steps, driftSteps 64, drift 5173px, maxDrift 118px, rowAdds 3868, listWrites 78. virtOnly renders dropped extras decorations, so rows changed height mid-scroll.
- **select ×12:** rowAdds 1120, countNoop 36, bannerNoop 12.
- **counts_click:** countNoop 15.
- **map_toggle:** mapActiveOk 0/10, listActiveOk 10/10. Map border stays `rgb(26,53,80)` when open; Open keeps `.active`.
- **map_nav:** reload on `?view=map` leaves the map closed; forward leaves it closed.
- **search, filters, resize:** CLS 0.
- **idle_polls (190s):** 0 mutations.
- **errors:** 6× `/api/session` 404, fixture-only (`ops_filter_presets.js`).

### Root causes (proved by the baseline)

1. **List jump:** first-paint meta-line CSS (nowrap, gap 4, 9.5em tags) differs from portal_extras.css (wrap, gap 7, 21px tags). When extras load, every row grows (58 → 97.2/111.7px) and CLS hits 0.062.
2. **Scroll drift:** the virtual window used a 58px constant against ~97–112px real rows, so spacers were wrong and rows jumped. virtOnly renders also skipped extras decorations.
3. **Banner flicker:** extras counted "new" rows against the 80-row first page ("80 new") before the full catalog ("125 new"). `paintBanner` rewrote innerHTML on every render. Inserting the banner pushed the list down 29px (0.0042).
4. **Count flicker:** `render()` computed counts from the partial 80-row catalog (80/0/0) and rewrote `textContent` unconditionally.
5. **Map highlight:** the inline style on `#map-toggle` beat `#map-toggle[aria-pressed=true]`, and the Open tab kept `.active`. No code reopened the map on reload or forward to `?view=map` before map tools were bound.

### After — `/tmp/portal-glitch/after.json`, `.log` (full run incl. 190s idle polls) + `after2.json` (quick rerun after the `—` placeholder)

| scenario | CLS | rowAdds | listWrites | countNoop | bannerNoop |
|---|---|---|---|---|---|
| load | 0 | 160 | 2 | 0 | 0 |
| reload | 0 | 80 | 1 | 0 | 0 |
| scroll | 0 | 5013 | 102 | 0 | 0 |
| select ×12 | 0 | 960 | 12 | 0 | 0 |
| counts_click | 0 | 200 | 5 | 0 | 0 |
| map_toggle ×10 | 0 | 0 | 0 | 0 | 0 |
| search | 0 | 133 | 2 | 0 | 0 |
| filters | 0 | 160 | 2 | 0 | 0 |
| resize 1280/1920/800/1440 | 0 | 0 | 0 | 0 | 0 |
| idle_polls 190s | 0 | 0 | 0 | 0 | 0 |

- **scroll:** 118 steps, driftSteps 0, drift 0, blankFrames 0. Row adds there come from the virtual window legitimately moving: 120px steps against 97px rows, one write per window change.
- **rows:** 80 × 97.2px (0 mismatch against 97), also after reload. Region `.row-region` dTop 0, sameLine, `rgb(61,191,138)`, transparent background, border 0, ellipsis, nowrap, wraps false. Light theme colour `rgb(20,101,44)`. All 11 themes define their own `--green`.
- **counts (after2):** load `— → 375/15/10`; reload `— → 375/15/10`. Clicks show one stable value per data state.
- **banner:** "125 new since last visit" once per load/reload. Per-queue text (5/4/125) changes only with the value. Load-shift probe (`probe_shift.py`): 0 layout-shift entries, banner inserted at ~4.3s.
- **map:** mapActiveOk 10/10, listActiveOk 10/10. Map open: map button `rgb(90,56,24)` / `rgba(232,145,58,0.157)` (the Open tab's active colours); Open goes `rgb(34,34,34)`/transparent. map_nav: reloadOnMap open, back list, forward open, `?job=job-200` list.
- **errors:** 6× fixture `/api/session` 404 only; 0 pageerrors.
- **Guardrails:**
  - `node --check` portal.js and portal_extras.js OK.
  - `test_list_search.js` pass 51, `test_portal_extras.js` ok, `test_filter_drawer.js` pass 23, `test_jobs_map.js` checks 80.
  - pytest: `test_portal_unified.py`, `test_portal_b.py`, `test_portal_audit_api.py`, `test_portal_account_safety.py`, `test_portal_detail_parity.py` → 43 passed (run before and after the placeholder edit).
- **Screenshots:** `/tmp/portal-glitch/after-list-1440.png`, `after-light-1440.png` (floating banner visible), `after-classic-1440.png`, `after-map-open-1440.png`, `after-final-1440.png`. Baseline: `baseline-list-1440.png`.
- **Deploy (Pi `yoges@100.126.51.72`):**
  - Pre-edit Pi hashes matched the Mac baseline (task-1 hashes; `portal_extras.js` diff = only this node's edits).
  - Backup of the five originals is in `/home/yoges/job-hunter-staging/backup-pre-glitch-hardening-2026-12-06/`.
  - scp of the five files. sha256 match: portal.html `c8722917…`, portal.css `5decc914…`, portal.js `170f4a35…`, portal_extras.js `a20b4235…`, portal_extras.css `3f0594e1…`.
  - Checks: /portal 200 with `glitch=glitch-1` ×2 and the `—` placeholders; `/api/u/auth/me` 401 without a cookie; `/api/stats` 200 on loopback; Tailscale `/portal` 200.
  - `jobhunter-prod` active, NOT restarted (static only).
- **Cleanup:** fixture server on :8792 stopped; `data/portal_catalog_snap/r990613-*` trashed.

## Addendum

