# measure-390-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T00:14-05:00

## Intent

Count broken overlap/overflow surfaces at 390px with findbar + density + map CSS applied, and name the bottleneck.

## Hypothesis

If a 390×844 fixture mirrors the post-`list_search` findbar DOM (search + Filters + Map in `#jh-findbar`, leftover toolbar, drawer open, map open, detail actions), then several surfaces overflow or overlap, with the phone `#queue-pane` filt/search grid vs findbar as the main bottleneck.

## Metric

- **name** — defect surfaces at 390px (count of list / findbar / drawer / map / detail that fail usable bounds)
- **baseline** — this node is the baseline
- **target** — named count plus bottleneck string
- **guardrail** — read-only product files; no filter_drawer.js edits
- **repeat** — Chrome headless dump of `attempts/narrow-width-portal/fixtures/measure-390.html` at forced 390px shell

## Change

none

## Evidence

Verdict: pass. defectCount 5 → baseline. Bottleneck: leftover `.list-filters-toolbar` still owns phone grid `filt` (ghost ~10px column under findbar) and Filters drawer `position:fixed` paints to the window, so drawer/slider/nums run past the 390 shell. Map and density list/detail fit once shell width is forced. Guardrail: held (read-only).

## Results (immutable)

Chrome headless `--window-size=390,844 --force-device-scale-factor=1` on `attempts/narrow-width-portal/fixtures/measure-390.html` with `#portal-app` forced to 390×844.

`defectCount: 5`

- `list:leftover-toolbar-row` — empty toolbar at `(0,78) 10×48` while `#jh-findbar` starts at `x=10` (phone `#queue-pane` still `grid-template-areas: "filt search"` after findbar boot moved Filters/Map/search out).
- `drawer:drawer-x` / `drawer-wider-than-app` / `drawer-nums-overflow` / `drawer-slider-overflow` — open `#filters-popover` lays out at window width (~500 in this headless) while app is 390; dual-range and nums inherit that.

Clean in this measure: map panel/bar/frame at 390; job rows with `list-density-1` nowrap meta; detail dossier/actions inside 390.

Production residual context (`production-grade-pass` scorecard): skill columns still use shell `14em` label grid — soft wrap risk on phone, not counted as hard overflow here when label is ~140px.

## Addendum
