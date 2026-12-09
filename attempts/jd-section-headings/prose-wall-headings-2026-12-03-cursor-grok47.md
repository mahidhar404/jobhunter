# prose-wall-headings-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-prose-wall-2026-12-03-cursor-grok47
- **type** — change
- **files** — dashboard/static/jd_format.js, dashboard/test_jd_prose_wall.py, dashboard/test_jd_defect_scrub.py, dashboard/test_jd_view.py
- **since** — 2026-12-03T19:42-05:00

## Intent

Champion styles grounded section labels and colon-led fragments on prose walls, including labels it has not seen before.

## Hypothesis

If Champion, only when Current has no lists, promotes a paragraph whose whole text is a known section label or a short sentence-case label with no full stop that introduces a sentence, a colon, or a run of list-like lines, and groups those lines into a list, then the flattened Parallel Bio fixture’s headings move from 1 to at least 4 and its list items from 0 to at least 3, with 0 false headings on the negative sentences, invented span 0, and the Anduril-style list staying at least 3.

Belief this fork changes (forks only): multi-paragraph prose with no lists is still a wall even when one known label already became a heading. The default formatter stays as it is.

## Metric

- **name** — grounded headings on the flattened Parallel Bio fixture
- **baseline** — 1
- **target** — at least 4, and at least 3 list items
- **guardrail** — negative-sentence headings 0, invented span 0, Anduril-style list items at least 3, `formatJdHtml` does not call Champion
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_jd_prose_wall.py dashboard/test_jd_view.py dashboard/test_jd_section_headings.py dashboard/test_jd_defect_scrub.py -q --tb=line`

## Change

Champion, only when Current has no lists, promotes a whole paragraph that is a known section label or a 2–4 word sentence-case label with no full stop, when that line introduces a sentence, a colon, or at least two list-like lines. Colon-led fragments become a list. Setext underlines of lines that are already headings are not pasted back as paragraphs. An unchanged body says “No safe cleanup — text already clean”.

## Evidence

Verdict: pass. Flattened Parallel Bio headings 1 → 5, list items 0 → 11. Guardrail: held.

## Results (immutable)

Inspiration, not copied code: Mozilla Readability keeps existing headings and does not invent them. CommonMark setext (spec 4.3) treats `---` under a line as the heading marker, not as text. JD section splitters (short line, no full stop, at most a handful of words, or a colon) and amazon-science JobStructHTML take section names from the source text.

`.venv/bin/python3 -m pytest dashboard/test_jd_prose_wall.py dashboard/test_jd_view.py dashboard/test_jd_section_headings.py dashboard/test_jd_defect_scrub.py dashboard/test_jd_format.py -q --tb=line` → 23 passed.

Flattened Parallel Bio (`parallel-bio-founding-computational-immunologist-human-data-for-ai-3`): Current headings 1 (`Who you are`), list items 0. Champion headings 5: `The role`, `Whom it's for`, `What you'll own`, `Who you are`, `Bonus points`. List items 11, including the three lines after `failure rate:`. Note: `Champion — section labels and lists from this description.` The markdown copy of the same posting already had 7 headings and 24 list items; Champion HTML is unchanged and the note is `No safe cleanup — text already clean`.

Pi sample, seed 3, 40 plain `jd_full.txt` files plus 12 `jd_html.txt` files. New headings on the plain set: 13, all substrings of the source, none a sentence of 8 or more words. New words in Champion that were not in the source or in Current: 0. HTML-list jobs whose list count dropped: 0 of 12.

Deployed `dashboard/static/jd_format.js` only. sha256 `9fd31f4a7917d3c2b95803b9c4129334648c0947dbb2d5c05f30e2b3baafbfb1` matches Mac, Pi disk, and `GET /jd_format.js?v=jd-links-1` (200, `Cache-Control: public, max-age=0, must-revalidate`, body contains `jd-prose-wall-1`). Query string stays `jd-links-1` because `portal.html` and `index.html` are on other claims. No service restart.

## Addendum
