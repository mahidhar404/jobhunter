# Filter and search UX

- **question** — How should the portal search box accept plain words and still honor the catalog operators, without a paid search API?
- **success** — `node dashboard/test_list_search.js` from 32 to 40 (marketplace typeahead); prior prod-search 24 → 32; typo 18 → 24; google 0 → 18
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No paid search API. No GPL copy of a search library. Do not edit jd_format.js, skills_extract.js, theme.css, or filter_drawer.js on this node. Leave the Map button and filter favorites in place. Portal users must not call owner-only `/api/jobs/search`. Keep blaze-1 list debounce; suggest filters in-memory only (≤120ms client debounce); no network per keystroke.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-05T11:07-05:00` **open** `cursor:grok47` node `findbar-chips-2026-12-05-cursor-grok47` parent `findbar-restore-2026-12-04-cursor-grok47` files: `dashboard/static/list_search.js`, `dashboard/static/list_search.css`, `dashboard/test_list_search.js`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/app.js`, `dashboard/static/omnidex-shell.css`
- `2026-12-05T11:20-05:00` **closed** `cursor:grok47` node `findbar-chips-2026-12-05-cursor-grok47` evidence `pass`

- `2026-12-04T07:18-05:00` **open** `cursor:grok47` node `findbar-restore-2026-12-04-cursor-grok47` parent `suggest-typeahead-2026-12-04-cursor-grok47` files: `dashboard/static/list_search.js`, `dashboard/static/list_search.css`, `dashboard/test_list_search.js`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/filter_drawer.js`, `dashboard/static/filter_drawer.css`
- `2026-12-04T07:21-05:00` **closed** `cursor:grok47` node `findbar-restore-2026-12-04-cursor-grok47` evidence `pass`


- `2026-12-04T06:49-05:00` **open** `cursor:grok47` node `suggest-typeahead-2026-12-04-cursor-grok47` parent `prod-search-2026-12-04-cursor-grok47` files: `dashboard/static/list_search.js`, `dashboard/static/list_search.css`, `dashboard/test_list_search.js`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.js`, `dashboard/static/portal.html`
- `2026-12-04T06:55-05:00` **closed** `cursor:grok47` node `suggest-typeahead-2026-12-04-cursor-grok47` evidence `pass`

- `2026-12-04T06:06-05:00` **open** `cursor:grok47` node `wire-drawer-2026-12-04-cursor-grok47` parent `visible-drawer-2026-12-04-cursor-grok47` files: `dashboard/static/filter_drawer.js`, `dashboard/static/filter_drawer.css`, `dashboard/test_filter_drawer.js`, `dashboard/static/portal.js`
- `2026-12-04T06:12-05:00` **closed** `cursor:grok47` node `wire-drawer-2026-12-04-cursor-grok47` evidence `pass`

- `2026-12-04T06:05-05:00` **open** `cursor:grok47` node `prod-search-2026-12-04-cursor-grok47` parent `typo-jd-2026-12-04-cursor-grok47` files: `dashboard/static/list_search.js`, `dashboard/static/list_search.css`, `dashboard/test_list_search.js`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.html`
- `2026-12-04T06:12-05:00` **closed** `cursor:grok47` node `prod-search-2026-12-04-cursor-grok47` evidence `pass`

- `2026-12-03T19:36-05:00` **open** `cursor:grok47` node `google-search-2026-12-03-cursor-grok47` parent `none` files: `dashboard/static/list_search.js`, `dashboard/static/list_search.css`, `dashboard/test_list_search.js`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.js`

## google-search-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/list_search.js`, `dashboard/static/list_search.css`, `dashboard/test_list_search.js`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.js`
- **parent** — none
- **type** — change
- **intent** — Make portal job search feel like a single box: plain words rank the jobs already on the card, and operators stay available when someone wants them.
- **hypothesis** — If free text ranks exact company and title hits first, keeps an AND of tokens, and falls back to OR only when AND is empty, while `company:` / `jd:` / quotes / `-term` stay strict, then `node dashboard/test_list_search.js` moves from 0 passing assertions to 18 without a paid search API and without editing jd_format.js, skills_extract.js, or theme.css.
- **metric** — assertions in `node dashboard/test_list_search.js`; baseline 0; target 18; guardrail no paid API, map button stays, favorites stay in the filter popover
- **change** — `list_search.js` ranks plain text (exact company/title, then AND, then OR if AND is empty). Operators `company:`, `title:`, `location:`, `jd:`, `tag:`, `source:`, `id:`, quotes, and `-term` stay strict. Portal applies it after the existing filters, debounced 200ms.
- **evidence** — pass, `node dashboard/test_list_search.js` 0 → 18
- **results** — `attempts/filter-search-ux/google-search-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/filter-search-ux/google-search-2026-12-03-cursor-grok47.md`

- `2026-12-03T19:48-05:00` **closed** `cursor:grok47` node `google-search-2026-12-03-cursor-grok47` evidence `pass`

- `2026-12-04T00:12-05:00` **open** `cursor:grok47` node `filter-controls-2026-12-04-cursor-grok47` parent `google-search-2026-12-03-cursor-grok47` files: `dashboard/static/filter_drawer.js`, `dashboard/static/filter_drawer.css`, `dashboard/test_filter_drawer.js`, `dashboard/static/filters_snapshot.js`
- `2026-12-04T00:20-05:00` **closed** `cursor:grok47` node `filter-controls-2026-12-04-cursor-grok47` evidence `pass`

## filter-controls-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/filter_drawer.js`, `dashboard/static/filter_drawer.css`, `dashboard/test_filter_drawer.js`, `dashboard/static/filters_snapshot.js`
- **parent** — google-search-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Replace the portal filter form with a drawer of sliders, radios, chip lists, and switches that narrow the same catalog list.
- **hypothesis** — If years, salary, posted window, work mode, clearance, staffing, Easy Apply, regions, sources, and skills are expressed as those controls and applied to each job, then `node dashboard/test_filter_drawer.js` moves from 0 assertions to 16 without editing portal_extras.js, portal.html, theme.css, or jobs_map.css.
- **metric** — assertions in `node dashboard/test_filter_drawer.js`; baseline 0; target 16; guardrail favorites markup stays, map stylesheet stays
- **change** — Filter drawer with posted pills, region/source/skill chips, work-mode and constraint radios, years and salary dual sliders, and switches. Precise bounds apply inside the existing rank path.
- **evidence** — pass, `node dashboard/test_filter_drawer.js` 0 → 16
- **results** — `attempts/filter-search-ux/filter-controls-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/filter-search-ux/filter-controls-2026-12-04-cursor-grok47.md`

- `2026-12-04T00:14-05:00` **open** `cursor:grok47` node `typo-jd-2026-12-04-cursor-grok47` parent `google-search-2026-12-03-cursor-grok47` files: `dashboard/static/list_search.js`, `dashboard/test_list_search.js`, `dashboard/static/filters_snapshot.js`
- `2026-12-04T00:16-05:00` **open** `cursor:grok47` node `visible-drawer-2026-12-04-cursor-grok47` parent `filter-controls-2026-12-04-cursor-grok47` files: `dashboard/static/filter_drawer.js`, `dashboard/static/filter_drawer.css`, `dashboard/static/filters_snapshot.js`
- `2026-12-04T00:22-05:00` **closed** `cursor:grok47` node `visible-drawer-2026-12-04-cursor-grok47` evidence `pass`

## typo-jd-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/list_search.js`, `dashboard/test_list_search.js`, `dashboard/static/filters_snapshot.js`
- **parent** — google-search-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Light free-text fold and card-snippet `jd:` matching without paid APIs or owner JD grep.
- **hypothesis** — If `list_search.js` folds case/punctuation/plural, applies 1-edit only against catalog company names, expands `jd:` to card snippet/title/tags, and stamps `list-search-2`, then `node dashboard/test_list_search.js` moves from 18 to 24 without calling `/api/jobs/search`.
- **metric** — assertions in `node dashboard/test_list_search.js`; baseline 18; target 24; guardrail no paid API, no portal call to `/api/jobs/search`
- **change** — foldVariants + 1-edit company names + card-snippet `jd:` bag; stamp `list-search-2`; `/api/jobs/search` left blocked for portal
- **evidence** — pass, `node dashboard/test_list_search.js` 18 → 24
- **results** — `attempts/filter-search-ux/typo-jd-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/filter-search-ux/typo-jd-2026-12-04-cursor-grok47.md`

- `2026-12-04T00:16-05:00` **closed** `cursor:grok47` node `typo-jd-2026-12-04-cursor-grok47` evidence `pass`

## prod-search-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/list_search.js`, `dashboard/static/list_search.css`, `dashboard/test_list_search.js`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.html`
- **parent** — typo-jd-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Production findbar polish plus card/index reuse so search feels finished without heavy work on every key.
- **hypothesis** — If card views and company norms are cached on `noteCatalog`, findbar chrome is polished, and the stamp bumps to `list-search-3`, then `node dashboard/test_list_search.js` moves from 24 to 32 without paid search, without editing filter_drawer.js, and without per-keystroke catalog fetch or index rebuild.
- **metric** — assertions in `node dashboard/test_list_search.js`; baseline 24; target 32; guardrail blaze-1 debounce, no paid API, no filter_drawer.js edit
- **change** — card/index cache on noteCatalog; findbar polish; stamp `list-search-3`; portal placeholder `/` hint
- **evidence** — pass, `node dashboard/test_list_search.js` 24 → 32
- **results** — `attempts/filter-search-ux/prod-search-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/filter-search-ux/prod-search-2026-12-04-cursor-grok47.md`


## wire-drawer-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/filter_drawer.js`, `dashboard/static/filter_drawer.css`, `dashboard/test_filter_drawer.js`, `dashboard/static/portal.js`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.html`
- **parent** — visible-drawer-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Finish Pi filter drawer wiring: blaze-1 cache-aware precise sliders, no mouseleave close on list, skills from catalog tags, legacy selects hidden.
- **hypothesis** — If filterSignature includes drawer signature, jh-fd skips mouseleave-close, apply batches one flush, and skills harvest catalog tags, then test_filter_drawer.js 16→22 and Pi serves filter-drawer-3 without list_search edits.
- **metric** — assertions 16→22; Pi ver filter-drawer-3; guardrail no skills_extract in drawer
- **change** — signature in blaze cache; mouseleave off in jh-fd; 180ms batch flush; harvestSkills; hideLegacy; stamp filter-drawer-3
- **evidence** — pass, `node dashboard/test_filter_drawer.js` 16 → 22; Pi filter-drawer-3
- **results** — `attempts/filter-search-ux/wire-drawer-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/filter-search-ux/wire-drawer-2026-12-04-cursor-grok47.md`

## suggest-typeahead-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/list_search.js`, `dashboard/static/list_search.css`, `dashboard/test_list_search.js`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.js`, `dashboard/static/portal.html`
- **parent** — prod-search-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Marketplace-style as-you-type suggestions under the sticky findbar.
- **hypothesis** — If in-memory company/title/location/skill/recent matches paint in a visible dropdown with ~100ms debounce and `list-search-4`, then assertions move 32→40 without per-key network.
- **metric** — assertions 32→40; guardrail in-memory only
- **change** — scored typeahead + highlight dropdown + 100ms debounce + ensureFullCatalog on focus; stamp list-search-4
- **evidence** — pass, `node dashboard/test_list_search.js` 32 → 40
- **results** — `attempts/filter-search-ux/suggest-typeahead-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/filter-search-ux/suggest-typeahead-2026-12-04-cursor-grok47.md`


## findbar-restore-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/list_search.js`, `dashboard/static/list_search.css`, `dashboard/test_list_search.js`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/filter_drawer.js`, `dashboard/static/filter_drawer.css`
- **parent** — suggest-typeahead-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Restore Search+Filters side-by-side findbar; globe left of OPEN in header; Filters N jobs matches loaded Open count.
- **hypothesis** — If list_search leaves `#map-toggle` in the header, findbar CSS keeps search+Filters on one row, drawer stops stomping the job-count phrase, and stamps bump to list-search-5 / filter-drawer-4, then layout+count match locked UX while typeahead and drawer tests still pass.
- **metric** — map parent mission-stats; search|Filters same row; tests ≥40/≥22; Pi list-search-5; Filters N≈Open when loaded
- **change** — map stays in header; findbar search|Filters row; drawer no longer stomps job count; stamps list-search-5 / filter-drawer-4 / blaze-4
- **evidence** — pass, tests 40/22; Pi list-search-5 + filter-drawer-4 + blaze-4
- **results** — `attempts/filter-search-ux/findbar-restore-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/filter-search-ux/findbar-restore-2026-12-04-cursor-grok47.md`

## findbar-chips-2026-12-05-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/list_search.js`, `dashboard/static/list_search.css`, `dashboard/test_list_search.js`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/app.js`, `dashboard/static/omnidex-shell.css`
- **parent** — findbar-restore-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Locked Search|Filters row with removable operator chips; free text stays short; Map stays left of OPEN.
- **hypothesis** — If CHIP_OPS peel into chips, composed query ranks, Filters quiet `Filters · N`/dot, stamps `list-search-7` / `findbar-chips-1`, then tests 41→≥48 without paid search or Map-in-findbar.
- **metric** — assertions ≥48; stamp list-search-7; findbar-chips-1; Map not in findbar
- **change** — CHIP_OPS peel/compose + op-chip UI; quiet Filters; portal/app composed query; stamps list-search-7 / findbar-chips-1; tests 41→51
- **evidence** — pass, tests 41→51; Pi offline (Mac ready; detail-meta-1 + new-since-1 bundled in portal.html)
- **results** — `attempts/filter-search-ux/findbar-chips-2026-12-05-cursor-grok47.md` section Results
- **documents** — `attempts/filter-search-ux/findbar-chips-2026-12-05-cursor-grok47.md`

## Stopped

- 2026-12-05 — done — findbar chips pass — Mac list-search-7 / findbar-chips-1 (51 asserts); Pi offline, scp ready; hard-refresh when up

- 2026-12-05 — solving — findbar operator chips (`list-search-7` / `findbar-chips-1`)

- 2026-12-04 — done — findbar restore pass — Pi list-search-5 / filter-drawer-4 / blaze-4; hard-refresh Tailscale
- 2026-12-04 — solving — findbar restore (map out of filters row; side-by-side search+Filters; count sync)

- 2026-12-04 — done — marketplace typeahead metric met — 40 assertions; Pi `list-search-4`

- 2026-12-04 — solving — marketplace typeahead node open (`list-search-4`)

- 2026-12-04 — done — wire-drawer metric met — 22 assertions; Pi filter-drawer-3

- 2026-12-04 — prod-search closed pass 32 / Pi `list-search-3`; wire-drawer closed pass 22 / Pi `filter-drawer-3`

- 2026-12-04 — done — typo / card-snippet `jd:` metric met — 24 assertions passing; full JD store search still blocked for portal

- 2026-12-04 — exploring reopened — typo / card-snippet `jd:` track — prior filter control 16 and google-search 18 still held

- 2026-12-04 — done — filter control metric met — 16 assertions passing

- 2026-12-03 — done — success metric met and guardrails held — 18 assertions passing
