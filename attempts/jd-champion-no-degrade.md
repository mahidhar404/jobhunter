# Champion must not degrade Current

- **question** — Can Champion keep the lists and headings Current already shows when those come from a faithful HTML sidecar, instead of reformatting the plain wall?
- **success** — Anduril-style fixture champion list items from 0 (below Current's 3) to at least 3, with headings not below Current, while the plain entity fixture still matches chain-decode-rules
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. Champion stays on-demand. Current stays the default render. Super original stays raw stored text. No catalog batch. No edit to open prune or meta-tag claim paths except the champion functions in `jd_format.js`, which this task was assigned. No secrets or real applicant PII. No whole-dashboard rsync.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

Live check, counts only, job `andurilindustries-radar-research-scientist`: HTML sidecar 31 `li`, 11 headings, 44 `p`, 6 `ul`. Plain `jd_full.txt` has 0 bullet lines and a longest line of 726. Normalized plain and HTML are the same length, char 5-gram recall 1.0 both ways, invented span 0. Current is the HTML sidecar. Champion today is chain-decode-rules on the plain text.

`attempts/meta-tag-unique-colors.md` node `unify-skill-split-meta-2026-12-03-cursor-grok47` is open on `jd_format.js` for highlight CSS. This task edits the champion functions only.

## Claims

- `2026-12-03T06:20-05:00` **open** `cursor:grok47/nd` node `measure-anduril-2026-12-03-cursor-grok47-nd` parent `none` files: `none`
- `2026-12-03T06:21-05:00` **closed** `cursor:grok47/nd` node `measure-anduril-2026-12-03-cursor-grok47-nd` evidence `pass`
- `2026-12-03T06:21-05:00` **open** `cursor:grok47/nd` node `no-degrade-2026-12-03-cursor-grok47-nd` parent `measure-anduril-2026-12-03-cursor-grok47-nd` files: `dashboard/static/jd_format.js`, `dashboard/test_jd_view.py`
- `2026-12-03T06:28-05:00` **closed** `cursor:grok47/nd` node `no-degrade-2026-12-03-cursor-grok47-nd` evidence `pass`

## measure-anduril-2026-12-03-cursor-grok47-nd

- **status** — closed
- **owner** — cursor:grok47/nd
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Record whether Current is fed the HTML sidecar and Champion is fed the plain wall on the Anduril Radar Research Scientist job.
- **hypothesis** — If no product code changes, the discovered Anduril job's HTML sidecar has more list items than the plain text, and chain-decode-rules on an Anduril-style plain wall emits fewer list items than `renderStoredJdHtml` on the matching HTML.
- **metric** — list items in the champion body, count; baseline unknown; target a recorded baseline; guardrail no product edit
- **change** — none
- **evidence** — pass. Live HTML 31 `li` vs plain 0 bullets. Fixture champion `li` 0 vs Current 3.
- **results** — `attempts/jd-champion-no-degrade/measure-anduril-2026-12-03-cursor-grok47-nd.md` section Results
- **documents** — `attempts/jd-champion-no-degrade/measure-anduril-2026-12-03-cursor-grok47-nd.md`

## no-degrade-2026-12-03-cursor-grok47-nd

- **status** — closed
- **owner** — cursor:grok47/nd
- **files** — `dashboard/static/jd_format.js`, `dashboard/test_jd_view.py`
- **parent** — measure-anduril-2026-12-03-cursor-grok47-nd
- **type** — change
- **intent** — Keep Champion on Current when Current already has lists, headings, or paragraph spacing, and rebuild from plain text only when Current is a wall.
- **hypothesis** — If structured Current is patched in place (entity decode and dash or equals lines only) and chain-decode-rules runs only when Current has no lists, no headings, and fewer than two blocks, then the Anduril-style fixture champion list items move from 0 to at least 3 and headings stay at least 1, while a one-paragraph wall still equals the plain chain and `formatJdHtml` does not call the champion.
- **metric** — champion `li` on the Anduril-style fixture, count; baseline 0 vs Current 3; target at least 3 and headings at least 1; guardrail plain-fixture chain unchanged, `formatJdHtml` does not call the champion, Current remains the default mode
- **change** — `selectJdChampion` patches Current unless it is a wall; the view uses that choice; the non-degrade gate still replaces a worse body with Current
- **evidence** — pass. Fixture champion `li` 0 → 3, headings stayed at least 1. Guardrail held.
- **results** — `attempts/jd-champion-no-degrade/no-degrade-2026-12-03-cursor-grok47-nd.md` section Results
- **documents** — `attempts/jd-champion-no-degrade/no-degrade-2026-12-03-cursor-grok47-nd.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — Anduril-style champion `li` 3, headings kept, wall still uses the plain chain
