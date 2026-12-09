# Skill tag spacing

- **question** — Why do skill chips inside one category row sit with their borders almost touching, and can both OmniDex and the portal use the existing OmniDex tag gap?
- **success** — inter-chip gap on `.skill-cat .meta-line` from 0px to 4px horizontal and 4px on wrap, in OmniDex and portal
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. Do not change category colors or extract logic. Do not edit JD highlight color selectors if `attempts/jd-highlight-tag-colors.md` owns them.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-03T05:43-05:00` **open** `cursor:grok47` node `measure-gap-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T05:44-05:00` **closed** `cursor:grok47` node `measure-gap-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T05:44-05:00` **open** `cursor:grok47` node `chip-gap-2026-12-03-cursor-grok47` parent `measure-gap-2026-12-03-cursor-grok47` files: `dashboard/static/index.html`, `dashboard/static/omnidex-shell.css`, `dashboard/static/portal.html`, `dashboard/test_skills_extract.js`
- `2026-12-03T05:50-05:00` **closed** `cursor:grok47` node `chip-gap-2026-12-03-cursor-grok47` evidence `pass`

## measure-gap-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Record the space between skill chips inside one category row before any CSS edit.
- **hypothesis** — If `.skill-cat .meta-line` is inspected and the chip markup is the `join("")` render, the inter-chip gap is 0px because that container is not a wrapping flex row.
- **metric** — inter-chip gap, px; baseline this node; target record  the gap and the OmniDex chip precedent; guardrail no product edit
- **change** — none
- **evidence** — pass. Inter-chip gap 0px. Precedent `.job-row .meta-line` gap 4px.
- **results** — `attempts/skill-tag-spacing/measure-gap-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/skill-tag-spacing/measure-gap-2026-12-03-cursor-grok47.md`

## chip-gap-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/index.html`, `dashboard/static/omnidex-shell.css`, `dashboard/static/portal.html`, `dashboard/test_skills_extract.js`
- **parent** — measure-gap-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Separate skill chips inside each category row by the same 4px gap OmniDex already uses on job-row tags.
- **hypothesis** — If `.skill-cat .meta-line` becomes a wrapping flex row with `gap: 4px`, matching `.job-row .meta-line`, the inter-chip horizontal gap and the wrap row gap move from 0px to 4px without changing category colors or extract logic.
- **metric** — inter-chip gap, px; baseline 0; target 4 horizontal and 4 wrap; guardrail category colors and extract logic unchanged
- **change** — wrapping flex `gap: 4px` on `.skill-cat .meta-line` in OmniDex and the shared shell; portal shell URL `gap=skill-gap-1`
- **evidence** — pass. Inter-chip gap 0px → 4px horizontal and 4px wrap.
- **results** — `attempts/skill-tag-spacing/chip-gap-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/skill-tag-spacing/chip-gap-2026-12-03-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — inter-chip gap 4px horizontal and 4px wrap
