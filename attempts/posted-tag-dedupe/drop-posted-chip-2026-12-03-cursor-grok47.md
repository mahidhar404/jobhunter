# drop-posted-chip-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/portal.js, dashboard/static/portal.html, dashboard/test_posted_tag_dedupe.js
- **since** — 2026-12-03T04:41-05:00

## Intent

Stop the portal job detail from showing a standalone Posted-date chip when the meta line already shows that date.

## Hypothesis

If `detailBadges` stops pushing the `posted` tag while `renderDetail` still pushes `Posted ` into the meta line, then the source emit of `pushTag(tags, "posted"` moves from 1 to 0 and the meta line still includes Posted, without removing salary, region, or Unresolved URL chips.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — source emits of the standalone Posted tag chip, plus meta-line Posted still present
- **baseline** — `pushTag(tags, "posted"` count in `detailBadges` is 1; meta line also pushes `Posted `
- **target** — chip emit 0; meta `Posted ` push remains 1; salary, region, and Unresolved URL pushes remain
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (this task does not fill). Do not edit `skills_extract.js`. Do not remove the date from the meta line. Salary, US/region, and Unresolved URL chips stay.
- **repeat** — `node dashboard/test_posted_tag_dedupe.js` and `node --check dashboard/static/portal.js`

## Change

`detailBadges` in `dashboard/static/portal.js` no longer pushes a `posted` tag. `renderDetail` still adds `Posted ` to the meta line. Salary, region, and Unresolved URL chips are unchanged. `portal.html` appends `posted=no-dup-1` on the `portal.js` query. Personal OmniDex `dossierOpenTagsHtml` already omitted the chip; `idMetaHtml` still renders `meta-posted`. `skills_extract.js` was not edited.

## Evidence

pass. Posted chip source emit 1 → 0. Meta-line `Posted ` push stays 1. Guardrail: held.

## Results (immutable)

`node dashboard/test_posted_tag_dedupe.js` → `posted tag dedupe: chip emit 0, meta Posted kept` (exit 0). `node --check dashboard/static/portal.js` exit 0.

Baseline before the edit: `detailBadges` contained `pushTag(tags, "posted", "Posted " + formatShortDate(job.date_posted), "Date posted")` and `renderDetail` contained `metaParts.push("Posted " + ...)`.

After: `pushTag(tags, "posted"` count in `portal.js` is 0. `metaParts.push("Posted "` remains. `pushTag(tags, "salary"`, `pushTag(tags, "region"`, and `pushTag(tags, "unresolved-url", "Unresolved URL"` remain.

Deploy: SSH `yoges@100.126.51.72` succeeded. Copied only `dashboard/static/portal.js` to `/home/yoges/job-hunter-staging/dashboard/static/portal.js`. sha256 `c607ea1ba2c0478461c92d5a92129d5d4062dddd9df65f741169b8d4c55ac8a7` matches Mac and Pi. Pi `portal.html` query gained `posted=no-dup-1` on the `portal.js` script tag only. Loopback `GET /portal.js?v=portal-skills-1&posted=no-dup-1` chip count 0. Public `GET /portal` includes `posted=no-dup-1`. Pi `app.js` has no Posted chip emit. `skills_extract.js` not copied (sha prefix `4cc61ce326cc8f18`). No service restart.

## Addendum

`attempts/portal-parity.md` node `thorough-fix-2026-12-01-grok` (owner `cursor:portal-parity`) is still **open** and lists `portal.js` and `portal.html`. Its change field is still pending. File mtime on `portal.js` is 2026-12-01 18:47, and later closed siblings on that graph already edited the same file. This node changes only the Posted chip emit and the `portal.js` cache query. It does not edit `skills_extract.js`.
