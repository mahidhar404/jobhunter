# Yogesh ask scorecard — 2026-12-04 (complete re-verify 07:32 ET)

Canonical finish table: [`attempts/session-complete-2026-12-04.md`](../session-complete-2026-12-04.md).

Verified Mac `/Users/job/Projects/job-hunter` vs Pi `/home/yoges/job-hunter-staging`. Portal HTTP 200 on loopback `:8788`.

## Live cache queries (hard-refresh)

| Asset | Query / note |
| --- | --- |
| Portal shell | `portal.js?v=blaze-4&…&live=portal-live-4&map=jobs-map-16&ux=list-density-6&header=header-compact-4&speed=blaze-4&filter=filter-drawer-4&suggest=list-search-5&findbar=findbar-row-1&session=me-cookie-refresh-1&chips=source-chips-2` |
| Themes | `theme.css?v=themes-picker-1`, `theme.js?v=themes-picker-1` (THEME_ORDER = 11); static markup now lists all 11 |
| Skills | deferred → `skills_extract.js?v=skills-tags-6` |
| JD / Champion | deferred → `jd_format.js?v=jd-links-1`; shell `section=jd-sec-1` |
| Map | deferred → `jobs_map.js?v=jobs-map-16` |
| Extras | deferred → `portal_extras.js?v=list-density-6` |
| Search | `list_search.js?v=list-search-5` via filters_snapshot |
| Filters drawer | `filter_drawer.js?v=filter-drawer-4` |
| Live Open | `live=portal-live-4` (60s stamp poll, backoff to 300s, hidden pauses) |
| Session | Max-Age 14d (`me-cookie-refresh-1`) |

## Scorecard (blunt)

| Ask | Status |
| --- | --- |
| Champion / Super / Current | **DONE** |
| Search + typeahead + findbar | **DONE** (`list-search-5`, `findbar-row-1`) |
| Filters drawer | **DONE** (`filter-drawer-4`) |
| Themes all 11 + Paper | **DONE** (+ static sync **FIXED NOW**) |
| Skills + Detected | **DONE** |
| Map full UX / deep-link / pinch / fit | **DONE** (`jobs-map-16`) |
| Density / header / Files / extras-in-filters | **DONE** |
| Session 14d / live-4 / blaze-4 | **DONE** |
| Immutable assets / catalog disk / SWR / keep-alive auth | **DONE** |
| QA passes (list/detail/map/perf) | **DONE** |
| blaze-2 stale pytest | **FIXED NOW** → blaze-4 |
| br/nginx | **BLOCKED** (N/A on Pi) |

## Blazing path numbers (Pi loopback throwaway)

- jobs80 warm **0.07–0.15s** / 11.6KB gzip; 304 **0.025s**
- catalog warm **~0.02s** / 1.11MB gzip from disk snap; 304 **0.013s**
- stamp 304 **~0.01s** / 0 B; LIVE_SYNC_MS=60000
- auth/me **~0.01s**; keep-alive **200/401/401**
