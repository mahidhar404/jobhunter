# JD highlight colors follow skill and tag chips

- **question** — Can each JD highlight use the chip color already linked to that skill or tag, instead of one orange for every mark?
- **success** — distinct `jd-hl-*` classes on the fixture JD from 0 to at least 6 (languages, frameworks, cloud, data, soft/other, salary)
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No new skill lexicon rows. Do not edit `skills_extract.js`, `app.js`, or `portal.js` while those claims are open. Keyword mark strings stay exact when the skill extractor is not loaded.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-03T05:43-05:00` **open** `cursor:grok47` node `measure-mono-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T05:43-05:00` **closed** `cursor:grok47` node `measure-mono-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T05:43-05:00` **open** `cursor:grok47` node `chip-colors-2026-12-03-cursor-grok47` parent `measure-mono-2026-12-03-cursor-grok47` files: `dashboard/static/jd_format.js`, `dashboard/test_jd_highlight_colors.js`, `dashboard/static/index.html`, `dashboard/static/portal.html`
- `2026-12-03T05:48-05:00` **closed** `cursor:grok47` node `chip-colors-2026-12-03-cursor-grok47` evidence `pass`

## measure-mono-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Count JD highlight colors before any recolor.
- **hypothesis** — If the current highlighter runs on a fixture with one skill from each chip category plus salary, YOE, mode, and visa, then every mark is `jd-prune-hit` and skill names are unmarked.
- **metric** — distinct `jd-hl-*` classes, count; baseline this node; target record the count; guardrail read-only
- **change** — none
- **evidence** — pass. 0 `jd-hl-*` classes; 6 `jd-prune-hit` marks
- **results** — `attempts/jd-highlight-tag-colors/measure-mono-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/jd-highlight-tag-colors/measure-mono-2026-12-03-cursor-grok47.md`

## chip-colors-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/jd_format.js`, `dashboard/test_jd_highlight_colors.js`, `dashboard/static/index.html`, `dashboard/static/portal.html`
- **parent** — measure-mono-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Paint each JD highlight with the chip color already linked to that term.
- **hypothesis** — If skill labels from `extractSkillGroups` use that category’s chip colors, and existing salary, YOE, mode, visa, clearance, and location marks use their chip colors, with other marks neutral, then fixture `jd-hl-*` classes move from 0 to at least 6 without a new lexicon row and without changing keyword mark strings when `skills_extract.js` is not loaded.
- **metric** — distinct `jd-hl-*` classes, count; baseline 0; target at least 6 including languages, frameworks, cloud, data, soft/other, and salary; guardrail exact Remote and 5 years marks without the extractor
- **change** — chip-colored marks in `jd_format.js`; cache query `jd-hl-1`
- **evidence** — pass. 0 → 12 `jd-hl-*` classes on the fixture
- **results** — `attempts/jd-highlight-tag-colors/chip-colors-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/jd-highlight-tag-colors/chip-colors-2026-12-03-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — 12 distinct `jd-hl-*` classes (target at least 6)
