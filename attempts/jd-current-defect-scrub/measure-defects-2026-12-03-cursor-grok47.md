# measure-defects-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T07:06-05:00

## Intent

Count display-defect classes on the Current path for a stratified sample of at least 100 jobs.

## Hypothesis

If no product code changes, a read-only stratified sample of at least 100 Current descriptions still contains jobs whose visible text matches at least one display-defect class.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — jobs with at least one counted defect class
- **baseline** — this node is the baseline
- **target** — a recorded baseline
- **guardrail** — no product edit
- **repeat** — `ssh -i ~/.ssh/jobhunter_pi yoges@100.126.51.72` read-only sample of staging `jobs` plus `resumes/<id>/jd_html.txt` or `jd_full.txt`, Current visible text only

## Change

none

## Evidence

Verdict: pass. 76 of 160 scored Current descriptions had a core display defect (target was a recorded baseline). Guardrail: held. No product edit.

## Results (immutable)

Read-only Pi, 2026-12-03, `jobs` plus `resumes/<id>/jd_html.txt` or `jd_full.txt`. Catalog rows with a description file: 44071 across 25 sources. Stratified sample seed 20261203: 160 scored. Current path: plain 145, HTML sidecar 15. Core defect jobs: 76. Clean HTML with at least 3 list items and no core defect: 1.

Core means a counted class other than markdown bold, markdown rule lines, a single blank line, 4-space runs, and repeated punctuation. Those five are either already rendered by `formatJdHtml` or style.

Ranked classes (jobs / hits):

- stranded punctuation on its own line, plain, 47 / 142. Of the raw-line histogram on the same sample: `.` 124, `—` 30, `:` 7, `,` 4. Periods sit after short headings, emails, and URLs (`Explore Our Benefits` / `.`). Em dashes sit between salary figures (`$165,000` / `—` / `$218,000 USD`). Colons sit under headings (`WHAT YOU WILL DO` / `:`). Commas sit between short social names (`Facebook` / `,` / `Instagram`).
- HTML blank lines: `blank_2` 14/15 HTML, `blank_3plus` 13/15, empty `<p>` 13/15. Snippets are `<p> </p>` and NBSP paragraphs between a list and a heading.
- NBSP character, HTML, 12/15.
- mojibake marker `Â Ã â ð`, plain, 5/107 hits, same 5 jobs as lone `Â` and C1 controls. Travoom remoteok plain: `todayâ\u0080\u0099s` (UTF-8 read as Latin-1, not the euro/trademark form) and `Company DescriptionÂ`. Trigrams: `Â`, `â\u0080\u0099`, `â\u0080\u0093`, `â\u0080\u0094`, `â\u0080\u009c`.
- visible entities, HTML, 3 (`Data &amp; Operations` would show as `&amp;` after the second escape).
- markdown ATX headings `### **ABOUT THE TEAM**`, plain, 4.
- zero-width on its own line, plain, 2 (`U+200D`, `U+200B`).
- URL `%20` inside an image path, 2. Pipe characters in title lines, 4, not tables. Glued `ResponsibilitiesWork`, 1. `...` ellipsis, 1.

Rare codepoints left alone: `₹` U+20B9 (4), `→` (2), emoji (1 each), `§`, `¢`, `¯`. Soft hyphen, RTL marks, tag leakage, replacement char, CR, and double-mojibake: 0 in this sample.

Travoom ids: `travoom-principal-ai-architect-oleole`, `travoom-principal-ai-translation-architect-200-languages-rust`. Both plain Current, both mojibake plus `Â`.

## Addendum
