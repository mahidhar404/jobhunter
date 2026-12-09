# Posted tag dedupe

- **question** — Can the job detail stop showing a second Posted-date chip when the meta line already shows that date?
- **success** — standalone Posted chip source emit from 1 to 0, with the meta line still including Posted
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (this task does not fill). Keep salary, region, and Unresolved URL chips. Do not edit `skills_extract.js`. Do not remove the date from the meta line.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-03T04:41-05:00` **open** `cursor:grok47` node `drop-posted-chip-2026-12-03-cursor-grok47` parent `none` files: `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_posted_tag_dedupe.js`
- `2026-12-03T04:44-05:00` **closed** `cursor:grok47` node `drop-posted-chip-2026-12-03-cursor-grok47` evidence `pass`

## drop-posted-chip-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_posted_tag_dedupe.js`
- **parent** — none
- **type** — change
- **intent** — Stop the portal job detail from showing a standalone Posted-date chip when the meta line already shows that date.
- **hypothesis** — If `detailBadges` stops pushing the `posted` tag while `renderDetail` still pushes `Posted ` into the meta line, then the source emit of `pushTag(tags, "posted"` moves from 1 to 0 and the meta line still includes Posted, without removing salary, region, or Unresolved URL chips.
- **metric** — Posted chip source emits; baseline 1; target 0 with meta Posted still present; guardrail salary, region, Unresolved URL stay
- **change** — `detailBadges` no longer pushes a Posted chip. Meta line still pushes `Posted `. Portal script query gained `posted=no-dup-1`. Personal `app.js` already had no Posted chip.
- **evidence** — pass. chip emit 1 → 0; meta `Posted ` push still 1. Salary, region, and Unresolved URL pushes remain. `node dashboard/test_posted_tag_dedupe.js` ok. Prod `/portal` serves `posted=no-dup-1`. Served `portal.js` chip count 0. sha256 `c607ea1ba2c0478461c92d5a92129d5d4062dddd9df65f741169b8d4c55ac8a7` matches Mac and Pi.
- **results** — `attempts/posted-tag-dedupe/drop-posted-chip-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/posted-tag-dedupe/drop-posted-chip-2026-12-03-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — Posted chip emit 0, meta line still includes Posted
