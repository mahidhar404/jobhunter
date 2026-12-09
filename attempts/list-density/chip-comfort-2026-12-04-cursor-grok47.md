# chip-comfort-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — open
- **parent** — chip-height-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/portal_extras.css, dashboard/static/portal.html, dashboard/static/portal.js, dashboard/static/portal_extras.js
- **since** — 2026-12-04T06:37-05:00

## Intent

Make Open list meta chips visibly less cramped (gap, padding, title→meta spacing) on 2-row wraps like Booz Allen, without undoing dense rows or wrap/+N.

## Hypothesis

If meta-line `gap` rises to 6–8px, chip padding rises ~20–25%, and title→meta `margin-top` gains a few px (cache `list-density-4`), then measured gap/padding/title-offset move into those bands without clipping chips, restoring full Hide rows, or touching jobs-map.

Belief this fork changes (forks only): chip-height alone (min-height 19) was not enough; cramped look is gap + padding + title proximity.

## Metric

- **name** — meta-line gap (px), chip padding (px), title→meta offset (px); optional wrap row gap
- **baseline** — density-3: gap 3, padding 2×5, margin-top 2 (measure confirms)
- **target** — gap 6–8; padding ≥+20% each axis; title→meta a few px more; clipped chips stay 0
- **guardrail** — wrap/+N kept; no full-width Hide; no jobs-map; dense rows overall
- **repeat** — Chrome headless on Booz Allen-like fixture; curl Pi for list-density-4

## Change

`portal_extras.css` Open list meta: `gap` 3→7px, `margin-top` 2→5px, chip `padding` 2×5→3×6, `min-height` 19→21. `portal_extras.js` compactMetaLine gap fallback 3→7 (reads computed gap). Cache `list-density-4` on `portal.html` + `portal.js`. wrap/+N and trailing ⋯ Hide kept; jobs-map untouched.

## Evidence

Verdict: pass. gap 3→7, wrapGap 3→7, titleOffset 2→5, padding 2×5→3×6 (+20% H / +50% V clear bump), clipped 0. Guardrail: held. Pi serves `list-density-4`. Hard-refresh required.

## Results (immutable)

Before (list-density-3, Booz Allen 2-row fixture):

```json
{"gap":"3px","rowGap":"3px","columnGap":"3px","marginTop":"2px","titleOffset":2,"wrapGap":3,"wrapRows":2,"paddingTop":"2px","paddingBottom":"2px","paddingLeft":"5px","paddingRight":"5px","padV":4,"padH":10,"chipH":19,"clipped":0,"hideInTrailing":true,"fullWidthHide":false}
```

After (list-density-4):

```json
{"gap":"7px","rowGap":"7px","columnGap":"7px","marginTop":"5px","titleOffset":5,"wrapGap":7,"wrapRows":2,"paddingTop":"3px","paddingBottom":"3px","paddingLeft":"6px","paddingRight":"6px","padV":6,"padH":12,"chipH":21,"clipped":0,"hideInTrailing":true,"fullWidthHide":false}
```

```text
node dashboard/test_portal_extras.js
portal extras ok
```

Pi: density/ux `list-density-4`; CSS serves gap 7 / margin-top 5 / padding 3×6 / min-height 21. Hard-refresh required.

## Addendum
