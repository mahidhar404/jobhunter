# Skills column align

- **question** — Can every skill category row start its chips on one vertical line, including when the label is `Frameworks/Libraries`?
- **success** — first-chip offset spread from 13.42px at 480px and 121.00px at 280px to 0px at both widths, on OmniDex and the portal
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. Do not change skill colors, extract logic, or JD highlights. Chip gap stays 4px. Only alignment selectors.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-03T06:32-05:00` **open** `cursor:grok47` node `measure-label-width-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T06:33-05:00` **closed** `cursor:grok47` node `measure-label-width-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T06:33-05:00` **open** `cursor:grok47` node `column-grid-2026-12-03-cursor-grok47` parent `measure-label-width-2026-12-03-cursor-grok47` files: `dashboard/static/omnidex-shell.css`, `dashboard/static/index.html`, `dashboard/static/portal.html`, `dashboard/test_skills_extract.js`
- `2026-12-03T06:35-05:00` **closed** `cursor:grok47` node `column-grid-2026-12-03-cursor-grok47` evidence `pass`

## measure-label-width-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Record where the first skill chip starts on each category row before any layout edit.
- **hypothesis** — If the current `.skill-cat-label` flex basis of `11.5em` is laid out at the label’s 10px mono font, `Frameworks/Libraries` is wider than that basis and its chips start further right than the other categories.
- **metric** — first-chip offset spread, px; baseline this node; target record the spread at 480px and 280px; guardrail no product edit
- **change** — none
- **evidence** — pass. Spread 13.42px at 480px; 121.00px at 280px.
- **results** — `attempts/skills-column-align/measure-label-width-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/skills-column-align/measure-label-width-2026-12-03-cursor-grok47.md`

## column-grid-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/omnidex-shell.css`, `dashboard/static/index.html`, `dashboard/static/portal.html`, `dashboard/test_skills_extract.js`
- **parent** — measure-label-width-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Make every skill category row a two-column layout so the chips share one left edge on OmniDex and the portal.
- **hypothesis** — If `.skill-cat` becomes a two-column grid whose first column is `14em` at a 10px font (140px), wider than the measured `Frameworks/Libraries` width of 128.42px, then the first-chip offset spread moves from 13.42px at 480px and 121.00px at 280px to 0px at both widths, without changing the 4px chip gap, category colors, extract logic, or JD highlights.
- **metric** — first-chip offset spread, px; baseline 13.42 at 480px and 121.00 at 280px; target 0 at both widths and a 140px label column; guardrail chip gap 4px and category colors unchanged
- **change** — two-column grid, label column `14em` at 10px (140px), in OmniDex and the shared shell; portal query `align=skill-col-1`
- **evidence** — pass. Spread 13.42px → 0px at 480px and 121.00px → 0px at 280px.
- **results** — `attempts/skills-column-align/column-grid-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/skills-column-align/column-grid-2026-12-03-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — first-chip spread 0px at 480px and at 280px
