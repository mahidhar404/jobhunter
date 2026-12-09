# ensurebar-no-throw-2026-12-04-grok47-qa1

- **owner** — cursor:grok47-qa1
- **status** — closed
- **parent** — allow-search-filter-static-2026-12-04-grok47-qa1
- **type** — change
- **files** — dashboard/static/portal_extras.js, dashboard/test_portal_extras.js
- **since** — 2026-12-04T07:32-05:00

## Intent

Keep j/k/f bindable even when Filters chrome mount races; stop ensureBar NotFoundError from aborting PortalExtras.start.

## Hypothesis

If ensureBar try/catches insertBefore and start binds keydown before/despite bar mount failure, then ensureBar never aborts start.

Belief this fork changes (forks only): NotFoundError from ensureBar can abort start before keydown bind.

## Metric

- **name** — ensureBar_resilience + test_portal_extras
- **baseline** — ensureBar could throw NotFoundError and abort start
- **target** — `node dashboard/test_portal_extras.js` ok; start binds keydown before ensureBar
- **guardrail** — favorites markup + map toggle stay
- **repeat** — `node dashboard/test_portal_extras.js`

## Change

ensureBar: contains() guard + try/catch fallback to appendChild. start(): bind keydown/click/input before ensureBar/bindBar.

## Evidence

Verdict: pass. `node dashboard/test_portal_extras.js` → portal extras ok. Deployed `portal_extras.js` to Pi.

## Results (immutable)

- Local test: portal extras ok
- Deployed surgical rsync of portal_extras.js
- Follow-up: cold boot still skipped PortalExtras.start because scheduleExtrasIdle only loads the script — forked to extras-start-after-load

## Addendum
