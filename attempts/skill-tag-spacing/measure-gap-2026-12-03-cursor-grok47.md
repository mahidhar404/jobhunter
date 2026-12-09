# measure-gap-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T05:43-05:00

## Intent

Record the space between skill chips inside one category row before any CSS edit.

## Hypothesis

If `.skill-cat .meta-line` is inspected and the chip markup is the `join("")` render, the inter-chip gap is 0px because that container is not a wrapping flex row.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — inter-chip gap on `.skill-cat .meta-line`
- **baseline** — this node is the baseline
- **target** — record horizontal gap and wrap gap in px, and name the OmniDex chip precedent
- **guardrail** — no product edit; category color rules and extract logic unread for change
- **repeat** — read `.skill-cat .meta-line` in `dashboard/static/index.html` and `dashboard/static/omnidex-shell.css`, and `chips.join` in `dashboard/static/skills_extract.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

none

## Evidence

pass. Inter-chip gap 0px → 0px (target: record the baseline). Guardrail: held.

## Results (immutable)

2026-12-03T05:43-05:00. Read-only. Both stylesheets share this rule and nothing else sets a chip gap:

```css
.skill-cat .meta-line {
  flex: 1 1 12em;
  min-width: 0;
}
```

`dashboard/static/index.html` lines 1305–1308. `dashboard/static/omnidex-shell.css` lines 1276–1279. No `display`, no `gap`, no margin on `.tag`.

`renderSkillSectionsHtml` in `dashboard/static/skills_extract.js` pushes chips with `chips.join("")`, so there is no text node between spans. Horizontal border-to-border gap is 0px. Wrap has no row-gap; lines only stack as inline boxes.

OmniDex chip precedent in the same stylesheets: `.job-row .meta-line` is `display: flex; flex-wrap: wrap; gap: 4px; align-items: center` (`index.html` 1145–1151, `omnidex-shell.css` 1116–1122). `.source-chips` is `gap: 6px`. Portal job rows later override to `gap: 6px 10px` in `portal.css`; that selector is `#portal-app .job-row .meta-line` and does not cover skill rows. The denser readable OmniDex tag-chip gap is 4px.

`attempts/jd-highlight-tag-colors.md` was absent at measure time. Screenshot shows Python/C#, React/Node.js/.NET, the AWS row, the ML row, and the soft-skill row with borders almost touching.

## Addendum
