# header-case-2026-12-01-grok

- **owner** — cursor:jd-qa
- **status** — blocked
- **parent** — qa-live-2026-12-01-grok
- **type** — change
- **files** — `dashboard/static/jd_format.js`, `dashboard/test_jd_format.py`
- **since** — 2026-12-01T16:45-05:00

## Intent

Promote allow-listed headings when the stored line differs in case or contains an ASCII apostrophe.

## Hypothesis

If strong-header matching is case-insensitive and apostrophes are compared after the same escape the renderer already applied, then own-line prose header misses move from 151/539 to under 30/539, fixture tests stay 3/3, and the 10-snippet XSS check stays clean.

Belief this fork changes (forks only): misses are not “headers only work when the line is first”; the scan is case-sensitive and runs on already-escaped text, so `About the role` and `What You'll Do` never match.

## Metric

- **name** — own-line prose allow-listed headers missed
- **baseline** — 151/539 (this node’s parent measure)
- **target** — under 30/539, fixture file still green, 10 live snippets still XSS-safe
- **guardrail** — no jobs.db write, no raw script/img/anchor, numbered-list behavior unchanged
- **repeat** — `dashboard/test_jd_format.py`; read-only recount of own-line headers via `formatJdHtml`

## Change

none

## Evidence

Verdict: blocked. Metric stayed 151/539 (no edit). Guardrail: held.

`cursor:jd-structure` claim `website-structure-2026-12-01-grok` (16:39) already lists `dashboard/static/jd_format.js` and `dashboard/test_jd_format.py`. Those paths were not edited.

## Results (immutable)

No code change. Parent measure stands: 10 snippets 8 pass / 2 weak / 0 fail; own-line prose header misses 151/539; numbered lines 4/6 left as one paragraph. Fix not applied because the formatter file is on another open claim.

## Addendum
