# measure-anduril-2026-12-03-cursor-grok47-nd

- **owner** — cursor:grok47/nd
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T06:20-05:00

## Intent

Record whether Current is fed the HTML sidecar and Champion is fed the plain wall on the Anduril Radar Research Scientist job.

## Hypothesis

If no product code changes, the discovered Anduril job's HTML sidecar has more list items than the plain text, and chain-decode-rules on an Anduril-style plain wall emits fewer list items than `renderStoredJdHtml` on the matching HTML.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — list items in the champion body
- **baseline** — this node is the baseline
- **target** — record Current's list count and the plain-chain list count
- **guardrail** — no product edit
- **repeat** — Pi read-only counts for `andurilindustries-radar-research-scientist`; `node` require `dashboard/static/jd_format.js` on the fixture in Results

## Change

none

## Evidence

Verdict: pass. Live HTML `li` 31 vs plain bullets 0. Fixture champion `li` 0 vs Current 3 (target was a recorded baseline). Guardrail: held.

## Results (immutable)

Pi read-only, `jobs.db` plus `resumes/<id>/jd_html.txt` and `jd_full.txt`, 2026-12-03. No description text stored here.

Discovered job `andurilindustries-radar-research-scientist` (company `andurilindustries`, title Radar Research Scientist): HTML sidecar 11866 bytes, 31 `li`, 11 `h1–h4`, 44 `p`, 6 `ul`. Plain `jd_full.txt` 10912 bytes, 62 non-empty lines, 0 bullet lines, longest line 726. Normalized texts are both 10912 characters. Char 5-gram recall of plain in HTML is 1.0 and of HTML in plain is 1.0. Longest invented span is 0 either way. Length ratio 1.0.

A second row, `anduril-industries-radar-research-scientist`, is `deleted`, has plain text only, and has no `jd_html.txt`.

Current's portal path is `renderStoredJdHtml(description_html)` when that sidecar has a structural tag (`dashboard/static/portal.js` `jdHtmlText`). Champion's view path is `formatJdChampionHtml` on `/description/raw` plain text (`jd_format.js` `bodyFor`).

Local fixture before the change, `node` require of `dashboard/static/jd_format.js`: HTML with 3 `li` and 1 `h3`, plain lines and no bullet markers. `renderStoredJdHtml` → `li` 3, headings 1. `formatJdChampionHtml(plain)` → `li` 0, headings 1.

## Addendum
