# Portal filters: Clear all, persistence, row tags (2026-12-07)

- **question**
  - Can /portal clear every filter in one click from one source of truth, remember filters per user across sign-out, and show location as the first tag in a fixed order on list rows?
  - Also: why does Open show only ~730 jobs?
- **success**
  - region-reappear repro fixed;
  - Clear all returns the full Open list and saves the cleared state;
  - filters restore before first render after sign-out and in a fresh tab, with no extra request on load;
  - kitchen-row tag order location → YoE → mode → pay → source → apply kind → others;
  - company and title +1px with median row height ≤ baseline + 1px;
  - CLS 0 after a filter change;
  - baseline in the first node.
- **guardrails**
  - JS and portal pytest suites pass;
  - Clear all never unhides hidden jobs;
  - deploy only changed files with a sha256 match, Pi DB read-only, one restart only if Python changed;
  - two-poll new-job delay out of scope;
  - PLAYBOOK rules: never submit, never CAPTCHA, never guess EEO, dummy/fixture data only (fixture `jobs.db` via the `jobs_db` API + dummy `@example.test` account in `/tmp`).
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-07T05:18-05:00` **open** `cursor:grok47` node `filters-tags-2026-12-07-cursor-grok47` parent `live-feed-drawer-2026-12-07-cursor-grok47` files: `dashboard/static/filter_drawer.js`, `dashboard/static/filter_drawer.css`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`, `dashboard/http_portal.py`, `dashboard/user_ui_filters.py`, `dashboard/test_filter_drawer.js`, `dashboard/test_portal_ui_filters.py`
- `2026-12-07T05:41-05:00` **closed** `cursor:grok47` node `filters-tags-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T06:12-05:00` **open** `cursor:grok47` node `country-tag-2026-12-07-cursor-grok47` parent `filters-tags-2026-12-07-cursor-grok47` files: `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`
- `2026-12-07T06:24-05:00` **closed** `cursor:grok47` node `country-tag-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T06:20-05:00` **open** `cursor:grok47` node `new-banner-2026-12-07-cursor-grok47` parent `country-tag-2026-12-07-cursor-grok47` files: `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- `2026-12-07T06:58-05:00` **closed** `cursor:grok47` node `new-banner-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T06:45-05:00` **open** `cursor:grok47` node `seen-eye-2026-12-07-cursor-grok47` parent `new-banner-2026-12-07-cursor-grok47` files: `dashboard/user_job_notes.py`, `dashboard/http_user_extras.py`, `dashboard/http_portal.py`, `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`, `dashboard/test_portal_extras.js`, `dashboard/test_portal_seen.py`
- `2026-12-07T07:00-05:00` **closed** `cursor:grok47` node `seen-eye-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T07:05-05:00` **open** `cursor:grok47` node `location-title-hover-2026-12-07-cursor-grok47` parent `seen-eye-2026-12-07-cursor-grok47` files: `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`
- `2026-12-07T07:40-05:00` **closed** `cursor:grok47` node `location-title-hover-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T07:10-05:00` **open** `cursor:grok47` node `banner-overlay-other-roles-2026-12-07-cursor-grok47` parent `location-title-hover-2026-12-07-cursor-grok47` files: `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- `2026-12-07T08:05-05:00` **closed** `cursor:grok47` node `banner-overlay-other-roles-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T08:10-05:00` **open** `cursor:grok47` node `pill-close-style-2026-12-07-cursor-grok47` parent `banner-overlay-other-roles-2026-12-07-cursor-grok47` files: `dashboard/static/portal_extras.css`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- `2026-12-07T08:30-05:00` **closed** `cursor:grok47` node `pill-close-style-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T08:20-05:00` **open** `cursor:grok47` node `other-roles-look-2026-12-07-cursor-grok47` parent `pill-close-style-2026-12-07-cursor-grok47` files: `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- `2026-12-07T08:45-05:00` **closed** `cursor:grok47` node `other-roles-look-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T08:40-05:00` **open** `cursor:grok47` node `hide-removal-title-hover-pill-2026-12-07-cursor-grok47` parent `other-roles-look-2026-12-07-cursor-grok47` files: `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/filter_drawer.js`, `dashboard/user_job_notes.py`, `dashboard/http_user_extras.py`, `dashboard/portal_extras_logic.py`, `dashboard/test_portal_extras.js`, `dashboard/test_user_job_notes.py`, `dashboard/test_portal_seen.py`, `dashboard/test_portal_ui_filters.py`
- `2026-12-07T09:00-05:00` **closed** `cursor:grok47` node `hide-removal-title-hover-pill-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T09:00-05:00` **open** `cursor:grok47` node `show-hover-green-2026-12-07-cursor-grok47` parent `hide-removal-title-hover-pill-2026-12-07-cursor-grok47` files: `dashboard/static/portal_extras.css`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- `2026-12-07T09:25-05:00` **closed** `cursor:grok47` node `show-hover-green-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T09:10-05:00` **open** `cursor:grok47` node `signin-eye-2026-12-07-cursor-grok47` parent `show-hover-green-2026-12-07-cursor-grok47` files: `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/test_portal_extras.js`
- `2026-12-07T09:50-05:00` **closed** `cursor:grok47` node `signin-eye-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T09:55-05:00` **open** `cursor:grok47` node `tag-colors-2026-12-07-cursor-grok47` parent `signin-eye-2026-12-07-cursor-grok47` files: `dashboard/static/tag_colors.css`, `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/test_tag_colors.js`
- `2026-12-07T10:20-05:00` **open** `cursor:grok47` node `tag-colors-2026-12-07-cursor-grok47` parent `signin-eye-2026-12-07-cursor-grok47` files: `dashboard/static/theme.css`, `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/test_tag_colors.js` (replaces tag_colors.css; static allowlist is Python)
- `2026-12-07T09:52-05:00` **closed** `cursor:grok47` node `tag-colors-2026-12-07-cursor-grok47` evidence `pass` (approved; deployed in eye-dim-tag-colors-deploy-2026-12-07-cursor-grok47)
- `2026-12-07T09:53-05:00` **open** `cursor:grok47` node `eye-dim-tag-colors-deploy-2026-12-07-cursor-grok47` parent `tag-colors-2026-12-07-cursor-grok47` files: `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/theme.css` (deploy only), `dashboard/test_portal_extras.js`
- `2026-12-07T10:15-05:00` **closed** `cursor:grok47` node `eye-dim-tag-colors-deploy-2026-12-07-cursor-grok47` evidence `pass`

## filters-tags-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/filter_drawer.js`, `dashboard/static/filter_drawer.css`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`, `dashboard/http_portal.py`, `dashboard/user_ui_filters.py`, `dashboard/test_filter_drawer.js`, `dashboard/test_portal_ui_filters.py`
- **parent** — live-feed-drawer-2026-12-07-cursor-grok47
- **type** — change
- **intent** — Clear all + one filter source of truth, per-user persisted filters, location-first ordered row tags; explain the ~730 Open count.
- **hypothesis** — If:
  - the drawer adopts legacy changes per field;
  - portal base filtering applies drawer state;
  - one Clear-all path resets everything except hidden jobs;
  - filters ride `/api/u/auth/me` with a debounced save;
  - `jobRowHtml` emits tags in the spec order;

  then the region repro and Clear all hit their targets, filters restore with 0 extra load requests, and the tag order matches, with CLS 0 and row height within +1px.
- **metric** — repro states, Open counts, restore on first frame, load requests, kitchen tag order, font px, row heights, CLS, suites. Baseline and targets in the node doc.
- **change** — drawer Clear all + per-field legacy adoption + in-place chip repaint (`filter_drawer.js`/`.css`); single `clearPortalFilters()` path, only-new toggle counted, per-user saved filters restored before first render with debounced case-insensitive-diff saves, location-first tag order, company/title 13/12px (`portal.js`/`.css`/`.html`, `portal_extras.js`); `user_ui_filters` store + `POST /api/u/ui-filters` (`http_portal.py`, `user_ui_filters.py`); deployed, one restart 10:40:00 UTC.
- **evidence** — `pass`: region repro drawer `[]` → search Open 858; Clear all Open 1201, saved `{}`; restore after sign-out and on the fresh-tab first frame; load requests 12 (= baseline), 0 load POSTs; spec tag order; fonts 13/12/10 px; median row 97.5 px; CLS load 0.0018, filter change 0, Clear all 0; suites green except pre-existing `test_source_filter_catalog.js`; 8 files sha256-matched on the Pi.
- **results** — `attempts/portal-filters-tags-2026-12-07/filters-tags-2026-12-07-cursor-grok47.md#results-immutable`
- **documents** — `attempts/portal-filters-tags-2026-12-07/filters-tags-2026-12-07-cursor-grok47.md`, `/tmp/portal-ft/baseline.json`

## country-tag-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`
- **parent** — filters-tags-2026-12-07-cursor-grok47
- **type** — change
- **intent** — Remove the green title-line country text always; show the same country value as the first tag, then a de-duplicated city-only location tag, then the existing order.
- **hypothesis** — If `jobRowHtml` drops `.row-region` and pushes `regionChipLabel(job)` as a first `tag region country-tag`, and `rowLocationTag` dedupes segments, drops a trailing country segment and skips an empty result, then `.row-region` count goes to 0 and the hellofresh-equivalent row reads Germany, Berlin, 2+, Hybrid, greenhouse, Direct apply, with row heights unchanged (±0.5 px) and load CLS ≤ 0.0018.
- **metric** — `.row-region` count, tag order/text on three fixture rows, row heights, CLS, suites. Baseline and targets in the node doc.
- **change** — `.row-region` removed from `jobRowHtml` and `portal.css`; country (`regionChipLabel`) is the first `tag region country-tag`; `rowLocationTag` returns a deduped city-only chip via `cityPart()` / `namesCountry()`; `.loc-tag` normal-case outline sibling; stamps `ct=country-tag-1`; deployed (4 files, no restart).
- **evidence** — `pass`: `.row-region` 76 → 0; job-hf Germany, Berlin, 2+, Hybrid, greenhouse, Direct apply; US-only row country tag only; multi "Munich, Bavaria +2"; rows 69.5 / 97.5 / 112 unchanged; load CLS 0.001 (= before), filter click 0; suites green; sha256 match on the Pi.
- **results** — `attempts/portal-filters-tags-2026-12-07/country-tag-2026-12-07-cursor-grok47.md#results-immutable`
- **documents** — `attempts/portal-filters-tags-2026-12-07/country-tag-2026-12-07-cursor-grok47.md`

## new-banner-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- **parent** — country-tag-2026-12-07-cursor-grok47
- **type** — change
- **intent** — Make the "N new since last visit" strip a closeable notification whose Show button visibly filters to exactly the new jobs; off by default, never persisted.
- **hypothesis** — If Show toggles one session-only flag read by the base filter, Open count, Filters indicator and banner from the same `sinceMs` (full catalog loaded when partial, visible state change, × session-dismiss), then S1–S9 meet their targets with CLS 0. Measure step first names the "nothing happens" cause.
- **metric** — rows / Open / label / flag across S1–S9, CLS, suites. Targets in the node doc.
- **change** — `setOnlyNew()` single toggle path (full-catalog load when partial, re-render + list scroll-to-top via new `uxBridge.filtersChanged`), label Show / Show all (pressed), `· M match filters` note, `freshTotal()` N from the same `sinceMs`, × session-dismiss keyed to `sinceMs`, `onlyNew` reset on user change + sign-out, `hidesJob(id, job)` for live-delta rows (`portal_extras.js`/`.css`, `portal.js`); stamps `nb=new-banner-1`; deployed (4 files, no restart).
- **evidence** — `pass`. Before: Show changed Open 1204 → 100 only; the 80 rendered rows and top ids were identical and scrollTop stayed 600. The flag survived sign-out (Open 0, no banner). After: S2 Open 102, Filters · 1, scrollTop 0; S3/S7 restore 1210; × stays gone after poll and reload; reload and sign-in OFF with `ui_filters` `{}`; region + Show = 94 with a "94 match filters" note; live arrival while Showing makes banner = Open = 103; CLS 0 on every toggle; suites green; sha256 match on the Pi.
- **results** — `attempts/portal-filters-tags-2026-12-07/new-banner-2026-12-07-cursor-grok47.md#results-immutable`
- **documents** — `attempts/portal-filters-tags-2026-12-07/new-banner-2026-12-07-cursor-grok47.md`

## seen-eye-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/user_job_notes.py`, `dashboard/http_user_extras.py`, `dashboard/http_portal.py`, `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`, `dashboard/test_portal_extras.js`, `dashboard/test_portal_seen.py`
- **parent** — new-banner-2026-12-07-cursor-grok47
- **type** — change
- **intent** — Green eye icon on rows (and the detail meta) for jobs the signed-in user has opened, persisted per user server-side.
- **hypothesis** — If the row HTML adds an inline-SVG eye for ids in a client Set seeded from the auth payload (the existing `user_hidden_jobs` kind 'seen'), with a 1 s dwell to mark, batched/debounced `POST /api/u/extras/seen` writes, and an in-place row patch, then S1–S10 meet their targets with row geometry unchanged, CLS 0, 12 load requests and per-user scoping.
- **metric** — eye ids per scenario, row/time/⋯ geometry, load requests, seen POST count, CLS, suites. Targets in the node doc.
- **change** — Reuses `user_hidden_jobs` kind 'seen' (no new table). Adds `seen_ids`/`mark_seen` plus `POST /api/u/extras/seen`, and `seen` on the auth/me and login payloads (with an ETag digest). `portal.js` gets a seen Set, a 1 s dwell via `renderDetail`, writes debounced at 2 s (at most 100 ids), in-place `paintSeenIds` (row cache + `__jhHtml`), and keepalive flush on pagehide/sign-out. `portal_extras.js` no longer posts once per open (`noteSeen` local, bundle merge). `.row-seen` is an absolute green SVG under ⋯; `.id-seen` sits at the end of the detail meta. Stamps `seen=seen-eye-1`. Deployed 7 files, 1 restart.
- **evidence** — `pass`. Before: no eye, 1 POST per open (rapid j ×6 → 6 marks). After: eye on exactly the opened rows; geometry Δ 0 px; CLS 0 per mark; rapid j ×6 → 1 mark; 3 opens → 2 POSTs; idle 0 POSTs; eyes on the first frame after reload and sign-in; user2 0 eyes; consistent across scroll recycle, Show, Clear all, search and live; 13 load requests (= baseline); 70 portal pytest, JS suites green; sha256 match on the Pi; restart after an ok quick_check.
- **results** — `attempts/portal-filters-tags-2026-12-07/seen-eye-2026-12-07-cursor-grok47.md#results-immutable`
- **documents** — `attempts/portal-filters-tags-2026-12-07/seen-eye-2026-12-07-cursor-grok47.md`

## location-title-hover-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`
- **parent** — seen-eye-2026-12-07-cursor-grok47
- **type** — change
- **intent** — List rows show only the location tag (no separate country tag), and hovering a truncated row title shows the full title.
- **hypothesis** — If `jobRowHtml` drops the `country-tag` push, `rowLocationTag` shows the segment-deduped location (+N) instead of the city-only strip, and `.ttl` carries `title=<full title>`, then country-tag count → 0, fixture rows read "Porto, Portugal (Hybrid)" / "Berlin, Germany" / "United States", every `.ttl[title]` equals the job title, row height median ±0.5 px, CLS 0.
- **metric** — country-tag count, first-tag text per fixture row, title-attribute mismatches, detail h2 truncation, row height median, CLS, load requests, suites. Targets in the node doc.
- **change** — `jobRowHtml` drops the country tag. `rowLocationTag` shows the `dedupePlace` location, and multi-location is split as `.loc-place` (ellipsis) plus `.loc-more` " +N" (always visible). `.ttl` has `title=<full title>`. Comment fixes in portal.css and portal_extras.js; stamps `loc=location-title-1`. Detail h2 untouched (it wraps). 4 static files deployed, no restart.
- **evidence** — `pass`: country-tag 77 → 0; title mismatches 0/80; row median 97.48 → 97.48 (every target row unchanged); load CLS 0.0003 = baseline; filter CLS 0.1383 = baseline; 13 requests; "+2" visible; no new suite failures; 70 portal pytest; Pi sha256 match.
- **results** — `attempts/portal-filters-tags-2026-12-07/location-title-hover-2026-12-07-cursor-grok47.md#results-immutable`
- **documents** — `attempts/portal-filters-tags-2026-12-07/location-title-hover-2026-12-07-cursor-grok47.md`

## banner-overlay-other-roles-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- **parent** — location-title-hover-2026-12-07-cursor-grok47
- **type** — change
- **intent** — Remove the reserved blank strip above the list (the "N new since last visit" notice becomes a small rounded overlay pill), and move the "N other roles at company" toggle into the detail actions row.
- **hypothesis** — If `#ux-banner-slot` is zero-height with its banner/live child drawn as a ~26 px overlay pill, and the roles toggle renders as the last `.act`-styled child of `.actions-row` (table below), then the search-to-first-row gap goes 26+ → 0 px with one pill and CLS 0, and the toggle sits on the button row (1 line at 1440, no overflow at 900/800) with dropdown behaviour intact and no gap when there are no other roles.
- **metric** — search→row gap px, slot height, pill size and title overlap, pill count, CLS per action, toggle parent/height/line count/overflow, dropdown select, status-button x shift, load requests, suites. Targets in the node doc.
- **change** — `#ux-banner-slot` is zero-height (no margin/border, pointer-events none, z 30 under the findbar). The banner or live chip renders as one 20 px rounded overlay pill (theme bg, border, shadow); the leftover slot CSS is removed. `sameCompanyParts` puts the other-roles toggle as the last `.act` in `.actions-row` (same 24/36 px height, radius, font), with the table under the row and nothing when there are no other roles. ≤900 `.status-seg` no longer grows. Stamps `bo=banner-overlay-1`; test asserts the slot/pill/toggle. 4 static files deployed, no restart.
- **evidence** — `pass`: gap 26 → 0 px at every state and width; slot 26+1 → 0; pill 20 px r999, title overlap 0, one pill with live; CLS 0 for Show/Show all/live/× (load 0.0003 = baseline); toggle last at status height, 1 line at 1440/900/800, no overflow; buttons don't move; dropdown picks; 13 requests; no new suite failures; 70 pytest; Pi sha256 match.
- **results** — `attempts/portal-filters-tags-2026-12-07/banner-overlay-other-roles-2026-12-07-cursor-grok47.md#results-immutable`
- **documents** — `attempts/portal-filters-tags-2026-12-07/banner-overlay-other-roles-2026-12-07-cursor-grok47.md`

## pill-close-style-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal_extras.css`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- **parent** — banner-overlay-other-roles-2026-12-07-cursor-grok47
- **type** — change
- **intent** — The pill's × is a plain cross that only turns red on hover/keyboard focus (no blue ring sticking out), and no focus ring in the pill family bleeds past the pill edge.
- **hypothesis** — If the × loses its outline/background states and only takes `color: var(--red)` (bolder) on `:hover`/`:focus-visible`, and the pill's Show buttons use an inset focus ring, then × computed outline/shadow/border/background are none/0/transparent in every state, colour = `--red` on hover/focus, × and Show focus boxes ⊆ pill box, pill size/position unchanged, CLS 0.
- **metric** — × computed style per state, colour, containment, pill rect, CLS, suites. Targets in the node doc.
- **change** — The pill × drops its outline/background/radius states. Hover and `:focus-visible` only set `color: var(--red)` + `font-weight: 700` (120 ms colour transition). Pill Show and live-chip Show focus rings are inset (`outline-offset: -2px`). Stamps `pc=pill-close-1`; test asserts the new states. 4 static files deployed, no restart.
- **evidence** — `pass`: × in all 4 states × 1440/800 × dark/light has outline none, shadow none, border 0, bg alpha 0, box inside the pill; red = theme `--red` on hover/focus-visible; Show rings inside; pill rect unchanged; CLS 0; 24/24 assertion groups; no new suite failures; Pi sha256 match.
- **results** — `attempts/portal-filters-tags-2026-12-07/pill-close-style-2026-12-07-cursor-grok47.md#results-immutable`
- **documents** — `attempts/portal-filters-tags-2026-12-07/pill-close-style-2026-12-07-cursor-grok47.md`

## other-roles-look-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- **parent** — pill-close-style-2026-12-07-cursor-grok47
- **type** — change
- **intent** — The "N other roles at company" toggle gets back its pre-banner-overlay look (neutral pill, grey border, blue count box, normal-case text, grey chevron) but stays at the end of the detail actions row.
- **hypothesis** — If the toggle drops the `act` class and `#dossier .portal-roles-toggle`/`-count`/`-chevron`/`:hover` go back to the pre-banner-overlay rules verbatim (keeping only the truncation and placement rules), then the computed text-transform goes from uppercase to none, the colour from `--cyan` to `--text` and the border from `--blue-edge` to `--border`, the badge stays a blue box, and the toggle stays last in the row with CLS 0 and the dropdown intact.
- **metric** — the toggle, badge and chevron computed style vs the old rules; row position, line count and overflow; ellipsis and title; status-button x shift; CLS; dropdown; no style change elsewhere; suites. Targets in the node doc.
- **change** — The toggle drops the `act` class (the source of the uppercase blue look) and gains a `title`. `#dossier .portal-roles-toggle`/`:hover`/`-count`/`-chevron` go back to the pre-banner-overlay rules verbatim from the Pi backup (plus only `min-width: 0` and the label `max-width: 40ch` for ellipsis). Position, `.portal-roles` margin 0 and the ≤900 non-stretch rule stay. Stamps `rl=other-roles-look-1`; test asserts the neutral look. 3 static files deployed, no restart.
- **evidence** — `pass`: 276 assertion groups. Text-transform uppercase → none; colour `--cyan` → `--text`; border `--blue-edge` → `--border`; bg → `--bg`; 12px; badge blue box (`--blue-dim`/`--cyan`, 3px 6px); chevron `--text-mute`, at 1440/900/800 × dark/light × 1/9/long-name. Last in row, centred, 1 line, no overflow, wraps cleanly at 600/420; ellipsis + full title; status x shift 0; CLS 0; dropdown picks; other styles identical; no new suite failures; 70 pytest; Pi sha256 match.
- **results** — `attempts/portal-filters-tags-2026-12-07/other-roles-look-2026-12-07-cursor-grok47.md#results-immutable`
- **documents** — `attempts/portal-filters-tags-2026-12-07/other-roles-look-2026-12-07-cursor-grok47.md`

## hide-removal-title-hover-pill-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/filter_drawer.js`, `dashboard/user_job_notes.py`, `dashboard/http_user_extras.py`, `dashboard/portal_extras_logic.py`, `dashboard/test_portal_extras.js`, `dashboard/test_user_job_notes.py`, `dashboard/test_portal_seen.py`, `dashboard/test_portal_ui_filters.py`
- **parent** — other-roles-look-2026-12-07-cursor-grok47
- **type** — change
- **intent** — Three changes: no job is ever hidden (the whole per-user Hide feature and its endpoints removed, table kept); a cropped row title shows its full text in about 10 ms; the live chip gets the red-on-hover × and neither Show ring escapes the pill.
- **hypothesis** — If the hide controls, store, bundle fields, routes and hidden exclusions are deleted, `.ttl` uses one delegated 10 ms tooltip instead of its native title, and the live chip gets `.live-chip-x` with inset-only Show focus, then Open = catalog total, hidden endpoints 404/401, tooltip ≤ 30 ms with no pop on fast passes or uncropped titles, and no Show paint escapes the pill. Seen eyes, banner, live feed, load requests and suites stay intact.
- **metric** — Open vs total, hide controls, endpoint status, requests, eyes, row median, CLS; tooltip latency/fast-pass/uncropped/title-attr/viewport; live × style and dismiss, Show paint extent vs pill; suites. Targets in the node doc.
- **change** — Hide feature removed:
  - client controls, store and exclusion;
  - bundle `hidden` / prefs fields;
  - hidden/prefs routes, now 404;
  - `set_hidden` / `set_prefs` / `job_listed`.

  The table is kept, and `mark_seen` turns a leftover dismissal into an opened mark. `.ttl` uses one delegated 10 ms fixed tooltip. The live chip gets × (dismiss = land the jobs and hide the chip), and both Show buttons use inset-only focus. Stamps `hr=hide-removal-1`; `filters_snapshot.js` was also touched (drawer stamp only).
- **evidence** — pass:
  - Open 1232 of 1242 → 1260 of 1260.
  - Hidden/prefs 404 with a cookie, 401 without.
  - Tooltip 11.5–15.2 ms; 0 pops on 4 ms passes and on uncropped titles; flips and clamps inside the viewport; CLS 0.
  - All Show and × paint inside the pill in 16 of 16 configurations; × red = `--red`.
  - Requests 14/10 unchanged; 73 pytest passed.
  - 10 files deployed with matching sha256; one restart after quick_check ok.
- **results** — `attempts/portal-filters-tags-2026-12-07/hide-removal-title-hover-pill-2026-12-07-cursor-grok47.md#results-immutable`
- **documents** — `attempts/portal-filters-tags-2026-12-07/hide-removal-title-hover-pill-2026-12-07-cursor-grok47.md`

## show-hover-green-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal_extras.css`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- **parent** — hide-removal-title-hover-pill-2026-12-07-cursor-grok47
- **type** — change
- **intent** — The text of both pill Show buttons (notice Show / Show all, live chip Show) turns the theme green on hover and focus-visible.
- **hypothesis** — If both Show buttons get `color: var(--green)` on :hover / :focus-visible with a 120 ms transition, then the Show text goes from `--text` to the same green as the "N new" count in dark and light at 1440/800, with identical bounding boxes and CLS 0, and border, background, focus ring and × unchanged.
- **metric** — computed Show colour at rest / hover / focus-visible (12 cases), bounding boxes per state, CLS, × colour, light contrast. Targets are in the node doc.
- **change** — `.ux-banner .ux-banner-show` and `#portal-app .live-chip-btn[data-live="show"]` get `color: var(--green)` on :hover / :focus-visible with `transition: color 120ms`. Nothing else changed. Stamps `sg=show-green-1`; the test asserts both rules.
- **evidence** — pass:
  - Show text = the "N new" green on hover/focus-visible in 12 of 12 cases: dark rgb(61,191,138), light rgb(20,101,44), 7.17:1 on white.
  - Rest colour unchanged; 268 border/bg/shadow/outline/box/pill/weight fields identical to the baseline; CLS 0 over the state changes; × unchanged.
  - 4 files deployed with matching sha256; no restart.
- **results** — `attempts/portal-filters-tags-2026-12-07/show-hover-green-2026-12-07-cursor-grok47.md#results-immutable`
- **documents** — `attempts/portal-filters-tags-2026-12-07/show-hover-green-2026-12-07-cursor-grok47.md`

## signin-eye-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/test_portal_extras.js`
- **parent** — show-hover-green-2026-12-07-cursor-grok47
- **type** — change
- **intent** — The portal sign-in password field gets an eye toggle (red crossed eye = hidden, green eye = shown) that is accessible, keeps the caret, causes no layout shift and resets on submit / sign-out / tab hide. Forgot password is assessed only: no reset path exists, so a plan is written and no button added.
- **hypothesis** — If `#auth-password` gets an inline `.pw-toggle` button with SVG icons, aria state, mousedown preventDefault, caret restore and resets, then hidden = password + red crossed eye and shown = text + green eye, with the same field height, CLS 0, Enter submit, caret kept and dummy sign-in OK.
- **metric** — type / icon / colour / aria per state; field and card rects vs baseline; caret; Enter submit; reset on submit and on hide; sign-in; CLS; suites. Targets in the node doc.
- **change** — In `portal.html`, `#auth-password` is wrapped in `.pw-wrap` with an inline `.pw-toggle` button (two SVGs, aria-pressed/aria-label). `portal.css` gives red (`--red`) for hidden and green (`--green`) for shown, an inset focus ring and 34px input padding. The `portal.js` reveal block keeps the caret, sets mousedown preventDefault and resets on submit, tab hide and the auth view. A vm test was added. Stamp `pw=signin-eye-1`. No forgot-password button: no reset path exists, and the plan is in the node doc.
- **evidence** — pass:
  - Correct red/green per state in 4 of 4 configurations and in all 11 themes.
  - Same field/card height; CLS 0; caret kept; Enter submits; resets on submit, tab hide and sign-out; dummy sign-in OK.
  - Suites unchanged; pytest 73 passed.
  - 3 files deployed with matching sha256; no restart.
- **results** — `attempts/portal-filters-tags-2026-12-07/signin-eye-2026-12-07-cursor-grok47.md#results-immutable`
- **documents** — `attempts/portal-filters-tags-2026-12-07/signin-eye-2026-12-07-cursor-grok47.md`

## tag-colors-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/theme.css`, `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/test_tag_colors.js` (new)
- **parent** — signin-eye-2026-12-07-cursor-grok47
- **type** — change
- **intent** — Row tag colours are fixed, intuitive and per-theme (location teal, experience yellow, work mode lime/amber/blue-grey, pay gold-green, source blue, direct apply green, warnings red/orange, others purple/grey), with contrast ≥ 4.5 in all 11 themes and no colour change after load. NOT deployed.
- **hypothesis** — If one per-theme block in `theme.css` (loaded first in `<head>`) defines per-theme category variables and colours every row tag above the shared shell rules, including the ≤900px text-dim override, then post-load colour changes drop from baseline to 0, experience is yellow in 11/11 themes at 1440/420, and min contrast is ≥ 4.5, with order, sizes and row heights unchanged.
- **metric** — computed tag colours at first paint vs +3.5 s vs theme round-trip (change count); grey count; yoe hue; contrast min across 11 themes; order/box/row-height guard. Details in the node doc.
- **change** — `theme.css` gains a per-theme row-tag palette: 11 themes × 11 categories × fg/bd/bg, plus `--tag-surfaces`. `portal.css` drops the location region ink and colours every row tag category from `--tag-*` at #portal-app specificity, above the shell's ≤900px grey rule. Stamps `tc=tag-colors-1`. New `test_tag_colors.js`.
- **evidence** — pass (local metrics; approved 09:52 and deployed in `eye-dim-tag-colors-deploy-2026-12-07-cursor-grok47`). Before approval this read: partial, awaiting approval (NOT deployed).
  - Width flips 272 → 0; grey 272 → 0; changes after load / round-trip / re-render / live 0.
  - Contrast < 4.5: 35 → 0; minimum 3.40 → 5.40 (selected 5.00, hover 4.98).
  - Experience yellow in 22 of 22 runs; order, box and row height have 0 differences over 825 tags.
  - Tests unchanged.
- **results** — `attempts/portal-filters-tags-2026-12-07/tag-colors-2026-12-07-cursor-grok47.md#results-immutable`
- **documents** — `attempts/portal-filters-tags-2026-12-07/tag-colors-2026-12-07-cursor-grok47.md`

## eye-dim-tag-colors-deploy-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/theme.css` (deploy only, no edit), `dashboard/test_portal_extras.js`
- **parent** — tag-colors-2026-12-07-cursor-grok47
- **type** — change
- **intent** — The sign-in password eye is about 15–20% smaller and dimmer at rest (full colour on hover/focus), and it ships together with the approved tag colours (theme.css / portal.css / portal.html) to the Pi.
- **hypothesis** — If the eye glyph goes 16 → 13 px with resting opacity 0.75 (1 on hover/focus-visible) and the hit target stays ≥ 28 px, then the eye's non-text contrast on the field stays ≥ 3:1 in all 11 themes, red/green per state is unchanged, field height and CLS are unchanged, and the tag-colour metrics re-verify (0 width flips, 0 grey, min contrast ≥ 4.5, order/box/row height unchanged). The deploy then gives matching sha256 and passing live checks with no restart.
- **metric** — glyph px; hit target px; resting/hover opacity; minimum non-text contrast across 11 themes × 2 states; field height / CLS vs baseline; tag width flips / grey / min contrast / guard; sha256 match; live checks. Details in the node doc.
- **change** — Eye: glyph 16 → 13px; button spans the full input height (30 × 29.39 target); opacity 0.75 at rest, 1 on hover/focus-visible; focus is a 1px outline at offset −2px. Stamp `eye=eye-dim-1`; test assertions updated. Deployed theme.css + portal.css + portal.html (with the approved tag colours); no restart.
- **evidence** — pass:
  - Eye: min resting contrast 3.21 (dim red) in 11 themes × 2 states; colours, field height and CLS unchanged.
  - Tags: 0 width flips, 0 grey, min contrast 5.40; guard 0 differences over 825 tags.
  - Tests unchanged.
  - sha256 matches on 3 files; live checks pass; no restart.
- **results** — `attempts/portal-filters-tags-2026-12-07/eye-dim-tag-colors-deploy-2026-12-07-cursor-grok47.md#results-immutable`
- **documents** — `attempts/portal-filters-tags-2026-12-07/eye-dim-tag-colors-deploy-2026-12-07-cursor-grok47.md`
