# measure-portal-live-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T18:53-05:00

## Intent

Record how the portal Open list learns about new matching jobs while the page stays open.

## Hypothesis

If the client never re-fetches `/api/u/catalog` or `/api/u/state` after boot, then a new matching job stays invisible until reload or a manual refresh click.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — live refresh interval while the portal tab stays open
- **baseline** — this node is the baseline
- **target** — name the interval, or record that there is no timer
- **guardrail** — filter favorites and onboarding defaults are not part of this measure
- **repeat** — `rg -n "setInterval|visibilitychange|syncAll\\(" dashboard/static/portal.js`

## Change

none

## Evidence

Verdict: pass. Live refresh interval none → 0 timers (target: name the gap). Guardrail: held (no product edit).

## Results (immutable)

2026-12-03T18:53-05:00. `rg -n "setInterval|visibilitychange|syncAll\\(" dashboard/static/portal.js` matched only `function syncAll` and three callers: `boot` (`syncAll(false)`), the sign-in submit path (`syncAll(false)`), and `#portal-refresh` (`syncAll(true)`). No `setInterval`. No `visibilitychange`.

`fetchCatalog` and `fetchUserState` already send `If-None-Match`. `GET /api/u/catalog` and `GET /api/u/state` already answer 304 from `http_portal.py`. `PortalCatalogCache.get_snapshot` re-reads `jobs.db` meta revision on each catalog request and rebuilds only when that revision changes. Client filters, including the onboarding default favorite applied once from `OpsFilterPresets` `onReady`, run in `computeFiltered` over `state.catalog`.

Personal OmniDex is a different client: `dashboard/static/app.js` `POLL_JOBS_MS_IDLE = 30000`, `POLL_JOBS_MS_ACTIVE = 3000`, and `syncPollTimers` clears those timers when the dashboard is hidden. That path already polls `GET /api/jobs` for the queue on screen. It is not the portal gap.

Bottleneck: the portal page does not call `syncAll` again after the first paint, so a new Open row that matches the active filter stays out of the list until reload or the refresh button.

`attempts/tags-regions-precision.md` still has an open claim that lists `portal.js` and `portal.html` (`fix-tags-regions-2026-12-03-cursor-grok47`). This measure does not edit those files. The onboarding claim `onboard-wizard-2026-12-03-cursor-grok47` lists `portal_onboarding.js`, `http_portal.py`, and related server files; those stay untouched.

## Addendum
