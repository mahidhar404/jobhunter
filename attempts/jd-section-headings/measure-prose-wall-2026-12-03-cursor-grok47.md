# measure-prose-wall-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — promote-labels-2026-12-03-cursor-grok47
- **type** — measure
- **files** — none
- **since** — 2026-12-03T19:40-05:00

## Intent

Record whether Champion styles the section labels in a Parallel Bio-like prose wall.

## Hypothesis

If no product code changes, Champion on the flattened Parallel Bio description leaves the section labels as paragraphs.

Belief this fork changes (forks only): n/a — measure.

## Metric

- **name** — grounded headings Champion emits on the flattened Parallel Bio text
- **baseline** — this node is the baseline
- **target** — a recorded count
- **guardrail** — no product edit
- **repeat** — `selectJdChampion` on `resumes/parallel-bio-founding-computational-immunologist-human-data-for-ai-3/jd_full.txt` after `formatJdHtml`

## Change

none

## Evidence

Verdict: pass. Headings 1, list items 0, note `Champion = Current (no upgrade)`. Guardrail: held.

## Results (immutable)

Pi read-only, 2026-12-03. The portal row posted as Dec 2 and updated about 12 minutes before the Paper screenshot is `parallel-bio-founding-computational-immunologist-human-data-for-ai-3` (`jd_full.txt` 6091 bytes, no `jd_html.txt`). The older copy `…-human-data-for-ai` is CommonMark (`**The role**` plus setext dashes) and already renders 7 headings and 24 list items. Champion on that copy only appends one setext underline (`-------------------------------------------------`) and says “display repair”.

Flattened text, `formatJdHtml` then `selectJdChampion`: headings 1 (`Who you are`), list items 0, paragraphs 64, HTML equal to Current, note `Champion = Current (no upgrade)`. Own lines `The role`, `Whom it's for`, `What you'll own`, and `Bonus points` stay paragraphs. The three lines after `failure rate:` stay paragraphs. No words were invented. This is the wall in the screenshot.

## Addendum
