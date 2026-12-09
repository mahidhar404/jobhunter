# hide-removal-title-hover-pill-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — other-roles-look-2026-12-07-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/filter_drawer.js`, `dashboard/user_job_notes.py`, `dashboard/http_user_extras.py`, `dashboard/portal_extras_logic.py`, `dashboard/test_portal_extras.js`, `dashboard/test_user_job_notes.py`, `dashboard/test_portal_seen.py`, `dashboard/test_portal_ui_filters.py`
- **since** — 2026-12-07T08:40-05:00

## Intent

Three changes:
- No job is ever hidden on /portal: the per-user Hide / Show hidden / Hide opened feature and its endpoints are gone.
- A cropped row title shows its full text in about 10 ms on hover.
- The live "N new jobs" chip gets the grey × that turns red, and neither pill's Show button draws a ring past the pill edge.

## Hypothesis

If:
- the hide controls, the client hidden store, the bundle `hidden`/`show_hidden`/`hide_seen` fields, the `/api/u/extras/hidden` and `/prefs` routes and the hidden exclusion in `computeFiltered`/`jobVisibleNow`/`freshTotal` are deleted (the `user_hidden_jobs` table stays and keeps the seen rows);
- `.ttl` drops its native title for one delegated fixed tooltip shown 10 ms after pointerover on a cropped title;
- the live chip gets a `.live-chip-x` dismiss button and both Show buttons use only inset focus indication;

then:
- the fixture Open count goes from total − hidden to total, with 0 `.ux-hide` / Show hidden / Hide opened controls, and the removed endpoints answer 404 (401 without a cookie);
- tooltip latency goes from about 1 s (native) to about 10 ms (< 30 ms), with no pop on a pass under 10 ms, none on uncropped titles, inside the viewport, CLS 0;
- the live chip × dismisses it (red on hover/focus, no ring/background), and no Show outline or box-shadow extends past the pill box in click, focus-visible or :active;

all without breaking seen eyes, the "N new" banner, the live feed, load request count or suites.

Belief this fork changes (forks only): n/a. This is a follow-up `change` with three user-requested variables in one node, as Yogesh asked for one node.

## Metric

- **name**
  - Hide removal: fixture Open count vs catalog total; `.ux-hide` count; Show hidden / Hide opened controls; the hidden endpoints' status with and without a cookie; load request count; seen eye present after reload; row height median; CLS.
  - Tooltip: pointerover → visible ms, pop on a fast pass, pop on an uncropped title, `title` attribute on cropped titles, tooltip rect inside the viewport at left/right/bottom edges, CLS.
  - Live pill: × colour (rest / hover / focus-visible), × outline/shadow/background, dismiss result. Show (notice + live) computed outline/box-shadow and painted extent vs the pill rect after mouse click, keyboard focus and :active.
  - Suites.
- **baseline** — measured by this node before the change (fixture with N dummy hides + Hide opened on), recorded in Results.
- **target**
  - Open count = catalog total for the dummy user that had hides; 0 hide controls; hidden/prefs endpoints 404 (authed) and 401 (no cookie); requests on load ≤ baseline; eyes intact; row median ±0.5 px; CLS 0.
  - Tooltip latency median ≤ 30 ms (expect ~10–15), 0 pops on a < 10 ms pass and on uncropped titles, 0 `.ttl[title]`, tooltip inside the viewport at 1440/800, CLS 0.
  - Live × present with aria-label Dismiss, red = `--red` on hover/focus-visible, outline none, shadow none, transparent background; × hides the chip and the new jobs land in the list.
  - Every Show painted extent (rect ± outline ± outer shadow) inside the pill rect in all states at 1440/800 × dark/light.
  - No new suite failures.
- **guardrail**
  - never submit; fixture `jobs.db` plus dummy `@example.test` accounts in `/tmp` only;
  - no write to the Pi `data/jobs.db`, and no DB migration or cleanup (the `user_hidden_jobs` table stays);
  - list_search.js untouched; deploy only changed files with a sha256 match; one restart (Python changes) after a read-only quick_check.
- **repeat** — `.venv/bin/python3 /tmp/portal-hover-pill/build_hp.py && .venv/bin/python3 /tmp/portal-hover-pill/measure_hp.py <before|after>`; `node dashboard/test_portal_extras.js`; `.venv/bin/python3 -m pytest -q dashboard/test_portal*.py dashboard/test_user_job_notes.py`.

## Change

Hide removal (table `user_hidden_jobs` kept; no migration, no DB cleanup):
- `dashboard/http_user_extras.py` — deleted the POST `/api/u/extras/hidden` and `/api/u/extras/prefs` branches. They now fall through to the existing 404 (401 without a session).
- `dashboard/user_job_notes.py`
  - deleted `set_hidden` and `set_prefs`;
  - `get_bundle` returns `seen: [ids]` and no longer returns `hidden` / `show_hidden` / `hide_seen`;
  - `MAX_HIDDEN_RETURN` became `MAX_SEEN_RETURN`;
  - `mark_seen` turns a leftover `dismissed` row into `seen` when that job is opened;
  - added a schema comment saying the leftover columns and rows are unread.
- `dashboard/portal_extras_logic.py` — `hidden_by_filters(pool, shown)` takes 2 arguments; deleted `job_listed`.
- `dashboard/static/portal_extras.js`
  - deleted `jobListed`, `emptyKind`, `recordMap`, `recordHides`, `localUpsertHidden`, `paintHideControl` (and its call in `paintList`), `noteSeen`;
  - removed the Show hidden / Hide opened buttons and their paint/bind code, the detail-view Hide button, and the `act === "hide"` click branch;
  - `hidesJob` became `excludesJob`, which applies only the banner's Show (only-new) filter;
  - `freshTotal` no longer skips hidden jobs; `seenIdsOf` reads `bundle.seen`; `planFor` no longer takes `hiddenUser`.
- `dashboard/static/portal.js`
  - `computeFiltered`: dropped `hiddenByQueue` / `hiddenUse` / `hiddenUser`;
  - `computeFiltered` and `jobVisibleNow` call `excludesJob`;
  - `uxAfterRender` no longer passes `hiddenUser`;
  - dropped the `noteSeen` call and the "Hidden jobs stay hidden" comment.
- `dashboard/static/portal_extras.css` — deleted the `.ux-hide` rules.
- `dashboard/static/filter_drawer.js` — the Clear all tip now reads "Clear all filters, search text and chips."
- `dashboard/static/portal.css` — the seen-eye comment no longer mentions the ⋯ slot.

Title tooltip (`portal.js`, `portal.css`):
- `.ttl` lost its `title` attribute.
- One shared `#jh-ttl-tip` (`role=tooltip`) is created on body the first time it is needed, with `position: fixed`.
- Delegated `pointerover` / `pointerout` on `#job-list`; touch is skipped.
- The cropped check (`scrollWidth > clientWidth`) runs at pointerover, then a 10 ms timer starts and is cancelled if the pointer leaves first.
- Position: aligned with the title text, clamped to an 8px viewport margin, flipped above the title when there is no room below.
- `aria-describedby` is set while the tip is shown (the row text already holds the full title).
- Dismissed on scroll (capture), pointerdown, Esc, window blur and `render()`.
- The title is not focusable (rows are), so there is no keyboard trigger, per the spec's "otherwise skip".

Live pill:
- `paintLiveChip` adds `<button class="live-chip-x" data-live="dismiss" aria-label="Dismiss">×</button>`.
- `dismissLiveChip()`:
  - in "N new" mode it applies the waiting jobs to the list with the viewport held, then hides the chip;
  - in "Job list changed" mode it remembers the revision and stays quiet until the server revision changes;
  - the chip comes back on the next arrival.
- The click handler gained a `dismiss` branch.
- CSS: `.live-chip-x` copies the notice ×. Both Show buttons get `outline: none; box-shadow: none` at rest, `:focus` and `:active`; `:focus-visible` is `border-color` blue plus an inset 1px box-shadow.

Stamps:
- `portal.html`: `&hr=hide-removal-1` on portal.css, portal.js and filters_snapshot.js.
- `portal.js`: the same on the portal_extras.css / .js loads.
- `filters_snapshot.js`: the same on the filter_drawer.js load. This file was not in the claimed files list. The deployed copy is the Pi's file plus those two lines only, because the Mac copy also carries an unrelated `list-search-7` stamp that was not shipped.

Tests:
- `test_portal_extras.js` asserts the hide symbols, controls, CSS and endpoints are absent; `excludesJob`; `seenIdsOf({seen})`; the tooltip, × and inset-focus CSS.
- `test_user_job_notes.py`: 2-argument `hidden_by_filters`; no `job_listed` / `set_hidden` / `set_prefs`; the bundle has `seen`; hidden/prefs answer 404 with a cookie and 401 without.
- `test_portal_seen.py`: a leftover dismissed row becomes `seen` on open; no hide endpoints are called from the client.
- `test_portal_ui_filters.py`: the drawer tip has no "hid".

## Evidence

pass:
- Open went from 1232 of 1242 (10 hidden) to 1260 of 1260.
- Hidden and prefs endpoints: 404 with a cookie, 401 without.
- Tooltip: 11.5–15.2 ms; 0 pops in 20 scripted 4 ms passes.
- Every Show and × state paints inside its pill (16 of 16 configurations).
- Deployed 10 files with matching sha256; one restart.

## Results (immutable)

### Baseline (before.json, before.log)

Fixture `/tmp/portal-hover-pill`: dummy hp1 had 6 dismissed rows, 4 seen rows, and Hide opened on.
- catalog_total 1242; Open 1232 at sign-in, so 10 jobs hidden.
- `.ux-hide` on 80 of 80 rows; Show hidden and Hide opened present; `.ttl[title]` on 80 of 80; eyes [] (the opened jobs were hidden).
- Load requests: sign-in 14, reload 10; load CLS 0.0044.
- Hidden/prefs endpoints: 200 with a cookie, 401 without.
- Bundle keys included `hidden`, `hide_seen`, `show_hidden`.
- Clear all tip: "…Jobs you hid stay hidden."
- Tooltip: native title only (about 1 s, not measurable in the DOM).
- Live chip: no ×.
- Show buttons in headless already painted inside the pill (2px outline with −2px offset on focus-visible and :active).

### After (after.json, after.log; `measure_hp.py after`)

Hide removal:
- Endpoints: hidden 404 with a cookie, 401 without; prefs 404 / 401.
- Bundle keys: `files, follows, last_visit_at, notes, ok, previous_visit_at, rev, seen`.
- catalog_total 1260; Open 1260 at sign-in and 1260 after reload (Open = total, with the same 6 dismissed + 4 seen rows and hide_seen = 1 still in the fixture DB).
- `.ux-hide` / `[data-ux=hide]` count 0; Show hidden and Hide opened absent; `uiHiddenWords` []; Clear all tip "Clear all filters, search text and chips."
- Eyes after reload: job-five9, job-capco, job-21 (opened jobs now listed and marked; job-20 is outside the 80-row window).
- Requests: sign-in 14, reload 10 (same paths, unchanged). Reload CLS 0. Row median 97.484 (baseline 97.48).

Title tooltip, at 1440 and 800 in dark and light:

| run | latency ms | 4 ms-pass pops (of 5) | uncropped pops | `.ttl[title]` on cropped | CLS during hover |
|---|---|---|---|---|---|
| 1440 dark | 15.2, 11.5 | 0 | 0 | 0 | 0 |
| 1440 light | 12.7, 11.9 | 0 | 0 | 0 | 0 |
| 800 dark | 12.6, 12.7 | 0 | 0 | 0 | 0 |
| 800 light | 12.8, 12.0 | 0 | 0 | 0 | 0 |

- Dismissal (visible before → after) for Esc, scroll, pointerdown and leave: true → false in all 4 runs.
- Tooltip style:
  - `position: fixed`, radius 6px, `max-width: 420px`, `white-space: normal`, `pointer-events: none`;
  - colours: dark rgb(0,0,0) background with rgb(210,214,220) text;
  - `aria-describedby="jh-ttl-tip"` set while shown.
- Real-mouse sweep: 1 pop in 3 of 4 runs. `sweep_dwell.py` shows a Playwright 3-step sweep actually dwells 11.6–28.7 ms on the title, longer than the 10 ms delay, so a pop there is correct. The under-10 ms check is the scripted 4 ms pass above (0 pops in 20).

Edges (1440 dark, title `job-xlong-1`):
- Right: title at 1172–1436; tip rect [1012, 135, 1432, 195.6], so right ≤ 1432 = 1440 − 8.
- Bottom: title y 878.7–894.3 in a 900px viewport; tip rect y 814–874.6, flipped above.

Live pill and notice Show (EXTENT = button rect ± outline ± outer box-shadow, compared with the pill rect), 1440/800 × dark/light:
- In all 4 runs these states have painted extent inside the pill (`inside` true): notice Show focus-visible / :active / after click; live Show focus-visible / :active / after click and re-arrival; × rest / hover / focus.
- Computed outline style is `none` in every state.
- Box-shadow is `inset 0 0 0 1px` blue on focus-visible and :active-with-focus (dark rgb(59,158,255), light rgb(9,78,214)), and `none` after a mouse click.
- ×: aria-label "Dismiss", text "×", outline none, shadow none.
  - Colour at rest: rgb(82,88,96) dark, rgb(100,116,139) light.
  - Hover and focus-visible equal `--red`: rgb(224,85,85) dark, rgb(166,45,39) light.
- × click: chip hidden, Open +1 (job landed), CLS 0; stays gone across 2 stamp polls; returns on a new arrival. True in all 4 runs.
- Screenshots: `/tmp/portal-hover-pill/after-{1440,800}_{dark,light}-{tip,notice-show-*,live-*}.png`, `after-edge-{right,bottom}.png`, `after-load-1440-dark.png`.

### Suites

- `node test_portal_extras.js` ok; `test_filter_drawer.js`, `test_jobs_map.js`, `test_list_search.js` exit 0.
- Still failing, unrelated and unchanged: `test_jobs_paging` (hideClearanceFilter), `test_list_seen_label` and `test_list_tag_dedupe` (jobShowsUnresolvedUrlBadge), `test_source_filter_catalog` (document.createElement).
- `node --check` ok on portal.js, portal_extras.js, filter_drawer.js, filters_snapshot.js.
- `pytest dashboard/test_portal*.py dashboard/test_user*.py`: 73 passed.

### Deploy (Pi `yoges@100.126.51.72`, `/home/yoges/job-hunter-staging/dashboard`)

Pre-checks:
- Pi portal.js / css / html matched the other-roles-look hashes.
- The other 7 Pi files diffed against the Mac copies showed only this node's edits, plus the unrelated `list-search-7` stamp in `filters_snapshot.js`, which was not shipped.
- No other Pi caller of the removed functions or routes (grep, excluding tests and backups).

Backup and copy:
- 10 files backed up to `backup-pre-hide-removal-2026-12-07/dashboard/…`.
- sha256 matched on Mac and Pi for all 10:
  - `static/filter_drawer.js` 0b481a9e4c7829ad5353cb47f30abdc2a9c3b3b768f892e9d689e8e413578d5d
  - `static/filters_snapshot.js` 6bd660abdba4293960f6edc5e8ca59a39c564d2e39089c40570ad2f126808d2a
  - `static/portal.css` 10e4e9d1cb41e6161147c2476e0459a3fd4df46fac078a4602a45908c34f289b
  - `static/portal.html` 8cd4c8b9945432cd78dd91cd14e72b47720e79605a1abb68fba678c6fdbef54d
  - `static/portal.js` c5efa5fabfa34ec7967a6384bde7a192d5244fd5b0f2bed798914805a0e5560d
  - `static/portal_extras.css` 044804f30b7cb13e7e53971c873a93721e9539eb4a623472c8ff0ca63c20f8f9
  - `static/portal_extras.js` 63f0ea8a864e340e880ed21f2bf567494a146b3f6a589b6176e3257a0ee34b81
  - `http_user_extras.py` 94a781aee3582256ecefee547811a3048353abfaa1007ed1af41edf82b9939fa
  - `portal_extras_logic.py` dea7ba92b5b69d6c80bf81e38bf21b5b57fc654685a950dd35f8707a675b70a8
  - `user_job_notes.py` eaaffbcab33aa176d4152bf0d8a3b702b1e75f09be725edd4e649d6d737447e0

Restart:
- Read-only `PRAGMA quick_check` on `data/jobs.db` (`mode=ro`) = ok, before deploy and again right before the restart.
- One `systemctl --user restart jobhunter-prod.service`: active, NRestarts=0, ActiveEnterTimestamp 13:53:34 UTC.
- No traceback or error in the journal over the last 5 minutes.

Post checks:
- `/portal` 200 with 3 `hr=hide-removal-1` stamps.
- `/api/u/auth/me` 401 without a cookie; `/api/stats` 200 on loopback.
- Anonymous POST hidden / prefs / seen: 401 / 401 / 401.
- The 5 stamped assets return 200; `/api/system-health?fresh=1` integrity_ok True; Tailscale `/portal` 200 from the Mac.
- With a session, using the deployed `http_portal.try_handle_post` in-process on the Pi against a throwaway `/tmp` portal DB and a dummy `probe-hr@example.test` user: hidden 404, prefs 404, seen 200; without a cookie 401 / 401 / 401. The probe's bundle-keys line failed on a wrong table name in the probe script only.
- The dummy probe DB was left in Pi `/tmp/hr-probe-rb8ek0tk`, because there is no trash tool on the Pi.

DB note:
- Pi `data/user_portal.db` (read-only, counts only) `user_hidden_jobs` by kind: before [dismissed 3, seen 15]; after [dismissed 3, seen 15].
- `user_extras_meta`: `SUM(show_hidden)` = 1, `SUM(hide_seen)` = 0 (unread now).
- No migration, no cleanup, no write to `data/jobs.db`.

Fixture cleanup:
- Fixture server stopped.
- Trashed `data/portal_catalog_snap/r774943-*` and `r774944-*`, plus the untracked `data/jd_work_mode_cache.json` (fixture job ids only, created by today's fixture runs).

## Addendum
