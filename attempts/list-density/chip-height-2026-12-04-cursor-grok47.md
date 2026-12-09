# chip-height-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — open
- **parent** — wrap-meta-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/portal_extras.css, dashboard/static/portal.css, dashboard/static/omnidex-shell.css, dashboard/static/portal.html, dashboard/static/portal.js
- **since** — 2026-12-04T06:04-05:00

## Intent

Make Open list meta chips slightly taller (~15–20%) so they feel less vertically cramped while keeping wrap/+N density and compact Hide.

## Hypothesis

If `#portal-app .job-row .meta-line .tag` vertical padding/line-height/min-height increase by ~15–20% (cache `list-density-3`) without reverting wrap/+N or restoring a full Hide row, then computed chip height moves from baseline to ~+15–20% without touching jobs-map hover chips or filter-drawer.

Belief this fork changes (forks only): wrap-meta chip padding (1px / lh 1.2) is too tight vertically; width/size were fine.

## Metric

- **name** — computed chip height (px) on Open list `.meta-line .tag`
- **baseline** — measured before change (this node records it)
- **target** — +15% to +20% vs baseline
- **guardrail** — wrap/+N kept; no tall Hide rows; no jobs-map CSS/JS; theme-readable; filter_drawer untouched
- **repeat** — Chrome headless on list-density chip-height fixture; curl Pi `/portal` for `list-density-3`

## Change

`portal_extras.css` Open list `#portal-app .job-row .meta-line .tag`: `padding` 1px→2px vertical (horizontal 5px kept), `line-height` 1.2→1.3, `min-height` 0→19px. Cache `list-density-3` on `portal.html` + `portal.js` extras load. No wrap/+N revert, no Hide row, no jobs-map.

## Evidence

Verdict: pass. chip height 16 → 19px (+18.75%). Guardrail: held. Pi: `/portal` serves `list-density-3`. Hard-refresh required.

## Results (immutable)

Before (list-density-2 extras chip rules):

```json
{"count":6,"heights":[16,16,16,16,16,16],"avg":16,"paddingTop":"1px","paddingBottom":"1px","lineHeight":"12px","fontSize":"10px","minHeight":"0px"}
```

After (list-density-3):

```json
{"count":6,"heights":[19,19,19,19,19,19],"avg":19,"paddingTop":"2px","paddingBottom":"2px","lineHeight":"13px","fontSize":"10px","minHeight":"19px"}
```

Delta: 16 → 19 px (+18.75%, target +15–20%).

```text
node dashboard/test_portal_extras.js
portal extras ok
```

Chrome headless: `attempts/list-density/fixtures/chip-height.html`

Pi scp: `portal_extras.css`, `portal.html`, `portal.js` → staging. `curl /portal` shows `list-density-3`; CSS serves `padding: 2px 5px`, `line-height: 1.3`, `min-height: 19px`. jobs-map untouched. Hard-refresh required.

## Addendum
