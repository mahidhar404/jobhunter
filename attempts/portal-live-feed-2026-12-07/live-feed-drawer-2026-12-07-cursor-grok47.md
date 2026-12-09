# live-feed-drawer-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — glitch-hardening-2026-12-06-cursor-grok47 (`attempts/portal-ui-tweaks-2026-12-06/glitch-hardening-2026-12-06-cursor-grok47.md`)
- **type** — change
- **files** — dashboard/portal_catalog.py, dashboard/http_portal.py, dashboard/static/portal.js, dashboard/static/portal.css, dashboard/static/portal.html, dashboard/static/portal_extras.js, dashboard/static/portal_extras.css, dashboard/test_portal_delta.py (new), dashboard/test_portal_live_delta.js (new)
- **since** — 2026-12-07T04:15-05:00

## Intent

/portal opens Filters beside the list column, shows the "N new" strip at the top of the list without moving rows, and adds newly polled jobs live from a small delta instead of the full catalog, without layout shift.

## Hypothesis

If (A) the drawer's left edge is pinned to the list-column width variable, (C) the banner lives in a fixed-height strip above the list that exists from first paint, and (D) the existing 60→300 s `/api/u/stamp` poll fetches a new read-only `/api/u/jobs/delta?since=<rev>` built from `slim_rev_events` ids plus the in-memory catalog snapshot, with additions held behind a "N new jobs · Show" chip in that same strip and applied with scroll anchoring, then: the drawer left edge equals the list column's right edge at 1280/1440/1920 (full width at 800); the banner sits at the top with CLS 0; a 3-job insert reaches the client as a delta of a few KB (versus the full catalog) with one request per change and 0 requests when nothing changed. All of this without console errors, row churn beyond the changed rows, broken tests, or a second poller.

Belief this fork changes (forks only): n/a — new task; parent is the closed glitch-hardening pass node.

## Metric

Measured with headless system Chrome (Playwright) against `dashboard/portal_standalone.py` serving a throwaway fixture `jobs.db`. The DB is built and mutated only through the `scripts/jobs_db.py` API (`init_db`, `upsert_jobs_batch`, `update_job_fields`, `delete_job`; the same store `jobs_lock` uses in SQLite mode) under `/tmp/portal-live/`, plus a dummy `@example.test` account. No prod data, no real accounts. For the test, the poll interval is shortened only by Playwright rewriting the served portal.js text inside the harness. Prod code is unchanged for that.

- **name**
  1. **A drawer:** `#filters-popover` `getBoundingClientRect().left` vs `#queue-pane` right edge at 1280/1440/1920 (px gap); at 800, left = 0 and width = viewport. List `#job-list` top/left before vs after opening (px shift). Escape closes; outside click closes; funnel toggles.
  2. **C banner:** `#ux-banner` top vs `#job-list` top (banner must be above the list, gap ≤ 1px). CLS (layout-shift, `hadRecentInput=false`) during load / reload and during live strip changes.
  3. **D delta:** bytes transferred per catalog change (response body size of the catalog fetch) for a 3-job insert; requests per change; requests during idle polls with no change (304 / stamp only); time from DB insert to chip visible; row DOM adds outside the changed rows; CLS while the delta arrives and when Show is clicked.
  4. **D correctness:**
     - new jobs appear (after Show) exactly once;
     - excluded by an active filter → not listed, counted after the filter clears;
     - findable by title search;
     - scrolled mid-list → anchor row screen offset change after apply (px);
     - tab hidden → 0 stamp requests;
     - invalidate / large gap → refresh chip instead of the delta;
     - update → row text changes;
     - delete → row disappears.
  5. Console errors (count; the fixture-only `/api/session` 404 is reported separately as in the parent).
- **baseline**
  - this node measures it before any edit (Results § Baseline);
  - expected: drawer right-anchored (left = vw − 440), banner floating at the bottom;
  - a catalog change refetches the full `/api/u/catalog` (prod ≈ 1.1 MB gzip; fixture size measured) and new rows insert immediately without input.
- **target**
  1. drawer left within 1px of the list column's right edge at 1280/1440/1920; at 800, left 0 and width = vw; list shift 0px; Escape, outside click and funnel all work.
  2. banner above the list (gap ≤ 1px); CLS 0 on load, reload and strip changes.
  3. 3-job delta ≤ 5 KB on the wire; 1 delta request per catalog change; 0 delta/catalog requests on idle polls; chip visible ≤ 1 poll interval after the insert; 0 row adds before Show; CLS 0 for arrival and for Show (anchored).
  4. all correctness checks hold, with anchor offset change ≤ 1px.
  5. 0 console errors beyond the fixture `/api/session` 404.
- **guardrail**
  - `node --check` on changed JS;
  - `test_list_search.js`, `test_portal_extras.js`, `test_filter_drawer.js`, `test_jobs_map.js` pass;
  - portal pytest (`test_portal_unified.py`, `test_portal_b.py`, `test_portal_audit_api.py`, `test_portal_account_safety.py`, `test_portal_detail_parity.py` + new `test_portal_delta.py`) pass;
  - `/api/u/jobs/delta` returns 401 unauthenticated, is shared-catalog projection only (no personal triage fields), and opens jobs.db read-only;
  - no second poller and no shorter prod interval; no timers while hidden;
  - row density unchanged (97.2 px);
  - Pi DB untouched except read-only checks; never-submit / no PII untouched.
- **repeat** — `/tmp/portal-live/measure_live.py <label>` against `portal_standalone.py --port 8793 --jobs-db /tmp/portal-live/jobs.db --portal-db /tmp/portal-live/user_portal.db`; fixture built by `/tmp/portal-live/build.py`.

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

- **A** — `portal.css`:
  - `#portal-app { --portal-list-w: 340px }` (290px ≤1100px) drives `.ops-body` grid columns;
  - `body.jh-fd #portal-app #list-filters.open #filters-popover` (and `::before`) overrides the filter_drawer critical CSS to `left: var(--portal-list-w); right: auto; width: min(440px, 100vw − list)`;
  - ≤900px: `left 0; right 0; width auto; z-index 110` (full-width sheet above `.filters-mobile-backdrop`).
  - filter_drawer.js is unchanged.
- **C**:
  - `portal.html` adds `#ux-banner-slot` before `#job-list`;
  - `portal.css` sets it to a fixed 26px strip (grid-area `msg` ≤900px);
  - `portal_extras.js` `paintBanner` inserts `#ux-banner` into the slot;
  - `portal_extras.css` drops the absolute bottom float, the `:where(#queue-pane)` rule and the `padding-bottom: 44px` hack.
- **D server**:
  - `portal_catalog.py`: `read_slim_rev_touched_ro` (read-only `slim_rev_events`; returns None on gap or invalidate) and `PortalCatalogCache.delta_since` (touched ids classified against the in-memory snapshot → `upserts` projected jobs / `removed` ids; memo of 16; `invalidate` with reason gap > 400 revs / events / too_large > 300 jobs);
  - `http_portal.py`: authed `GET /api/u/jobs/delta?since=<rev>` (per-user ETag, 304, gzip, `Vary: Accept-Encoding, Cookie`, 400 on a bad `since`).
- **D client** — `portal.js`:
  - `runLiveSync` uses `syncCatalogDelta` instead of `fetchCatalog` once the full catalog is loaded;
  - new jobs visible under current filters/search (`jobVisibleNow`) wait behind `#live-chip` "N new jobs · Show";
  - removed or edited rows inside the viewport wait behind "List updated · Show";
  - anything else applies silently;
  - `applyCatalogDelta` merges by id, re-sorts `created_at` desc / id asc, drops touched `rowHtmlCache` / `rowHeights` entries, resets filter caches, forces a typeahead rebuild on edits, persists the snapshot, and restores the scroll anchor (`listAnchor` / `restoreListAnchor`);
  - `invalidate` shows "Job list changed · Refresh" (one full fetch on click);
  - `render` writes rows through `patchListChildren`, a keyed patch that keeps unchanged row nodes;
  - `liveAfterRender` recounts pending jobs when filters change;
  - stamps get `feed=live-feed-1` (portal.css, portal.js, portal_extras css/js).
- **Tests** — `dashboard/test_portal_delta.py` (4).

## Evidence

partial — every target met except "chip ≤ 1 poll interval":
- drawer gap 0 px at 1280/1440/1920 (was 500/660/1140), full width at 800;
- banner above the list, CLS 0;
- 3-job change 524 B delta in 1 request (was the 8317 B fixture catalog, ≈1.1 MB on prod), 0 idle requests, CLS 0 and anchor shift 0 px on arrival and Show (was +291.5 px), 3 row adds (was 80);
- all correctness scenarios hold;
- missed: time-to-chip 19.94 s = the 2nd poll, unchanged from the 19.96 s baseline, caused by the stamp's stale-while-revalidate snapshot.
- Deployed with sha256 match; one restart.
- Next fork, optional: let `/api/u/stamp` reflect the new revision on the first poll after a bump without blocking request threads.

## Results (immutable)

### Baseline (before any edit) — `/tmp/portal-live/baseline.json`, `baseline-*.png`

`measure_live.py baseline --baseline`, fixture 400 jobs, harness poll 3 s → 12 s max.

- **A drawer:** right-anchored. Left = vw − 440 → gap to list column 500 / 660 / 1140 px at 1280 / 1440 / 1920. At 800: left 360, width 440 (not full width), and `.filters-mobile-backdrop` (z 105) sat above the drawer (z 90), dimming it. List shift 0; Escape, outside click and funnel worked.
- **C banner:** floating at the bottom (banner top 860 vs list top 93.8, `banner_above_list` false); load CLS 0.
- **D:**
  - a 3-job insert refetched the full `/api/u/catalog`: 8317 B gzip on the fixture (prod ≈ 1.1 MB);
  - rows appeared 19.96 s after the insert, auto-inserted with no input;
  - 80 row DOM adds (full list rewrite);
  - anchor row visual shift +291.5 px, while CLS read 0 because the list nodes were replaced.
- Hidden tab: 0 requests.
- B three dots: `.ux-hide` "⋯", aria-label "Hide", `data-ux="hide"`.

### After — `/tmp/portal-live/after.json`, `after-*.png` (final run, same harness and fixture)

- **A drawer** (`#filters-popover` left vs `#queue-pane` right):
  - gap 0 px at 1280 / 1440 / 1920 in classic and light (left 340, width 440);
  - extra probe `probe_drawer_1000.py`: gap 0 at 1000 and 1100 (list 290 px), 1101 → left 340;
  - 800: left 0, width 800 (full width, z 110 above the backdrop; topmost element inside = `jh-fd-sub`, screenshots `after-drawer-open-{classic,light}-800.png`);
  - list shift 0, CLS 0; Escape / outside click / funnel close and focus moves into the drawer, at all 8 theme × width combos.
- **C strip:**
  - `#ux-banner` bottom 118.8 vs `#job-list` top 119.8 (above the list, gap −1 px);
  - fixed `#ux-banner-slot` 26 px from first paint; load CLS 0;
  - the bottom float / padding-bottom hack is removed.
- **D S1 live add (3 jobs):**
  - 1 request: `/api/u/jobs/delta` 200, 524 B gzip on the wire (was 8317 B full catalog);
  - chip "3 new jobs · Show" at 19.94 s, after 2 stamp polls;
  - arrival: CLS 0, 0 row adds, anchor shift 0.0 px;
  - Show (user input): new rows listed exactly once, 0 dupes, 3 row DOM adds (only the new rows), new rows at the top.
- **Idle polls:** stamp 304 ×2, 0 other requests.
- **S3 search:** delta-merged title found ("1 of 458", first hit = the new job).
- **S2 filter (region india, US job arrives):**
  - delta 424 B, applied silently (no chip, not listed, count 64 unchanged);
  - after Clear filters: count 459 (+1), listed once.
- **Update + delete of visible rows:**
  - held behind "List updated · Show" (CLS 0 on arrival, not applied before Show);
  - after 1 Show both applied; 2 row DOM adds (the edited row plus the row that slid into the window).
- **S4 mid-list (scrollTop 3000):** arrival CLS 0, anchor unchanged; Show → anchor offset 110 → 110 (0 px), new rows at the top.
- **S5 hidden tab:** 0 requests while hidden (with an insert during it); 1 stamp on return.
- **S6 invalidate:**
  - chip "Job list changed · Refresh" (delta returned `invalidate:true`, 134 B);
  - Refresh → one full `/api/u/catalog` 200 (9974 B on the fixture), chip cleared, CLS 0.
- **Server delta:** `curl` unauthenticated → 401. Since before the 400-job bulk import → `invalidate:true, reason:"too_large"`, 150 B.
- **Console errors:** only the fixture `/api/session` 404 (Pi serves it 200), as in the parent.
- **Row density:** 97.2 px steps (`probe_density.py`).

**Unmet target:** chip visible ≤ 1 poll interval. Measured 19.94 s, i.e. the second stamp poll (harness max interval 12 s). Baseline was the same (19.96 s). Cause: `/api/u/stamp` reads a memoized revision and serves the previous snapshot while it rebuilds (`PortalCatalogCache.get_snapshot` stale-while-revalidate, deliberately non-blocking), so the first poll after an insert still reports the old `catalog_etag`. Not changed in this node.

**Guardrails:**
- `node --check` portal.js / portal_extras.js OK;
- test_list_search.js (51), test_portal_extras.js, test_filter_drawer.js (23), test_jobs_map.js (80) pass;
- `pytest dashboard/test_portal*.py` 64 passed, including the new `test_portal_delta.py` (4):
  - add / update / delete / exclusion;
  - invalidate / gap / too_large;
  - read-only reader;
  - HTTP 401 / 400 / gzip / ETag 304 / no personal keys.
- No second poller; the interval constants are untouched (the harness rewrites them only in the served copy); no timers while hidden.

**Pre-existing, not caused here:**
- `test_unresolved_url_badge.py` fails 3 tests identically against the Pi's unmodified `portal_catalog.py` (copied to `/tmp/pi-base`). The projection omits False bools; my Python diffs are additions only.
- `filter_drawer.js` `pull()` never clears the drawer's region set when `#region-filter` becomes "", so a later search re-applies the old region. Out of this node's files.

`test_portal_live_delta.js` was not created: the merge is covered end-to-end by the harness scenarios above.

### Deploy (Pi `yoges@100.126.51.72`, `/home/yoges/job-hunter-staging`)

- **Pre-check:** Pi copies of the 7 files diffed against the Mac (`/tmp/pi-base`). The only differences are this node's hunks (Python additions only), so the Pi matched the Mac baseline.
- **Backup:** `backup-pre-live-feed-2026-12-07/` (portal_catalog.py, http_portal.py, static/{portal.js, portal.css, portal.html, portal_extras.js, portal_extras.css}). Backup hashes equal the pre-deploy hashes (portal_catalog aa54a368…, http_portal ee5f0579…).
- **DB health before restart (read-only):** `PRAGMA quick_check` on `data/jobs.db?mode=ro` → ok; `/api/system-health?fresh=1` integrity_ok True.
- **scp only those 7 files:** sha256 Mac = Pi for all 7.
  - portal_catalog.py 30a6a0c0…
  - http_portal.py f2c30675…
  - portal.js b5b7cad2…
  - portal.css af3db09c…
  - portal.html 4dd518b1…
  - portal_extras.js f62b9fbe…
  - portal_extras.css 86948e94…
- **Restart:** `py_compile` ok, then one `systemctl --user restart jobhunter-prod` → active (ActiveEnterTimestamp 2026-12-07 10:04:37 UTC).
- **Post-checks:**
  - /portal 200 with `feed=live-feed-1` on the portal.css and portal.js stamps;
  - portal.js loads `portal_extras.{css,js}?…&feed=live-feed-1`;
  - `/api/u/auth/me` 401 without a cookie;
  - `/api/u/jobs/delta?since=1` 401 without a cookie;
  - `/api/stats` 200 on loopback;
  - `/api/system-health?fresh=1` integrity_ok True;
  - Tailscale `https://orangepizero3w.tail393012.ts.net/portal` 200 from the Mac.
  - (`journalctl --user` is not readable for this user on the Pi; health endpoints used instead.)

## Addendum

