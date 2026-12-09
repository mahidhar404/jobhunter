# Portal live Open list

- **question** — While the portal stays on Open, how soon do jobs that newly match the active filter (including the onboarding default favorite) show up without a reload?
- **success** — visible-tab catalog ETag poll in the 20–30s window, paused while hidden, full list render only when the stamp changes; sidebar and detail relative ages recompute every 30–60s from stored timestamps with no request
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. Do not reset filter favorites or the onboarding default. Do not edit onboarding files held by `onboard-wizard-2026-12-03-cursor-grok47`. Personal OmniDex already polls `/api/jobs` on a 3s/30s visibility-aware timer; leave `app.js` alone.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-03T18:53-05:00` **open** `cursor:grok47` node `measure-portal-live-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T18:53-05:00` **closed** `cursor:grok47` node `measure-portal-live-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T18:53-05:00` **open** `cursor:grok47` node `poll-etag-2026-12-03-cursor-grok47` parent `measure-portal-live-2026-12-03-cursor-grok47` files: `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_unified.py`
- `2026-12-03T18:59-05:00` **closed** `cursor:grok47` node `poll-etag-2026-12-03-cursor-grok47` evidence `partial`
- `2026-12-03T18:59-05:00` **open** `cursor:grok47` node `tick-ages-2026-12-03-cursor-grok47` parent `poll-etag-2026-12-03-cursor-grok47` files: `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_unified.py`
- `2026-12-03T19:02-05:00` **closed** `cursor:grok47` node `tick-ages-2026-12-03-cursor-grok47` evidence `pass`

## measure-portal-live-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Record how the portal Open list learns about new matching jobs while the page stays open.
- **hypothesis** — If the client never re-fetches `/api/u/catalog` or `/api/u/state` after boot, then a new matching job stays invisible until reload or a manual refresh click.
- **metric** — live refresh interval, milliseconds; baseline none (0 timers); target a named interval ≤ 30000 while visible; guardrail filter favorites unchanged
- **change** — none
- **evidence** — pass. 0 timers. `syncAll` only from boot, sign-in, and `#portal-refresh`.
- **results** — `attempts/portal-live-open/measure-portal-live-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/portal-live-open/measure-portal-live-2026-12-03-cursor-grok47.md`

## poll-etag-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_unified.py`
- **parent** — measure-portal-live-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Refresh the filtered Open list from the existing catalog and state ETags while the portal tab is visible.
- **hypothesis** — If the signed-in portal polls `GET /api/u/catalog?region=all` and `GET /api/u/state` with `If-None-Match` every 15s while visible, backs off up to 120s on errors, and re-renders only when a response is not 304, then a newly matching Open job appears within 30s of the catalog revision without a reload and without reapplying or clearing filter favorites.
- **metric** — visible poll interval, milliseconds; baseline none; target 15000 steady / ≤ 120000 after errors, hidden tab does not poll; guardrail `applyPortalFilterBlob` and `initPortalFavorites` stay off the poll path
- **change** — 15s visible ETag poll, pause when hidden, render only when catalog or state is not 304
- **evidence** — partial. Visible poll 15000 ms. Relative ages do not tick. Interval is under the later 20–30s lock.
- **results** — `attempts/portal-live-open/poll-etag-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/portal-live-open/poll-etag-2026-12-03-cursor-grok47.md`
- **forked-by** — `tick-ages-2026-12-03-cursor-grok47`

## tick-ages-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_unified.py`
- **parent** — poll-etag-2026-12-03-cursor-grok47
- **type** — fork
- **intent** — Keep the Open list on a 30s visible stamp poll and advance relative ages on a client clock.
- **hypothesis** — If the visible catalog poll moves from 15000 ms to 30000 ms, the hidden tab still does not poll, and a separate 30000 ms timer rewrites `.job-age-rel` from `listAge` with no fetch, then stamp checks stay inside 20–30s and a shown `13m` becomes the next minute within 30s without a catalog body download.
- **metric** — poll interval and age-tick interval, milliseconds; baseline poll 15000 and age tick none; target poll 30000 while visible, age tick 30000, hidden poll paused; guardrail age tick does not call `fetch` or `syncAll`, favorites stay off both paths
- **change** — 30s visible ETag poll; 30s client age tick; detail shows the same relative crumb
- **evidence** — pass. Poll 30000 ms. Age tick 30000 ms. Hidden poll paused.
- **results** — `attempts/portal-live-open/tick-ages-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/portal-live-open/tick-ages-2026-12-03-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — visible stamp poll 30000 ms, age tick 30000 ms, hidden poll paused
