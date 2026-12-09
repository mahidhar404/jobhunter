# new-banner-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — country-tag-2026-12-07-cursor-grok47 (`attempts/portal-filters-tags-2026-12-07/country-tag-2026-12-07-cursor-grok47.md`)
- **type** — change (after a measure step recorded in Results)
- **files** — `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- **since** — 2026-12-07T06:20-05:00

## Intent

Yogesh: the top strip "N new since last visit [Showing] ×" should be a closeable notification. Show must filter the list to exactly the new-since-last-visit jobs; today "nothing happens" when he clicks, and the button already reads "Showing" after load.

## Hypothesis

Measure first (no change): on the fixture with a previous visit stamp, record rows, Open count, label and `onlyNew` before/after clicking Show, after a reload, and on the code paths that could turn it on by default. The change hypothesis is written after the measure names the cause (appended below Results as a fork-free "change" step inside this node, because the user asked for one node).

Change hypothesis (pre-declared shape): if Show toggles one session-only `onlyNew` flag that the base filter, the Open count, the Filters indicator and the banner all read from the same `sinceMs`, with a full-catalog load when partial, a visible state change (list scrolls to top, label "Showing · Show all"), and × hiding the banner for the session, then the scenarios below meet their targets without CLS.

## Metric

- **name / target**
  - S1 load: banner "N new", label "Show", `onlyNew` false, rows = full list, Open = full count (fixture 1204).
  - S2 click Show: label "Showing", Open = N, list rows = min(N, page) and every rendered row is new; Filters indicator +1; list scrollTop 0.
  - S3 click again: label "Show", Open = full count.
  - S4 ×: banner removed, Open unchanged, still gone after a stamp poll and a re-render.
  - S5 reload: `onlyNew` false, label "Show", saved `ui_filters` has no new-only key, sessionStorage/localStorage hold no on-state.
  - S6 region filter + Show: Open = new ∩ region; banner shows N and the narrowed count.
  - S7 Clear all while Showing: `onlyNew` false, Open = full count.
  - S8 live-feed arrival while Showing: N in the strip equals the rows after Show (live-arrived jobs are or are not new consistently).
  - S9 CLS: 0 for Show, Show-again, ×; load ≤ 0.0018.
  - Suites: `node --check`; `test_portal_extras.js` (+ new toggle checks), `test_filter_drawer.js`, `test_jobs_map.js`, `test_list_search.js` (run only); `pytest dashboard/test_portal*.py`.
- **baseline** — this node measures it (Results, "Measure"). Fixture `/tmp/portal-nb`, dummy `newbanner@example.test`, `user_extras_meta.last_visit_at` set to 2026-12-07T12:00:00Z before each context.
- **guardrail** — never submit; fixture/dummy only; `list_search.js` untouched; deploy only changed files with sha256 match; no restart unless Python changes (none planned).
- **repeat**
  - `.venv/bin/python3 /tmp/portal-nb/build_nb.py`
  - `.venv/bin/python3 dashboard/portal_standalone.py --port 8796 --jobs-db /tmp/portal-nb/jobs.db --portal-db /tmp/portal-nb/user_portal.db`
  - `.venv/bin/python3 /tmp/portal-nb/measure_nb.py <label>`

## Change

- `portal_extras.js`:
  - `setOnlyNew(on)` is the single toggle path. It loads the full catalog when partial (label "Loading…", `loadingNew`) and then calls `bridge.filtersChanged()`, which resets the page size, re-renders and scrolls the list to the top.
  - `bannerModel()` gives the label "Show" or "Show all" (pressed), plus `· M match filters` when other filters narrow the list.
  - `freshTotal()` makes N count every new Open job in the catalog, independent of other filters. It shares `sinceMs` with `hidesJob`.
  - × writes `jh-ux-banner-x:<uid>` = `sinceMs` to sessionStorage, so the banner stays gone for that visit and comes back on the next visit (new `sinceMs`). × also turns Show off.
  - `start()` resets `onlyNew` when the user id changes (this was the "default on" leak).
  - `hidesJob(id, job)` accepts the row, so live-delta rows not yet in the catalog are judged by their own `created_at`.
- `portal_extras.css`: `.ux-banner-note` (never truncates) and `.ux-banner-show[aria-pressed=true]` (filled green).
- `portal.js`:
  - `uxBridge` gained `catalogPartial`, `loadFullCatalog` (`ensureFullCatalog("only-new")`) and `filtersChanged`.
  - Sign-out calls `PortalExtras.clearOnlyNew()`.
  - `jobVisibleNow` passes `job` to `hidesJob`.
  - Extras asset stamps add `nb=new-banner-1`.
- `portal.html`: the portal.js stamp adds `nb=new-banner-1`.
- `test_portal_extras.js`: tests for `bannerModel`, `freshTotal`, the toggle (start, Show, Show all, a user switch, the partial-catalog load, `clearOnlyNew`) and the live-row `hidesJob(id, job)`.

## Evidence

pass. All of S1–S9 hit their targets on the fixture. The suites are green. Four files deployed with sha256 match on both sides; no restart.

## Results (immutable)

### Measure (before, `/tmp/portal-nb/before.json`, `before-signout.json`)

- **"Nothing happens" cause.** Show did filter: Open went 1204 → 100 and Filters → "Filters · 1". But the 80 rendered rows and the top six ids were identical before and after (`job-hf, job-usonly, job-multi, job-kitchen, job-0, job-1120`), because the list is newest-first, so every first-page row was already new. scrollTop also stayed at 600. Only the header Open count changed.
- **"Default on" cause.**
  - No load path sets the flag. `ui_filters` was `{}`, and storage held only `jh-ux-visit:1` and `jh-portal-filters:1={}`.
  - But after Show → sign out → sign in in the same tab, `onlyNew` stayed true: Open "0", "Filters · 1", and no banner. The module flag survived sign-out, and the quiet Clear all skipped it. The label said "Showing" as a state, which read as already on.
- **Narrowed count was ambiguous.** With region "us", the banner switched to "92 new", silently a different N.

### After (`/tmp/portal-nb/after.json`, run `measure_nb.py after --after`)

N is 102 here, not 100: two post-visit live rows were left behind by earlier probe runs. The strip and the list agree throughout.

| scenario | banner / label | onlyNew | Open | Filters | other | CLS |
|---|---|---|---|---|---|---|
| S1 load | "102 new since last visit" / Show | false | 1210 | — | | load 0.001 |
| S2 Show | Show all (pressed) | true | 102 | · 1 | scrollTop 600 → 0 | 0 |
| S3 again | Show | false | 1210 | — | | 0 |
| S4 × | removed | false | 1210 | — | gone after stamp poll and after reload | 0 |
| S5 reload while Showing | Show | false | 1210 | — | `ui_filters` `{}`; storage: visit + `{}` only | — |
| S5b sign-out/in while Showing | Show | false | 1210 | — | | — |
| S6 region us | "102 new · 94 match filters" / Show | false | 975 | · 1 | | — |
| S6 + Show | Show all | true | 94 | · 2 | note not clipped (v2 shot) | 0 |
| S7 Clear all | Show | false | 1210 | — | | — |
| S8 live arrival while Showing | chip "1 new job", then Show → banner 103 | true | 103 | · 1 | N = Open after apply | 0 |

- **S8 decision.** A live-arrived job counts as new when its `created_at` is after the last visit, the same rule as every other row.
- **S8 harness notes.**
  - The fixture server stamp is stale-while-revalidate: the first `/api/u/stamp` after a change returns the old revision. The harness warms it, and prod catches up on the next 60 s poll.
  - The live row's `created_at` must be later than the fixture visit mark (12:00Z).
  - Before the `hidesJob(id, job)` fix, `newVisibleCount` judged non-catalog live rows as "not new" while Showing.
- **Slot height** is 26 px in every state. Screenshots: `/tmp/portal-nb/after-s1-load.png`, `after-s2-show.png`, `after-s4-dismissed.png`, `after-s6-region-show-v2.png`, `after-s8-live-chip.png`, `after-s8-live-applied.png`.

### Suites

- `node --check` passes on portal.js and portal_extras.js.
- `test_portal_extras.js`: ok. `test_filter_drawer.js`: pass 32. `test_jobs_map.js`: 80 checks. `test_list_search.js` (run only): pass 51.
- `pytest dashboard/test_portal_unified.py test_portal_delta.py test_portal_ui_filters.py test_portal_b.py test_portal_detail_parity.py`: 38 passed.
- `list_search.js` untouched.

### Deploy

- **Pi baseline.** portal.js `cf91f575…`, portal.html `2a86c65f…` and portal_extras.js `87fd7de1…` matched the recorded baselines. For portal_extras.css (`86948e94…`, untracked in git), the diff against the Mac copy was only this node's additions.
- **Backup:** `/home/yoges/job-hunter-staging/backup-pre-new-banner-2026-12-07/dashboard/static/` (4 files, hashes = baseline).
- **Deployed sha256, Mac = Pi:**
  - portal_extras.css `2439c435b3af7c04…`
  - portal_extras.js `3f70f1853735129c…`
  - portal.js `4d08be2575866514…`
  - portal.html `95669197697468…`
- **Checks:**
  - /portal 200 with `nb=new-banner-1`; the served portal.js has 2 `nb=new-banner-1` loads; the served asset hashes match.
  - `/api/u/auth/me` 401; `/api/stats` 200; `/api/system-health?fresh=1` integrity_ok True; Tailscale /portal 200.
- **No restart:** the service has been active since 10:40:00 UTC.
- **Cleanup:** fixture server stopped. Fixture snapshot files `data/portal_catalog_snap/r77190{7,8}-*` and `data/jd_work_mode_cache.json` (job-NNN keys) moved to the trash.

## Addendum
