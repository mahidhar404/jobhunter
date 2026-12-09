# measure-row-height-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T00:11-05:00

## Intent

Record average height of five typical Open list cards and name what inflates them.

## Hypothesis

Measuring five fixture rows with current portal + extras CSS/HTML will show average height well above a dense three-line row, with Hide on its own `.ux-reasons` row and duplicate Incomplete JD as the main inflation.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — average row offsetHeight (px) on a 5-card fixture
- **baseline** — this node is the baseline
- **target** — record px average + name bottleneck (Hide row / dup chip / padding)
- **guardrail** — map CSS untouched; no product edit in this node
- **repeat** — Chrome headless on `attempts/list-density/fixtures/row-height-before.html`

## Change

none

## Evidence

Verdict: pass. avg 102.7px (heights 99.6, 99.6, 99.6, 115.0, 99.6). Bottleneck named. Guardrail: held (no product edit).

## Results (immutable)

Chrome headless dump-dom title JSON on fixture at 390px width with live portal.css + portal_extras.css + omnidex-shell.css:

```json
{"mode":"before","heights":[99.578125,99.578125,99.578125,114.96875,99.578125],"avg":102.7}
```

Inflation sources observed in markup/CSS:

1. `portal_extras.paintList` appends `.ux-reasons` under every row with a full-width **Hide** button (and often chips).
2. Incomplete JD emitted twice: `portal.js` `.tag.incomplete-jd` plus extras `ux-jd` chip.
3. Meta chips wrap freely; portal.css meta gap was 6×10; job-row padding 8px vertical.
4. Match/follow/file chips stacked under the card when present.

## Addendum
