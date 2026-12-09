# JD section headings

- **question** — Can plain JD section labels become real side headings, including when glued to the next sentence, without inventing titles or disturbing clean HTML?
- **success** — heading recall on labeled fixtures from the pre-change misses (glued Qualifications, Compensation, Location, EEO, EOE, Must have) to at least 0.90, with negative-set precision at least 0.95 and list retention holding
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. Invent no section title. Do not promote mid-sentence words. Ambiguous labels stay body text. EEO wording stays whole. Structured Current is not flattened. Super original stays raw. No skill-column selectors.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-04T06:05-05:00` **open** `cursor:grok47` node `verify-pi-lazy-2026-12-04-cursor-grok47` parent `prose-wall-headings-2026-12-03-cursor-grok47` files: `none`
- `2026-12-04T06:08-05:00` **closed** `cursor:grok47` node `verify-pi-lazy-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-03T06:40-05:00` **open** `cursor:grok47` node `measure-labels-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T06:42-05:00` **closed** `cursor:grok47` node `measure-labels-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T06:42-05:00` **open** `cursor:grok47` node `promote-labels-2026-12-03-cursor-grok47` parent `measure-labels-2026-12-03-cursor-grok47` files: `dashboard/static/jd_format.js`, `dashboard/static/omnidex-shell.css`, `dashboard/static/index.html`, `dashboard/static/portal.html`, `dashboard/test_jd_format.py`, `dashboard/test_jd_section_headings.py`
- `2026-12-03T06:55-05:00` **closed** `cursor:grok47` node `promote-labels-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T19:40-05:00` **open** `cursor:grok47` node `measure-prose-wall-2026-12-03-cursor-grok47` parent `promote-labels-2026-12-03-cursor-grok47` files: `none`
- `2026-12-03T19:41-05:00` **closed** `cursor:grok47` node `measure-prose-wall-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T19:42-05:00` **open** `cursor:grok47` node `prose-wall-headings-2026-12-03-cursor-grok47` parent `measure-prose-wall-2026-12-03-cursor-grok47` files: `dashboard/static/jd_format.js`, `dashboard/test_jd_prose_wall.py`, `dashboard/test_jd_defect_scrub.py`
- `2026-12-03T19:46-05:00` **closed** `cursor:grok47` node `prose-wall-headings-2026-12-03-cursor-grok47` evidence `pass`

## verify-pi-lazy-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — prose-wall-headings-2026-12-03-cursor-grok47
- **type** — measure
- **intent** — Confirm on Pi that prose-wall Champion headings/lists still ship, Current does not degrade, and blaze-1 lazy `jd_format` only formats on Champion click or Current detail render need.
- **hypothesis** — If no product code changes, Pi-served `jd_format.js` still contains `jd-prose-wall-1`, Parallel Bio Champion yields ≥4 headings and ≥3 list items, Current holds, and list load does not format every JD.
- **metric** — Parallel Bio Champion headings + list items on Pi-served script; lazy format call sites; baseline this node; target Champion ≥4 heads ≥3 li, Current non-degrade, no list-wide format
- **change** — none
- **evidence** — pass. Pi/Tailscale sha256 matches Mac; Parallel Bio Champion 5 heads / 11 li; Current 1/0; blaze-1 lazy gates held; no deploy.
- **results** — `attempts/jd-section-headings/verify-pi-lazy-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/jd-section-headings/verify-pi-lazy-2026-12-04-cursor-grok47.md`

## measure-labels-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Record which section labels `formatJdHtml` already promotes, and which false friends it already leaves alone.
- **hypothesis** — If no product code changes, glued `QualificationsWe` emits 0 headings, and the probed false-friend sentences emit 0 headings.
- **metric** — headings on the glued fixture, count; baseline this node; target a recorded baseline; guardrail no product edit
- **change** — none
- **evidence** — pass. Glued Qualifications headings 0. False-friend probe headings 0. Own-line About us and Equal Opportunity Employer already promote.
- **results** — `attempts/jd-section-headings/measure-labels-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/jd-section-headings/measure-labels-2026-12-03-cursor-grok47.md`

## promote-labels-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/jd_format.js`, `dashboard/static/omnidex-shell.css`, `dashboard/static/index.html`, `dashboard/static/portal.html`, `dashboard/test_jd_format.py`, `dashboard/test_jd_section_headings.py`
- **parent** — measure-labels-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Promote known section labels in `formatJdHtml`, including glued CamelCase, and style them as side headings.
- **hypothesis** — If case-folded labels split only at a line edge, a colon, or CamelCase glue, and short labels ignore mid-sentence spaces, then labeled-fixture recall moves from the baseline misses to at least 0.90 and negative-set precision stays at least 0.95, with list counts held and structured HTML untouched.
- **metric** — negative-set precision, ratio; baseline 1.0 on the probed false friends; target at least 0.95; guardrail recall at least 0.90, list retention, invented headings 0, structured Current list and heading counts held
- **change** — known-label breaks in `formatJdHtml`, `h2.jd-section` side-heading CSS, text-node-only entity decode on Champion
- **evidence** — pass. Negative precision 1.0 on 24 fixtures. Recall 1.0 on 28 labeled snippets. Pi sample invented span 0. Structured HTML lists held.
- **results** — `attempts/jd-section-headings/promote-labels-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/jd-section-headings/promote-labels-2026-12-03-cursor-grok47.md`

## prose-wall-headings-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/jd_format.js`, `dashboard/test_jd_prose_wall.py`, `dashboard/test_jd_defect_scrub.py`, `dashboard/test_jd_view.py`
- **parent** — measure-prose-wall-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Champion styles grounded section labels and colon-led fragments on prose walls, including labels it has not seen before.
- **hypothesis** — If Champion, only when Current has no lists, promotes a paragraph whose whole text is a known section label or a short sentence-case label with no full stop that introduces a sentence, a colon, or a run of list-like lines, and groups those lines into a list, then the flattened Parallel Bio fixture’s headings move from 1 to at least 4 and its list items from 0 to at least 3, with 0 false headings on the negative sentences, invented span 0, and the Anduril-style list staying at least 3.
- **metric** — grounded headings on the flattened Parallel Bio fixture, count; baseline 1; target at least 4 and at least 3 list items; guardrail negative-sentence headings 0, invented span 0, Anduril-style list items at least 3
- **change** — prose-wall promotion in `selectJdChampion` only; setext underlines of existing headings are not restored; unchanged bodies use the clean note
- **evidence** — pass. Flattened Parallel Bio headings 1 → 5, list items 0 → 11. Sample false headings 0, invented new words 0, HTML lists 12/12 kept.
- **results** — `attempts/jd-section-headings/prose-wall-headings-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/jd-section-headings/prose-wall-headings-2026-12-03-cursor-grok47.md`

## measure-prose-wall-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — promote-labels-2026-12-03-cursor-grok47
- **type** — measure
- **intent** — Record whether Champion styles the section labels in a Parallel Bio-like prose wall.
- **hypothesis** — If no product code changes, Champion on the flattened Parallel Bio description leaves the section labels as paragraphs.
- **metric** — grounded headings Champion emits on the flattened Parallel Bio text, count; baseline this node; target a recorded count; guardrail no product edit
- **change** — none
- **evidence** — pass. Headings 1, list items 0, note unchanged Current.
- **results** — `attempts/jd-section-headings/measure-prose-wall-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/jd-section-headings/measure-prose-wall-2026-12-03-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — negative precision 1.0, recall 1.0, deployed
- 2026-12-03 — done — prose-wall headings 1 → 5 on the flattened Parallel Bio fixture, false headings 0, HTML lists kept — deployed `jd_format.js`
- 2026-12-04 — done — Pi verify pass — cache `?v=jd-links-1` sha256 `9fd31f4a…afbfb1` matches Mac; Parallel Bio Champion 5/11; Current non-degrade; blaze-1 lazy; no fix/redeploy
