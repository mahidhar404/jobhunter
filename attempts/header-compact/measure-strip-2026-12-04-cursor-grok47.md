# measure-strip-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T06:54-05:00

## Intent

Record computed height of the portal mission-stats status strip and the map toggle that drives it.

## Hypothesis

Measuring `#mission-stats` / `#map-toggle` with current portal + shell CSS will show the strip height is dominated by the 44px map-toggle min-height, naming the bottleneck for a ~15% shrink.

Belief this fork changes (forks only): n/a — root

## Metric

- **name** — mission-stats offsetHeight (px); map-toggle offsetHeight (px)
- **baseline** — this node is the baseline
- **target** — record numbers + name bottleneck
- **guardrail** — read-only; no product edit
- **repeat** — Chrome headless `--window-size=1280,800` on `attempts/header-compact/fixtures/strip-before.html`

## Change

none

## Evidence

Verdict: pass. missionStatsH 44, mapToggleH 44. Bottleneck: `#map-toggle` min-height 44px + padding 6×4 / svg 22 stretches `.mstat` via `align-items: stretch`. Guardrail: held (read-only).

## Results (immutable)

Desktop 1280×800 (headless):

```json
{"missionStatsH":44,"mapToggleH":44,"mapToggleW":52,"mstatH":44,"missionCenterH":52,"opsHeaderH":53,"mapMinHeight":"44px","mapPadding":"6px 4px","svgH":22,"statsPad":"0px","vw":1280,"mstatPad":"3px 8px","mstatFS":{"n":"14px","l":"8px"}}
```

Bottleneck: map-toggle min-height 44 (jobs-map-10 idle globe) drives the strip; mstats stretch to match.

## Addendum
