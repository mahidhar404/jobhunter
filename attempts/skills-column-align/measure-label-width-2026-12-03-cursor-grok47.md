# measure-label-width-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T06:32-05:00

## Intent

Record where the first skill chip starts on each category row before any layout edit.

## Hypothesis

If the current `.skill-cat-label` flex basis of `11.5em` is laid out at the label’s 10px mono font, `Frameworks/Libraries` is wider than that basis and its chips start further right than the other categories.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — spread of first-chip offset within the category row, px
- **baseline** — this node is the baseline
- **target** — record the spread for all six labels at 480px and at 280px
- **guardrail** — no product edit; category colors, extract logic, and JD highlights untouched
- **repeat** — headless Chrome dump of a fixture that copies the current `.skill-cat` rules (flex label `11.5em`, chip `gap: 4px`) and prints `chipX` for Languages, Frameworks/Libraries, Tools/Platforms, Cloud/DevOps, Data/ML, Soft/Other

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

none

## Evidence

pass. At 480px the first-chip spread is 13.42px (Frameworks/Libraries chipX 134.42, every other label chipX 121.00). At 280px the spread is 121.00px because that long label wraps its chips to x 0. Guardrail: held. No product file edited.

Verdict: pass. First-chip spread 13.42px at 480px and 121.00px at 280px (target: record both). Guardrail: held.

## Results (immutable)

2026-12-03T06:32-05:00. Headless Chrome (`Google Chrome --headless=new --dump-dom`) on a fixture using the rules in `dashboard/static/omnidex-shell.css` and `dashboard/static/index.html`:

```css
.skill-cat { display: flex; flex-wrap: wrap; gap: 4px 6px; align-items: baseline; margin: 5px 0; }
.skill-cat-label { flex: 0 0 11.5em; font-size: 10px; letter-spacing: 0.04em; }
.skill-cat .meta-line { display: flex; flex-wrap: wrap; gap: 4px; flex: 1 1 12em; min-width: 0; }
```

480px case:

```
old Languages labelW=115.00 chipX=121.00
old Frameworks/Libraries labelW=128.42 chipX=134.42
old Tools/Platforms labelW=115.00 chipX=121.00
old Cloud/DevOps labelW=115.00 chipX=121.00
old Data/ML labelW=115.00 chipX=121.00
old Soft/Other labelW=115.00 chipX=121.00
old spread=13.42
```

280px case: same chipX values except Frameworks/Libraries chipX=0.00 (chips wrapped under the label). spread=121.00.

`11.5em` at 10px is 115px. Chrome’s used width for `Frameworks/Libraries` with that letter-spacing is 128.42px, so `min-width: auto` grows only that label. The other five labels stay 115px. Column gap is 6px, so aligned chips start at 121px and the long label’s chips start at 134.42px.

Open claims on `omnidex-shell.css`, `index.html`, and `portal.html` from skill-tag spacing, meta colors, prune-to-filters, JD highlights, skills extract, UI polish, and the December 1 portal/JD graphs are closed. This node edits nothing.

## Addendum
