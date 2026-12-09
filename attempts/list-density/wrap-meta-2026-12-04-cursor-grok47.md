# wrap-meta-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — dense-rows-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/portal_extras.css, dashboard/static/portal_extras.js, dashboard/static/portal.html, dashboard/test_portal_extras.js
- **since** — 2026-12-04T00:18-05:00

## Intent

Stop meta chips from being horizontally cropped while keeping dense company/title/⋯ rows.

## Hypothesis

If `#portal-app .job-row .meta-line` wraps up to two lines with overflow visible and slightly smaller chips (overriding density nowrap in extras CSS, not portal.css claimed by narrow-width), then a wide-tag fixture reports 0 clipped chip bounding boxes without restoring a full-width Hide row and without editing filter_drawer.js.

Belief this fork changes (forks only): density nowrap+overflow:hidden was wrong for readable chips; wrap ≤2 lines is the fix.

## Metric

- **name** — clipped chip count (chip right edge past meta-line right edge)
- **baseline** — 4 on wide-tag fixture under list-density-1 nowrap
- **target** — 0 clipped chips
- **guardrail** — Hide stays in `.row-trailing` ⋯; no filter_drawer.js; no portal-session empty-jobs paths; map untouched
- **repeat** — Chrome headless on `attempts/list-density/fixtures/meta-clip-*.html`; `node dashboard/test_portal_extras.js`

## Change

- `portal_extras.css`: override meta-line to `flex-wrap: wrap`, `overflow: visible`, smaller chip padding/font; `min-width: 0` on title column.
- `portal_extras.js`: `compactMetaLine` / `compactMetaLines` collapse beyond ~2 chip rows into `+N`.
- `portal.html`: cache `list-density-2`.
- Left `filter_drawer.js` and portal-session empty-jobs paths alone; did not re-edit narrow-width’s portal.css density nowrap (overridden by extras).

## Evidence

Verdict: pass. clipped 4 → 0. Guardrail: held. Tests: portal extras ok. Pi: `/portal` serves `list-density-2`.

## Results (immutable)

Before (density-1 nowrap crop styles):

```json
{"mode":"before","clipped":4}
```

After (extras wrap + compactMetaLine):

```json
{"mode":"after","clipped":0,"more":["+2"]}
```

```text
node dashboard/test_portal_extras.js
portal extras ok
```

Pi scp of portal_extras.css/js + portal.html; curl `/portal` shows four `list-density-2` markers. Hard-refresh required.

## Addendum
