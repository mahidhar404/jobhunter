# amazon-wall-2026-12-02-grok

- **owner** — cursor:jd-amazon
- **status** — closed
- **parent** — ashby-slug-encode-2026-12-01-grok
- **type** — change
- **files** — dashboard/static/jd_format.js, dashboard/test_jd_format.py, dashboard/static/index.html, dashboard/static/portal.html
- **since** — 2026-12-02T11:08-05:00

## Intent

Render the Amazon Buyer Abuse plain-text description as headings, paragraphs, and lists.

## Hypothesis

If zero-blank-line prose is split on Amazon section labels, sentence boundaries, and mid-line dash or bullet runs, then the adzuna Buyer Abuse description moves from p=4, h4=0, li=16 to p>=8, h4>=3, li>=16, and the shortened wall fixture gains those section headings, without script tags or a jobs.db write.

Belief this fork changes (forks only): n/a — root of this branch. Parent closed on Ashby URL encoding; this branch is the plain-text wall.

## Metric

- **name** — structure tags on the Pi adzuna Buyer Abuse `jd_full.txt` (`amazon-applied-scientist-l5-buyer-abuse-prevention-machine-learning-2`)
- **baseline** — p=4, h4=0, li=16 (one `jd-heading`: About the team). LinkedIn twin p=5, h4=0, li=1. Both files have 0 blank lines.
- **target** — p>=8, h4>=3, li>=16, and the anonymized fixture emits Key job responsibilities, A day in the life, About the team, Basic Qualifications, Preferred Qualifications, and We are open to hiring candidates
- **guardrail** — existing formatter tests stay green; no raw script, img, or event-handler tags; jobs.db not written
- **repeat** — `node` require `dashboard/static/jd_format.js` `formatJdHtml` on that `jd_full.txt`; `.venv/bin/python3 -m pytest dashboard/test_jd_format.py -q --tb=line`

## Change

Case-insensitive breaks before Amazon section labels (`Key job responsibilities`, `A day in the life`, `About the team`, `Basic Qualifications`, `Preferred Qualifications`, `We are open to hiring candidates`), including when the next character is " - " or a lowercase word. Lines of 240+ characters split on sentence boundaries. Two or more mid-line " - " items (each at least 20 characters and containing a word) become a list. Each prose line is its own paragraph. Headings are `h4`.

## Evidence

pass. p=4 → 29, h4=0 → 3, li=16 → 16 (target p>=8, h4>=3, li>=16). Guardrail: held. pytest 8 passed. No script tags. jobs.db not written.

## Results (immutable)

Portal job id `amazon-applied-scientist-l5-buyer-abuse-prevention-machine-learning-2` (sources adzuna+linkedin). Read-only Pi `resumes/<id>/jd_full.txt`, 5795 chars, 29 newlines, 0 blank lines.

Before `formatJdHtml`: p=4, h4=0, li=16, one `div.jd-heading` ("About the team").

After: p=29, h4=3, li=16, ul=2. Headings: Key job responsibilities, A day in the life, About the team. Salary line stayed one paragraph. No `<script>`.

LinkedIn twin (not the portal card): p=5, h4=0, li=1 → p=50, h4=5, li=1. Extra headings Basic Qualifications and Preferred Qualifications are in that file only.

`.venv/bin/python3 -m pytest dashboard/test_jd_format.py -q --tb=line` → 8 passed.

Deploy: rsync `dashboard/static/jd_format.js` only. Pi `portal.html` and `index.html` script query `jd-format-2` → `jd-format-3` (one occurrence each). No restart. `GET https://orangepizero3w.tail393012.ts.net/jd_format.js?v=jd-format-3` 24239 bytes, contains `insertAmazonBreaks` and `<h4 class="jd-heading">`. `GET /portal` contains `jd_format.js?v=jd-format-3`.

## Addendum
