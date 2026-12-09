# measure-mono-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T05:43-05:00

## Intent

Count how many highlight colors the JD body uses for chip-linked terms before any recolor.

## Hypothesis

If the current highlighter is measured on a fixture that names one skill from each chip category plus salary, YOE, work mode, and visa, then every mark uses one class and skill names are unmarked.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — distinct `jd-hl-*` classes on fixture JD HTML
- **baseline** — this node is the baseline
- **target** — record the count (expect one shared mark class)
- **guardrail** — read-only; no product edit; dummy fixture text only
- **repeat** — `node` vm loading `dashboard/static/skills_extract.js` then `dashboard/static/jd_format.js`, `highlightJdPlain` on the fixture below with `{keywords:true}`

## Change

none

## Evidence

pass. distinct `jd-hl-*` classes 0; mark class set is `jd-prune-hit` only (6 marks). Guardrail: held.

## Results (immutable)

2026-12-03T05:43-05:00. Fixture:

```
Python and SQL.
React and PyTorch.
Docker and AWS.
Snowflake and Tableau.
leadership.
Pay $140,000 - $160,000.
4+ years.
Hybrid.
No visa sponsorship.
will sponsor.
Security clearance.
```

Command: node vm, `skills_extract.js` then `jd_format.js`, `highlightJdPlain(sample, {keywords:true})`.

`prune_tokens` 6. `jd_hl_tokens` 0. class set: `jd-p | jd-prune-hit`.

CSS `.jd-body .jd-prune-hit` in `dashboard/static/index.html` and `dashboard/static/omnidex-shell.css` sets `color: var(--orange)` and `background: var(--orange-dim)` for every one of those marks. Skill chips use separate classes (`skill-lang`, `skill-fw`, `skill-tool`, `skill-cloud`, `skill-data`, `skill-other`) that do not appear on JD marks. `extractSkillGroups` already returns those labels; the JD highlighter does not paint them.

Open claims on `app.js`, `portal.js`, `portal.html`, `index.html`, `portal.css`, and `skills_extract.js` (prune-to-filters, posted-tag-dedupe, skills-extract-champion). Shared helper not on the live prune claim: `dashboard/static/jd_format.js`.

## Addendum
