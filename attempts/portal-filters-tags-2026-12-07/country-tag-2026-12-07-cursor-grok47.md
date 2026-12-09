# country-tag-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — filters-tags-2026-12-07-cursor-grok47 (`attempts/portal-filters-tags-2026-12-07/filters-tags-2026-12-07-cursor-grok47.md`)
- **type** — change
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js` (stale comment only)
- **since** — 2026-12-07T06:12-05:00

## Intent

Yogesh's feedback on the parent: the green plain-text country (`.row-region`) is still on the title line, and the location tag repeats the city and the country ("BERLIN, BERLIN, GERMANY"). Remove the green text always, show that same country value as the first regular tag, then a cleaned city-only location tag, then the existing order.

## Hypothesis

If `jobRowHtml` stops emitting `.row-region` and instead pushes `regionChipLabel(job)` as a first `tag region country-tag`, and `rowLocationTag` dedupes comma segments (case-insensitive), drops a trailing segment naming that country, skips the tag when nothing is left, and renders in normal case as a sibling of the country tag, then:
- `.row-region` elements in rendered rows go from > 0 to **0**;
- the hellofresh-equivalent row reads `Germany`, `Berlin`, `2+`, `Hybrid`, `greenhouse`, `Direct apply`;
- a "United States"-only row shows the country tag and no location tag;
- a multi-location row shows `<first city> +N`;

without changing row height (median and distinct heights equal to baseline within 0.5 px), load CLS (≤ 0.0018) or filter-change CLS (0), and with the JS suites green.

Belief this fork changes: the parent kept the green region text unless the location only named the region, and kept the raw location string. Yogesh wants the country always as a tag and the location without repeats.

## Metric

- **name**
  - (1) count of `.row-region` elements across rendered rows (`#job-list .row-region`);
  - (2) tag classes and text in order on `job-hf` (hellofresh-equivalent), `job-usonly`, `job-multi`;
  - (3) row heights (min / median / max / distinct over the first 40 rows) and the three fixture rows' heights;
  - (4) CLS on load and after a drawer filter click;
  - (5) `node --check` on changed files; `test_portal_extras.js`, `test_filter_drawer.js`, `test_jobs_map.js`, `test_list_search.js` (run only); `pytest dashboard/test_portal*.py`.
- **baseline** — this node measures its own baseline before the edit (Results, "Baseline"). Fixture `/tmp/portal-ct` (1203 jobs + 3 rows above), dummy `countrytag@example.test`, 1440×900, dark and light themes.
- **target**
  - (1) 0;
  - (2) `job-hf`: country `Germany`, location `Berlin`, `2+`, `Hybrid`, `greenhouse`, `Direct apply`; `job-usonly`: country tag only (no location tag); `job-multi`: country, `<city> +2`, then the rest; country tag styled as `.tag.region` (normal case, same height/padding/font as neighbours);
  - (3) median and distinct row heights equal to baseline ±0.5 px; meta-line still ≤ 2 chip rows (49 px cap);
  - (4) load CLS ≤ 0.0018; filter click CLS 0;
  - (5) all green except the known pre-existing `test_source_filter_catalog.js` (not in this list).
- **guardrail**
  - never submit; fixture/dummy data only; no real PII;
  - `list_search.js` untouched (another session's open claim);
  - deploy only changed files with sha256 match; no restart unless Python changes (none planned);
  - no whole-dashboard rsync.
- **repeat**
  - `.venv/bin/python3 /tmp/portal-ct/build_ct.py`
  - `.venv/bin/python3 dashboard/portal_standalone.py --port 8795 --jobs-db /tmp/portal-ct/jobs.db --portal-db /tmp/portal-ct/user_portal.db`
  - `.venv/bin/python3 /tmp/portal-ct/measure_ct.py <label>`

## Change

- `portal.js`:
  - `jobRowHtml` no longer emits `.row-region`; the title line is only `.ttl`;
  - the first tag is `<span class="tag region country-tag">` with `regionChipLabel(job)` (the value `.row-region` used to show);
  - new `namesCountry()` and `cityPart()`: comma segments deduped case-insensitively, trailing segment naming the country dropped (US synonyms included);
  - `rowLocationTag(job, modeLabel, country)` returns the city chip only (first non-empty city of a multi-location string + " +N", full text in `title`), or "" when nothing is left beyond the country or a bare "Remote" equal to the mode chip;
  - order: country, city, YoE, work mode, pay, source(s), apply kind, others;
  - extras stamp `ct=country-tag-1`.
- `portal.css`: `.row-region` rule removed; `.tag.loc-tag` is normal case, `--meta-region` ink and edge, transparent fill (outline sibling of the filled `.tag.region` country chip).
- `portal.html`: `ct=country-tag-1` on portal.css and portal.js.
- `portal_extras.js`: comment only (`quietListBits` never re-added the green text; it only skips the region reason because the row shows it).

## Evidence

`pass`: `.row-region` 76 → 0; job-hf tags Germany, Berlin, 2+, Hybrid, greenhouse, Direct apply; US-only row has the country tag only; multi row "Munich, Bavaria +2"; row heights unchanged (69.5 / 97.5 / 112, median 97.5); load CLS 0.001 (before 0.001), filter click 0; suites green; 4 files sha256-matched on the Pi; no restart.

## Results (immutable)

### Baseline — `/tmp/portal-ct/before.json` (`measure_ct.py before`, code as deployed by the parent)

- dark (`classic`) and light give identical structure:
  - first 40 rows: min 69.5, median 97.5, max 112, distinct {69.5, 97.5, 112}; 3 titles ellipsized; max 2 chip rows;
  - `.row-region` elements: **76** (each on `.ttl-line` next to `.ttl`);
  - `job-hf`: 97.5 px; title line `ttl` + `row-region` "Germany"; title width 209 px, clipped; tags `loc-tag` "Berlin, Berlin, Germany", `yoe` 2+, Hybrid, greenhouse, Direct apply (Yogesh's screenshot reproduced);
  - `job-usonly`: tags `loc-tag` "United States", 3+, In-person, $150K–$190K, lever, Direct apply (no `.row-region`: the parent's "location only names the region" branch);
  - `job-multi`: `row-region` "Germany"; `loc-tag` "Munich, Bavaria, Germany +2", 5+, Remote, ashby, Direct apply;
  - `job-kitchen`: 112 px; `row-region` "US"; `loc-tag` "San Francisco, CA +2" …
- CLS: load 0.001 (dark and light); drawer Hybrid pill click 0.
- Screenshots: `/tmp/portal-ct/before-{dark,light}-{job-hf,job-usonly,job-multi,job-kitchen}.png`.

### After — `/tmp/portal-ct/after.json` (`measure_ct.py after`)

- dark and light:
  - first 40 rows: min 69.5, median **97.5**, max 112, distinct {69.5, 97.5, 112} (unchanged); 2 titles ellipsized; max 2 chip rows (49 px cap holds);
  - `.row-region` elements: **0**; children of `.ttl-line` other than `.ttl`: 0 (also 0 after the filter click);
  - `job-hf`: 97.5 px; title line `ttl` only, width 264 px (was 209), still one line with ellipsis; tags **`region country-tag` Germany, `loc-tag` Berlin, `yoe` 2+, Hybrid, greenhouse, Direct apply**;
  - `job-usonly`: `country-tag` US, 3+, In-person, $150K–$190K, lever, Direct apply (no location tag, no duplicate);
  - `job-multi`: `country-tag` Germany, `loc-tag` "Munich, Bavaria +2", 5+, Remote, ashby, Direct apply;
  - `job-kitchen`: 112 px; `country-tag` US, `loc-tag` "San Francisco, CA +2", 4+, Hybrid, $210K–$260K, greenhouse, lever, then Direct apply / Multi-opening / yes visa in `+3`.
- Tag box (computed, job-hf): country, city, Hybrid, greenhouse and Direct apply all 21 px high, 10px font, padding 3px 6px, radius 4px, `text-transform: none` (YoE "2+" keeps the theme's uppercase, no visible effect). Dark: country ink rgb(126,240,196) fill 0.14, city same ink with transparent fill. Light: ink rgb(16,103,108), edge rgb(23,146,153).
- CLS: load **0.001** (dark and light); drawer Hybrid pill click **0**.
- Screenshots: `/tmp/portal-ct/after-{dark,light}-{job-hf,job-usonly,job-multi,job-kitchen}.png`.
- Suites: `node --check` portal.js, portal_extras.js ok; `test_portal_extras.js` ok; `test_filter_drawer.js` pass 32; `test_jobs_map.js` checks 80; `test_list_search.js` pass 51 (run only; `list_search.js` not edited); `test_catalog_tags.js`, `test_list_tag_stamp.js`, `test_non_us_location.js`, `test_unresolved_url_badge.js`, `test_posted_tag_dedupe.js` ok; `pytest dashboard/test_portal*.py` 67 passed.

### Deploy (Pi `/home/yoges/job-hunter-staging`)

- Pre-check: Pi `static/portal.js`, `portal.css`, `portal.html`, `portal_extras.js` matched the Mac baselines (the parent's deployed sha256).
- Backup: `backup-pre-country-tag-2026-12-07/dashboard/static/` (4 files).
- scp those 4; sha256 Mac = Pi: `cf91f575…62be` portal.js, `48789f68…f698` portal.css, `2a86c65f…3e78` portal.html, `87fd7de1…732c` portal_extras.js.
- No Python changed, so no restart (`ActiveEnterTimestamp` still 10:40:00 UTC, NRestarts 0).
- Checks: `/portal` 200 with `ct=country-tag-1` ×2; served portal.js has `country-tag` and 0 `row-region`; `/api/u/auth/me` 401 without a cookie; `/api/stats` 200 on loopback; `/api/system-health?fresh=1` integrity_ok True; Tailscale `/portal` 200 from the Mac.
- Cleanup: fixture server :8795 stopped; fixture debris trashed (`data/portal_catalog_snap/r991901-*`, `r42-*`, `data/jd_work_mode_cache.json`).

## Addendum
