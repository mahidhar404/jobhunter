# filters-tags-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — live-feed-drawer-2026-12-07-cursor-grok47 (`attempts/portal-live-feed-2026-12-07/live-feed-drawer-2026-12-07-cursor-grok47.md`)
- **type** — change
- **files** — `dashboard/static/filter_drawer.js`, `dashboard/static/filter_drawer.css`, `dashboard/static/filters_snapshot.js` (loader stamp only), `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`, `dashboard/http_portal.py`, `dashboard/user_ui_filters.py` (new), `dashboard/test_filter_drawer.js`, `dashboard/test_portal_ui_filters.py` (new)
- **since** — 2026-12-07T05:18-05:00

## Intent

One Filters source of truth with a drawer "Clear all", filters that survive sign-out per user, and left-list rows whose location is a tag in a fixed tag order with slightly larger company/title text. Also explain the "only ~730 Open" count.

## Hypothesis

If
- the drawer adopts every legacy-select change per field (an empty value clears it) and gains `reset()` / `snapshot()` / `restore()`;
- portal base filtering applies the drawer state, and one `clearAllFilters()` path resets portal state, the drawer, search, chips, the "new since" toggle and the saved state;
- the active filter blob is stored per user server-side (shipped inside `/api/u/auth/me`, debounced POST on change) and restored before the first render;
- `jobRowHtml` emits location first, then YoE, mode, pay, source, apply kind, then the other tags;

then:
- the region-reappear repro moves from "drawer keeps `india`, later search shows 0 Open" to "drawer empty, search shows every Engineer match";
- Clear all returns Open to the full fixture count (1201);
- filters restore after sign-out and in a fresh tab with 0 extra requests on load;
- tag order matches the spec on a row with every tag type;

all without breaking:
- CLS 0 after a filter change, and load CLS no worse than baseline;
- row height no more than 1 px above baseline per chip-row count;
- the JS and portal pytest suites;
- never-submit / fixture-only rules.

Belief this fork changes: n/a. This is a new feature node parented on the live-feed node for history; that node's metric (time-to-chip) is out of scope.

## Metric

- **name**
  - (1) the region-reappear repro: drawer regions after the legacy region is cleared, and the Open count after a later search for "Engineer";
  - (2) Clear all: Open count, query, chips, drawer regions, and region after one click; a later search does not narrow to the old region; the cleared state is saved;
  - (3) persistence:
    - filters restored after sign-out + sign-in, and in a fresh tab before the first row paint (region, query and mode on the first painted frame);
    - number of API requests on load;
    - the saved blob after Clear all is empty;
  - (4) tags:
    - tag order on `job-kitchen` (every tag type);
    - computed font px of company / title / tag;
    - row height (min / median / max over the first 40 rows) and title ellipsis kept;
  - (5) CLS on load and after a filter change (click), and CLS after Clear all;
  - (6) test suites: `node --check`, `test_list_search.js`, `test_portal_extras.js`, `test_filter_drawer.js`, `test_jobs_map.js`, `dashboard/test_portal*.py` plus the new tests.
- **baseline** — this node is the baseline; raw output is in Results. Fixture: `/tmp/portal-ft`, dummy `filterstags@example.test`, 1201 jobs, 1440×900. Values:
  - (1) after the region select is cleared, drawer regions stay `["india"]`; a later search for "Engineer" shows Open **0** / 0 rows (bug reproduced);
  - (2) there is no Clear all control;
  - (3) nothing persists: 12 API requests on load;
  - (4) tags:
    - kitchen-row order: Hybrid, 4+, $210K–$260K, greenhouse, lever, Multi-opening, yes visa, Direct apply (hidden as +1);
    - location is not a tag; the green `.row-region` shows "US";
    - company 12px/600, title 11px/400, tag 10px, region 11px;
    - row heights 69.2 / 97.2 / 111.7 px (one chip row / two chip rows / kitchen), median 97.2, 1 of 40 titles ellipsized;
  - (5) load CLS 0.0018 (one `job-row is-new` shift); click filter-change CLS 0; programmatic select change 0.0618.
- **target**
  - (1) after the clear, drawer regions are `[]`; the search shows Open > 0, with no India-only narrowing;
  - (2) after Clear all, Open is 1201, the query is empty, there are 0 chips, drawer regions `[]`, region ""; the later search is not narrowed by region; saved `ui_filters` is the empty spec;
  - (3) persistence:
    - region, mode and query restored after sign-out and in a fresh tab, on the first painted frame;
    - load requests ≤ baseline (no new GET);
    - writes debounced (≤ 1 per 2.5 s, none when unchanged);
  - (4) tags:
    - kitchen order: location, YoE, mode, pay, source(s), apply kind, then the other tags in their old order;
    - company and title each +1px (13 / 12);
    - median row height ≤ 98.2 px (97.2 + 1);
    - title stays one line with an ellipsis;
  - (5) load CLS ≤ 0.0018; click filter-change CLS 0; Clear all CLS 0;
  - (6) all suites green (except the known pre-existing failures `test_unresolved_url_badge.py` ×3).
- **guardrail**
  - never submit, fixture and dummy data only, no real PII;
  - Clear all does not unhide user-hidden jobs;
  - no whole-dashboard rsync; deploy only the changed files with a sha256 match;
  - Pi `jobs.db` read-only;
  - one restart only, because Python changes;
  - live-feed patches keep the tag order.
- **repeat**
  - Build the fixture: `.venv/bin/python3 /tmp/portal-ft/build.py`, then skip onboarding through `portal_onboarding.save_onboarding(1, {"skip": True}, path=/tmp/portal-ft/user_portal.db)`.
  - Start the server: `.venv/bin/python3 dashboard/portal_standalone.py --port 8794 --jobs-db /tmp/portal-ft/jobs.db --portal-db /tmp/portal-ft/user_portal.db`.
  - Measure: `.venv/bin/python3 /tmp/portal-ft/measure_ft.py <label> [--after]`.

## Change

- `filter_drawer.js` (`filter-drawer-6`):
  - header `#jh-fd-clear-all` (visible only when something is active; tooltip "Clear all filters, search text and chips. Jobs you hid stay hidden.");
  - `adoptField` / `adoptLegacy` adopt each legacy select per field (empty clears it, so region → `[]`);
  - `reset()` (in place), `snapshot()`, `restore()`, `syncClearAll()`;
  - region checks use `jobMatchesCatalogRegion`;
  - `fillChips()`: chip lists flip `is-on` in place when the chip set is unchanged. Found during measurement: rebuilding detached the clicked chip, so the drawer's click-outside handler in `list_search.js` closed the drawer on every region/source/skill chip click. This also happens on the current Pi code (replayed with Pi files through request interception).
- `filter_drawer.css`: `.jh-fd-clear-all` (keeps its box while hidden, so the header does not shift).
- `portal.js`:
  - base filter applies `JHFilterDrawer.passes`;
  - `clearPortalFilters()` is the single Clear all path (portal state, drawer reset, query/chips, `PortalExtras.clearOnlyNew()`, favourites select); exposed as `window.__jhClearAllFilters`;
  - "N new" only-new toggle counted in "Filters · N" and the base signature;
  - persistence: `savedFiltersBlob` / `restoreSavedFilters` (before first render, from `user.ui_filters` in `/api/u/auth/me`, localStorage `jh-portal-filters:<user id>` fallback), `scheduleFiltersSave` (2.5 s debounce + minimum interval, no write when unchanged), `flushFiltersSave` on sign-out (keepalive);
  - `filtersKey()` compares the query case-insensitively (found during measurement: restored operator text is lowercased by chip conversion, which caused one POST on every restored load);
  - tags: `rowLocationTag`, `applyKindTags`, `flagTags({skipApply})`; order location → YoE → mode → pay → source(s) → apply kind → others; `.loc` line removed; row cache key includes location. When the location only names the region, the green region text is dropped and the location tag kept.
- `portal.css`: company 13px, title 12px (line-height 1.3), `.loc-tag` ellipsis cap.
- `portal_extras.js`: `clearOnlyNew()`.
- `portal.html`: stamps `ft=filters-tags-1`, `filter-drawer-6`, `/filters_snapshot.js?v=filters-tags-1`.
- `filters_snapshot.js`: stamp `filter-drawer-5` → `-6` only (the Pi copy patched in place).
- `http_portal.py` + new `user_ui_filters.py`: `user_ui_filters` table in the portal DB; `ui_filters` in `/me` and the login response (ETag carries a digest); `POST /api/u/ui-filters`.
- Tests: `test_filter_drawer.js` (32 checks), new `test_portal_ui_filters.py` (3 tests).

## Evidence

`pass`: every declared target met (region repro fixed, Clear all → 1201 with `{}` saved, restore after sign-out and on the first frame of a fresh tab, 12 load requests, spec tag order, 13/12/10 px fonts, median row 97.5 px, CLS 0 after filter change and Clear all, load CLS 0.0018). Deployed with a sha256 match; one restart.

## Results (immutable)

### Q2 — why ~730 in Open (read-only on the Pi, counts only, no emails or tokens)

- Catalog snapshot `r49355-all.meta.json` has `count` 9429:
  - us 6989
  - india 1407
  - unknown 1033
- `user_portal.db` (read with `mode=ro`), for user id 1 (most recent login 2026-12-07T09:06:44Z):
  - `filter_presets` 0 rows (no saved or default filter for anyone);
  - `user_onboarding` status `skipped` with prefs `{}`;
  - `user_applications` 0 rows (all 9429 are Open);
  - `user_hidden_jobs` 3 dismissed + 5 seen, and `user_extras_meta.show_hidden=1`, so none are hidden from the list;
  - `previous_visit_at` 2026-12-06T14:07:44Z, `last_visit_at` 2026-12-07T09:06:45Z.
- Catalog jobs with `created_at` after `previous_visit_at`: **765**. After `last_visit_at` (arrived after his load): 37. So jobs new since the previous visit, as of his 09:06 load: 765 − 37 = **728**.
- Other filters measured for comparison:
  - posted ≤ 2 days: 698
  - posted ≤ 3 days: 1012
  - Today preset (US, YoE ≤ 5, 2 days): 139
  - posted ≤ 7 days: 5247
- The first page is 80 rows. While the catalog is partial, Open uses the server count (unfiltered 9429), so there is no page/catalog mismatch.
- Mechanism:
  - `PortalExtras.hidesJob` hides every job not created after `sinceMs` while `onlyNew` is on. `sinceMs` is the `last_visit_at` read at tab load, i.e. the previous visit.
  - The base filter counts those jobs as hidden, so Open = the new-since-last-visit count.
  - The banner button "N new" / "Showing new" toggles this. It is not in "Filters · N", `clearPortalFilters()` does not reset it, and it is not persisted (session only).

### Baseline (fixture, before edits) — `/tmp/portal-ft/baseline.json`

- load:
  - 12 API requests: `/api/u/auth/me`, onboarding ×2, onboarding/options ×2, resume, `/api/session`, `/api/u/jobs?queue=open&limit=80&offset=0`, filter-presets, state, extras, extras/visit;
  - CLS 0.0018; Open 1201; 80 rows.
- fonts: company 12px/600 (lh 16.8), title 11px/400 (lh 15.4), tag 10px (lh 13), region 11px.
- rows (first 40): min 69.2, median 97.2, max 111.7; distinct {69.2, 97.2, 111.7}; 1 title ellipsized.
- kitchen row: h 111.7, region "US", no `.loc`.
  - tags in order: `work-mode` Hybrid, `yoe` 4+, `salary` $210K–$260K, `source` greenhouse, `source` lever, `multi` Multi-opening, `visa-yes` yes visa, `apply-direct` Direct apply (hidden), `meta-more` +1.
- filter_click (drawer mode Remote pill): CLS 0, Open 300.
- region select `india` (programmatic change): CLS 0.0618, Open 202, drawer regions `["india"]`.
- region select cleared: Open 1201, drawer regions **`["india"]`** (stale).
- then search "Engineer": Open **0**, rows 0, drawer regions `["india"]`, so the bug is reproduced.

### After (fixture) — `/tmp/portal-ft/after.json`, `measure_ft.py after --after`

The harness logs in over HTTP and resets the saved filters to `{}` first, so the load step starts from the same state as the baseline.

- (1) region repro: region select cleared → Open 1201, drawer regions **`[]`**; then search "Engineer" → Open **858**, 0 India-only narrowing. Fixed.
- (2) Clear all (region india + mode remote + hideManagement + query `company:"Fixture AI 3" Engineer`, Open 13 before):
  - after: Open **1201**, query "", chips 0, drawer regions `[]`, region "", button hidden again, CLS **0**;
  - later search "Engineer": Open 858 (not narrowed);
  - saved `ui_filters` after the debounce: `{}`;
  - fresh tab with a restored chip (chips 1) → Clear all → chips 0, Open 1201, saved `{}`.
- (3) persistence:
  - set region india + remote + query, sign out via `#portal-signout`, sign in via the form → region india, drawer `["india"]`, query "Engineer" + 1 company chip, Open 13, CLS 0;
  - fresh context: the first painted frame already had 13 rows, Open 13, region india, query "Engineer", all 13 Remote;
  - API requests on load: **12** (baseline 12) on the default load, and 12 on the restored fresh tab; 0 `ui-filters` POSTs during load (after the `filtersKey` fix; before it there was 1);
  - writes: one POST per real change after 2.5 s; none when unchanged.
- (4) tags and fonts:
  - kitchen row order: `loc-tag` "San Francisco, CA +2", `yoe` 4+, `work-mode` Hybrid, `salary` $210K–$260K, `source` greenhouse, `source` lever, `apply-direct` Direct apply (hidden), `multi` Multi-opening (hidden), `visa-yes` yes visa (hidden), `meta-more` +3. Region "US" kept; no `.loc` line;
  - fonts: company **13px**/600 (lh 16.9), title **12px** (lh 15.6), tag 10px (lh 13), region 11px;
  - rows (first 40): 69.5 / 97.5 / 112 px (baseline 69.2 / 97.2 / 111.7, +0.3 each), median **97.5** (target ≤ 98.2); 1 of 40 titles ellipsized (baseline 1);
  - screenshots: `/tmp/portal-ft/after-kitchen-row.png` (vs `baseline-kitchen-row.png`), `/tmp/portal-ft/after-list.png`, `/tmp/portal-ft/after-drawer-open-v2.png`, `/tmp/portal-ft/after-restored.png`.
- (5) CLS:
  - default load **0.0018** (same single `job-row is-new` shift as baseline; 4/4 repeat runs 0.0018);
  - drawer Remote pill click 0 (Open 300); programmatic region select 0 (baseline 0.0618); Clear all 0.
- Drawer chip click: after clicking the India chip the drawer stays open (Pi code: closes, `open` false).
- (6) suites:
  - `node --check` on `filter_drawer.js`, `portal.js`, `portal_extras.js`, `filters_snapshot.js`: ok;
  - `test_list_search.js` pass 51; `test_portal_extras.js` ok; `test_filter_drawer.js` pass 32; `test_jobs_map.js` checks 80; `test_catalog_tags.js`, `test_list_tag_stamp.js`, `test_non_us_location.js`, `test_unresolved_url_badge.js`, `test_posted_tag_dedupe.js` ok;
  - `test_source_filter_catalog.js` fails with `document.createElement is not a function`. Pre-existing: its fake document lacks `createElement` for the list-search loader trailer already in the uncommitted `filters_snapshot.js`; same failure with the `-5` stamp copy;
  - `pytest dashboard/test_portal*.py`: **67 passed**.
- Observation outside the declared metric: a restored query containing an operator (`company:"…"`) shows load CLS **0.0033** in 2 of 4 runs (0 in the other 2), sources `job-list|ux-banner-slot|stat-open`, because `list_search.js` inserts the chip row after first paint. A restored plain query: CLS 0 in 6 of 6 runs. The fix belongs in `list_search.js`, which sits on the open claim `fix-findbar-onerow-2026-12-04-cursor-grok47-audit-ui`, so it was not touched.

### Deploy (Pi `/home/yoges/job-hunter-staging`)

- Pre-check: all 8 Pi files matched the Mac pre-edit baselines immediately before the copy; `user_ui_filters.py` absent.
- Backup: `backup-pre-filters-tags-2026-12-07/dashboard/` (8 files).
- scp: `static/filter_drawer.js`, `static/filter_drawer.css`, `static/portal.js`, `static/portal.css`, `static/portal.html`, `static/portal_extras.js`, `http_portal.py`, `user_ui_filters.py`. sha256 Mac = Pi for all 8:
  - `285ae8e5…a881` filter_drawer.js, `99412882…ed56` filter_drawer.css, `894cd300…c4c9` portal.js, `b0f85607…6786` portal.css, `a9794f3a…9381f` portal.html, `85d6d38c…bad` portal_extras.js, `af153a63…5c76` http_portal.py, `3a1afe38…3307` user_ui_filters.py.
- `filters_snapshot.js`: Pi copy patched in place, `filter-drawer-5` ×4 → `-6`; diff against the backup is stamp-only.
- `py_compile` ok on the Pi; restart `jobhunter-prod.service` once at **10:40:00 UTC** (Python changed); active, NRestarts 0.
- Checks: `/portal` 200 with `ft=filters-tags-1` ×2, `filter-drawer-6`, `filters_snapshot.js?v=filters-tags-1`; served snapshot has 4× `filter-drawer-6`; `/api/u/auth/me` 401 and `POST /api/u/ui-filters` 401 without a cookie; `/api/stats` 200 on loopback; `/api/system-health?fresh=1` integrity_ok True; Tailscale `/portal` 200 from the Mac. Pi `jobs.db` untouched.
- Cleanup: fixture server on :8794 stopped; fixture debris trashed (`data/portal_catalog_snap/r881901-*`, `r42-*`, `data/jd_work_mode_cache.json`, `/tmp/portal-ft/srccheck`).

## Addendum
