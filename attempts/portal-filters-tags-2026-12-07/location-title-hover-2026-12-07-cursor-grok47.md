# location-title-hover-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — seen-eye-2026-12-07-cursor-grok47 (`attempts/portal-filters-tags-2026-12-07/seen-eye-2026-12-07-cursor-grok47.md`)
- **type** — change
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`
- **since** — 2026-12-07T07:05-05:00

## Intent

Two row changes from Yogesh's screenshots.

1. **Location tag only.** He chose "Location tag only (for example Porto, Portugal (Hybrid)), with no separate country tag."
   - Remove the first `tag region country-tag` (the `regionChipLabel` value) from list rows.
   - The location tag becomes the only place a row shows a location. Its text is the location with case-insensitive repeated comma segments removed ("Berlin, Berlin, Germany" → "Berlin, Germany"), keeping "+N" for multi-location.
   - The trailing-country strip from the parent node (`cityPart` / `namesCountry`) goes, so "United States" shows as itself instead of blank.
   - The existing "bare Remote equal to the work-mode tag" skip stays (no duplicate).
2. **Full title on hover.** The row title `.ttl` gets a native `title` attribute with the full escaped title. It is built in `jobRowHtml`, so every re-render, keyed patch and live-feed patch carries it. The row stays one line with an ellipsis. Touch long-press uses native behaviour. The detail header gets a `title` only if it truncates.

Out of scope, left as is:
- the detail header's region chip and the "Other roles" table region column (not list rows);
- the "(Hybrid)" repeat in location text such as "Porto, Portugal (Hybrid)" next to the Hybrid tag.

## Preflight

- **Country tag:** pushed in `jobRowHtml` from `regionChipLabel(job)`, which uses the catalog region and the `job.region` fallback, US → "US".
- **Location tag:** `rowLocationTag(job, modeLabel, country)` → `cityPart()` strips a trailing segment naming the country. A US-only "United States" therefore returns "" and showed only the US country tag.
- **Extras:** `portal_extras.js` `quietListBits` drops the region match reason because "the row's country tag already shows the job's region". Keep the suppression, since the location tag shows where the job is and re-adding it would bring country text back, but fix the comment.
- **Tests:** none assert `country-tag`, `cityPart` or `rowLocationTag` (grep over `dashboard/test_*.js|py`), so there are no test updates for Request 1.
- **Detail `h2`:** `.id-band h2` wraps (`flex: 1 1 auto`, no clamp or nowrap). Expected not truncated; measured below.

## Hypothesis

If `jobRowHtml` stops pushing the country tag and `rowLocationTag` shows the deduped location (first place plus "+N"), and `.ttl` carries `title="<full title>"`, then:
- country-tag count goes to 0 on every rendered row;
- five9 reads "Porto, Portugal (Hybrid)", hellofresh "Berlin, Germany", US-only "United States";
- every `.ttl[title]` equals the full job title;
- row height median stays at baseline (±0.5 px), with CLS 0 and the same load requests.

## Metric

- `.country-tag` count across rendered rows: baseline → 0.
- First tag text per fixture row (five9-like, hellofresh-like, US-only, multi-city, IFS-like "Birmingham, England, gb"): before → after.
- `.ttl` `title` attribute === `job.title` for all rendered rows (count mismatches → 0). The long-title row is truncated (`scrollWidth > clientWidth`) and its title attribute is the full text.
- Detail `h2` truncated? (`scrollWidth > clientWidth` or clamp) → add `title` only if true.
- Row height median (px) before → after (±0.5); load CLS ≤ baseline; CLS 0 on filter change.
- Load request count is unchanged.
- **Suites:**
  - `node --check` on changed JS;
  - `test_portal_extras.js`, `test_filter_drawer.js`, `test_jobs_map.js`, `test_list_search.js` (run only);
  - all other `dashboard/test_*.js` with no new failures (the four already-failing app.js/catalog suites may stay failing).
- **baseline** — Results, "Measure", fixture `/tmp/portal-loc`, dummy `loc1@example.test`.
- **guardrail** — never submit; fixture/dummy only; `list_search.js` untouched; static-only deploy (no restart) with sha256 match.
- **repeat** — `.venv/bin/python3 /tmp/portal-loc/build_loc.py`, `dashboard/portal_standalone.py --port 8796 --jobs-db /tmp/portal-loc/jobs.db --portal-db /tmp/portal-loc/user_portal.db`, `.venv/bin/python3 /tmp/portal-loc/measure_loc.py <label>`.

## Change

- **`portal.js`:**
  - `jobRowHtml` no longer computes `regionChipLabel` or pushes `tag region country-tag`.
  - `US_PLACE_NAMES` / `namesCountry` / `cityPart` are replaced by `dedupePlace` (drops case-insensitive repeated comma segments only).
  - `rowLocationTag(job, modeLabel)` shows the first deduped place. Multi-location renders `.loc-multi` with `.loc-place` (ellipsizes) plus `.loc-more` " +N" (never clipped).
  - `.ttl` gets `title="<esc full title>"`.
  - The extras load stamp gains `&loc=location-title-1`.
- **`portal.css`:** the `.loc-tag` comment is updated. `.loc-multi` is inline-flex; `.loc-place` has min-width 0 and an ellipsis; `.loc-more` is flex none.
- **`portal_extras.js`:** comment in `quietListBits` only.
- **`portal.html`:** `&amp;loc=location-title-1` on the portal.css and portal.js stamps.
- The detail `h2` gets no title because it wraps and never truncates.

## Evidence

`pass`:
- country-tag 77 → 0;
- `.ttl[title]` mismatches 0 of 80 (missing 80 → 0);
- row median 97.48 → 97.48;
- load CLS 0.0003 → 0.0003, filter CLS 0.1383 → 0.1383 (same row re-flow as baseline), 13 → 13 requests;
- suites show no new failures;
- Pi sha256 match, no restart.

## Results (immutable)

### Measure (this node is the baseline)

Fixture `/tmp/portal-loc` (BASE_REV 773900, 1207 jobs plus fixture rows), dummy `loc1@example.test`. Command: `.venv/bin/python3 /tmp/portal-loc/measure_loc.py before`.
- 77 `.country-tag` in 80 rendered rows; 80 `.ttl` without `title`; 4 truncated titles.
- Row median 97.48 px; ttl height 15.59.
- Load CLS 0.0003; filter CLS 0.1383; 13 load requests.
- Tags before:
  - five9: `Portugal`, `Porto, Portugal (Hybrid)`
  - hf: `Germany`, `Berlin`
  - usonly: `US` only (no location tag)
  - multi: `Germany`, `Munich, Bavaria +2`
  - ifs: `UK`, `Birmingham, England, gb`
  - capco: `US`, `Middle East - Doha`
- Screenshots `/tmp/portal-loc/before-list-{dark,light}.png`, `before-detail-dark.png`.

### After

Command: `measure_loc.py after`, run twice; the second run is after the "+N" split.
- `country_tags` 0; `title_attr_mismatch` []; `title_attr_missing` 0; truncated titles 4 (the hover shows the full text).
- capco hover title equals the full title with en dash, quotes and `<>`.
- Row median 97.48. Every target row matches its baseline height: 97.48 ×6, kitchen 111.98 = 111.98.
- Load CLS 0.0003; filter CLS 0.1383; 13 requests.
- Tags after:
  - five9: `Porto, Portugal (Hybrid)`
  - hf: `Berlin, Germany`
  - usonly: `United States`
  - multi: `Munich, Bavaria, Germany +2`
  - ifs: `Birmingham, England, gb`
  - capco: `Middle East - Doha`
- First run: multi's "+2" was clipped by the chip ellipsis ("Munich, Bavaria, Germany …"). Fixed with the `.loc-multi` split.
- Second run, `plus_n_visible`: job-multi and job-kitchen " +2" inside the chip right edge, chip height 21 px. The screenshot shows "Munich, Bavaria, Germa… +2".
- Detail h2 (ifs, long title): `ws normal`, `clamp none`, `truncX/Y false` at 1440 and 900 widths. No title added.
- Screenshots `/tmp/portal-loc/after-list-{dark,light}.png`, `after-detail-dark.png`.

### Suites

- `node --check` passes on portal.js and portal_extras.js.
- `test_portal_extras.js` ok; `test_filter_drawer.js` pass 32; `test_jobs_map.js` checks 80; `test_list_search.js` pass 51 (run only).
- All other `dashboard/test_*.js` are green except the four already failing (`test_jobs_paging`, `test_list_seen_label`, `test_list_tag_dedupe`, `test_source_filter_catalog`). No new failures.
- `pytest dashboard/test_portal*.py`: 70 passed.
- No test asserted the country tag, so none were updated.

### Deploy

- Pi pre-hashes matched the Mac baselines (portal.js `eb761d8c…`, portal.css `8a03cdb9…`, portal.html `b39af865…`, portal_extras.js `fe99a385…`).
- Backup: `/home/yoges/job-hunter-staging/backup-pre-location-title-2026-12-07/dashboard/static/`.
- scp of the 4 files; sha256 identical on both sides:
  - portal.js `4ea341cf…`
  - portal.css `3edda021…`
  - portal.html `f489093f…`
  - portal_extras.js `27753a6a…`
- Checks:
  - `/portal` 200 with 2 `loc=location-title-1` stamps; the stamped portal.js is 200 and contains `loc-multi`.
  - `/api/u/auth/me` 401 without a cookie; `/api/stats` 200 on loopback.
  - `system-health?fresh=1` integrity_ok True; Tailscale `/portal` 200 from the Mac; service active. No restart (static only).
- Cleanup: fixture server stopped; fixture snaps `r42-*` and `r773901-*` plus `data/jd_work_mode_cache.json` (301 `job-*` fixture keys) trashed.

## Addendum
