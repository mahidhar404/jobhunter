# tuck-extras-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — ship-extras-2026-12-03-cursor-grok47-ux
- **type** — change
- **files** — dashboard/static/portal_extras.js, dashboard/static/portal_extras.css, dashboard/static/portal.html, dashboard/test_portal_extras.js
- **since** — 2026-12-04T00:07-05:00

## Intent

Move list utilities into the Filters drawer and take the debug keyboard sentence off the job list.

## Hypothesis

If the utility buttons and shortcut copy live only inside Filters, then the list no longer shows a permanent action strip or the string JH_GLOBE_ROUTE, and `node dashboard/test_portal_extras.js` still exits 0.

Belief this fork changes (forks only): the tools were useful, but the list chrome was the wrong place for them.

## Metric

- **name** — visible list chrome and shortcut copy
- **baseline** — `#ux-bar` is inserted above `#job-list` and includes the JobsMap / JH_GLOBE_ROUTE sentence
- **target** — no `#ux-bar` above the list; shortcut text has no JH_GLOBE_ROUTE, data-globe-href, or “JobsMap”; node test exits 0
- **guardrail** — never submit, never CAPTCHA, never guess EEO; map files untouched
- **repeat** — `node dashboard/test_portal_extras.js`

## Change

Moved Show hidden, Hide opened, Export CSV, Copy filter link, Copy filter JSON, and Widen/Tighten into `#filters-popover`. The new-since line appears only when there are new jobs. Shortcut copy is a collapsed Shortcuts list inside Filters. Removed the list strip and the JobsMap / globe-route sentence.

## Evidence

pass. `node dashboard/test_portal_extras.js` printed `portal extras ok`. Shortcut text has no JH_GLOBE_ROUTE, data-globe-href, or JobsMap. Map files were not edited.

## Results (immutable)

2026-12-04: `node dashboard/test_portal_extras.js` → portal extras ok. `node -c dashboard/static/portal_extras.js` exit 0.

Pi: scp `portal_extras.js`, `portal_extras.css`, `portal.html` to `/home/yoges/job-hunter-staging/dashboard/static/`. Remote portal.html loads `portal_extras.js?v=user-centric-3`. No Python restart.

## Addendum
