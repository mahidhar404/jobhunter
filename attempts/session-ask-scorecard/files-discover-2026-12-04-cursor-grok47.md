# files-discover-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-scorecard-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/portal_extras.js, dashboard/static/portal_extras.css, dashboard/static/portal.html, dashboard/test_portal_extras.js
- **since** — 2026-12-04T00:12-05:00

## Intent

Make per-job resume and JD upload visible without scrolling past Similar and Notes.

## Hypothesis

If Files for this role sits above Similar/Notes with a Files action that focuses `#ux-files`, and the cache query becomes `user-centric-4`, then a signed-in detail render shows the files heading before “Your notes”, and `node dashboard/test_portal_extras.js` still exits 0, without editing Filters visual chrome or map files.

Belief this fork changes (forks only): n/a — root change from measure

## Metric

- **name** — files heading order + extras test
- **baseline** — detail HTML places Files after Your notes; cache `user-centric-3`
- **target** — Files heading appears before Your notes; Files action present; node test exits 0; portal.html loads `user-centric-4`
- **guardrail** — never submit; map files untouched; no Filters slider redesign
- **repeat** — `node dashboard/test_portal_extras.js`; grep portal.html for user-centric-4

## Change

Moved `#ux-files` / Files for this role above Similar and Notes. Added a Files action (`data-ux="files-focus"`) that scrolls and focuses the block. Cache query `user-centric-4`. Targeted Pi scp of `portal_extras.js`, `portal_extras.css`, `portal.html`.

## Evidence

Verdict: pass. Files heading before Your notes; Files action present; `node dashboard/test_portal_extras.js` → portal extras ok; live portal serves `user-centric-4`. Guardrail: held (map untouched; no filter sliders).

## Results (immutable)

2026-12-04:

```
$ node dashboard/test_portal_extras.js
portal extras ok
```

Mac md5 portal_extras.js `f748c745b5b622f3fc87c93c4bc4114f` matched Pi after scp. Served `/portal` includes `portal_extras.js?v=user-centric-4` and `ux=user-centric-4`.

## Addendum
