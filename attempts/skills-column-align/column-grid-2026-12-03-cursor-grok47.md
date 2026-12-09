# column-grid-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-label-width-2026-12-03-cursor-grok47
- **type** — change
- **files** — dashboard/static/omnidex-shell.css, dashboard/static/index.html, dashboard/static/portal.html, dashboard/test_skills_extract.js
- **since** — 2026-12-03T06:33-05:00

## Intent

Make every skill category row a two-column layout so the chips share one left edge on OmniDex and the portal.

## Hypothesis

If `.skill-cat` becomes a two-column grid whose first column is `14em` at a 10px font (140px), wider than the measured `Frameworks/Libraries` width of 128.42px, then the first-chip offset spread moves from 13.42px at 480px and 121.00px at 280px to 0px at both widths, without changing the 4px chip gap, category colors, extract logic, or JD highlights.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — spread of first-chip offset within the category row, px
- **baseline** — 13.42px at 480px; 121.00px at 280px
- **target** — 0px at 480px and at 280px, label column 140px
- **guardrail** — `.skill-cat .meta-line` gap stays 4px; category color rules and `skills_extract.js` unchanged
- **repeat** — headless Chrome fixture with the new `.skill-cat` rules; `node dashboard/test_skills_extract.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`.skill-cat` is a two-column grid in `dashboard/static/omnidex-shell.css` and the same rule in `dashboard/static/index.html`: `grid-template-columns: 14em minmax(0, 1fr)`, `column-gap: 6px`, `font-size: 10px` so the label column is 140px. The label is nowrap. `.skill-cat .meta-line` stays a wrapping flex row with `gap: 4px`. Portal shell URL on the Mac adds `align=skill-col-1`. Category color rules and `skills_extract.js` were not edited.

## Evidence

pass. First-chip spread 13.42px → 0.00px at 480px, and 121.00px → 0.00px at 280px. Label width 140px and chipX 146px for all six labels. Guardrail: held.

Verdict: pass. First-chip spread 13.42px → 0.00px at 480px and 121.00px → 0.00px at 280px (target 0). Guardrail: held.

## Results (immutable)

2026-12-03T06:34-05:00. Product CSS in `index.html` and `omnidex-shell.css` is the same `.skill-cat` block. Headless Chrome on that block:

```
wide spread=0.00 labelW=140.00 chipX=146.00 for Languages, Frameworks/Libraries, Tools/Platforms, Cloud/DevOps, Data/ML, Soft/Other
narrow (280px) spread=0.00 same labelW and chipX
```

`node dashboard/test_skills_extract.js` → OK. `node dashboard/test_jd_highlight_colors.js` → OK. `.tag.skill-fw` remains `var(--green)`. Chip rule still `gap: 4px`.

Deploy: yes. Surgical patch on Pi `yoges@100.126.51.72` `/home/yoges/job-hunter-staging/dashboard/static`. Backup `/home/yoges/backup-skill-col-20261203-113425` of `index.html`, `omnidex-shell.css`, `portal.html`. Replaced the one `.skill-cat` block in each stylesheet. Portal link keeps `meta=meta-colors-1` and adds `align=skill-col-1`. Mac `portal.html` did not have `meta=meta-colors-1`, so the whole file was not rsynced. No service restart.

Loopback: `GET /omnidex-shell.css?v=jd-format-2&gap=skill-gap-1&align=skill-col-1&meta=meta-colors-1` 200, 137844 bytes, contains `grid-template-columns: 14em minmax(0, 1fr);`, does not contain `flex: 0 0 11.5em`, still contains `.tag.skill-fw { color: var(--green);`. `Cache-Control: public, max-age=0, must-revalidate`. `GET /portal` 200 contains `align=skill-col-1`, `gap=skill-gap-1`, and `meta=meta-colors-1`. `GET /` 200 contains the 14em column and `.tag.skill-lang { color: var(--blue);`, and does not contain `flex: 0 0 11.5em`.

## Addendum
