# Open jobs on a map

- **question** — How can Open jobs be browsed on a map that follows the active filters, without inventing coordinates for jobs we cannot place?
- **success** — a Map control beside Filters opens a clustered map of the filtered list; jobs with lat/lon, a city hit, or a country centroid are plotted; the rest increment an unlocated count
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No paid geo API. No fake pin for a job the locator cannot place. No whole-dashboard rsync. No secrets or applicant PII in this graph.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-03T19:21-05:00` **open** `cursor:grok47` node `measure-map-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T19:21-05:00` **closed** `cursor:grok47` node `measure-map-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T19:25-05:00` **open** `cursor:grok47` node `scaffold-map-2026-12-03-cursor-grok47` parent `measure-map-2026-12-03-cursor-grok47` files: `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/static/jobs_geo.js`, `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/vendor/leaflet/`, `dashboard/static/vendor/leaflet.markercluster/`, `dashboard/dashboard_auth.py`, `dashboard/test_security_headers.py`, `dashboard/test_jobs_map.js`
- `2026-12-03T19:36-05:00` **closed** `cursor:grok47` node `scaffold-map-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-04T00:05-05:00` **open** `cursor:grok47` node `hover-card-2026-12-04-cursor-grok47` parent `scaffold-map-2026-12-03-cursor-grok47` files: `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- `2026-12-04T00:12-05:00` **closed** `cursor:grok47` node `hover-card-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T00:25-05:00` **open** `cursor:grok47` node `load-more-2026-12-04-cursor-grok47` parent `hover-card-2026-12-04-cursor-grok47` files: `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- `2026-12-04T00:30-05:00` **closed** `cursor:grok47` node `load-more-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T05:50-05:00` **open** `cursor:grok47` node `filters-stay-2026-12-04-cursor-grok47` parent `load-more-2026-12-04-cursor-grok47` files: `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- `2026-12-04T05:55-05:00` **closed** `cursor:grok47` node `filters-stay-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T06:05-05:00` **open** `cursor:grok47` node `hover-fit-2026-12-04-cursor-grok47` parent `filters-stay-2026-12-04-cursor-grok47` files: `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/static/portal.js`, `dashboard/test_jobs_map.js`
- `2026-12-04T06:10-05:00` **closed** `cursor:grok47` node `hover-fit-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T06:20-05:00` **open** `cursor:grok47` node `map-icon-2026-12-04-cursor-grok47` parent `hover-fit-2026-12-04-cursor-grok47` files: `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- `2026-12-04T06:22-05:00` **closed** `cursor:grok47` node `map-icon-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T06:40-05:00` **open** `cursor:grok47` node `map-icon-idle-2026-12-04-cursor-grok47` parent `map-icon-2026-12-04-cursor-grok47` files: `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- `2026-12-04T06:50-05:00` **open** `cursor:grok47` node `fit-overview-2026-12-04-cursor-grok47` parent `map-icon-idle-2026-12-04-cursor-grok47` files: `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- `2026-12-04T06:55-05:00` **closed** `cursor:grok47` node `fit-overview-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T06:45-05:00` **closed** `cursor:grok47` node `map-icon-idle-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T07:06-05:00` **open** `cursor:grok47` node `job-link-2026-12-04-cursor-grok47` parent `fit-overview-2026-12-04-cursor-grok47` files: `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- `2026-12-04T07:16-05:00` **closed** `cursor:grok47` node `job-link-2026-12-04-cursor-grok47` evidence `pass`

## measure-map-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Record whether the Open chrome can already plot jobs, and which location fields exist.
- **hypothesis** — If the portal toolbar and catalog projection are read, then map controls are 0 and coordinate fields are 0, without breaking never-submit.
- **metric** — map controls and coordinate fields, count; baseline this node; target a named gap; guardrail read-only
- **change** — none
- **evidence** — pass. Map controls 0. Coordinate fields 0. Location is a text column plus a region stamp.
- **results** — `attempts/jobs-globe-map/measure-map-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/jobs-globe-map/measure-map-2026-12-03-cursor-grok47.md`

## scaffold-map-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — see claim
- **parent** — measure-map-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Open a filter-following clustered map from a Map button beside Filters.
- **hypothesis** — If a Map button, offline locator, and Leaflet cluster layer are added, then `node dashboard/test_jobs_map.js` and the CSP header test pass, and unlocated jobs still have no coordinates.
- **metric** — scaffold checks, pass/fail; baseline 0 (no map); target both test commands exit 0; guardrail unlocated count gets no lat/lon and no paid geo host
- **change** — Map button, offline locator, Leaflet/OSM cluster layer, CSP tile host
- **evidence** — pass. 46 checks, CSP test passed, headless 38 located / 1 unlocated / 2 clusters, Pi deployed
- **results** — `attempts/jobs-globe-map/scaffold-map-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/jobs-globe-map/scaffold-map-2026-12-03-cursor-grok47.md`

## hover-card-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **parent** — scaffold-map-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Make a cluster hover a readable card of jobs, and open the clicked job in a new portal tab.
- **hypothesis** — If the hover is an interactive card of real links and the portal reads `?job=`, then `node dashboard/test_jobs_map.js` still exits 0 and asserts `target="_blank"` plus `/portal?job=` without a paid geo host.
- **metric** — map hover and deep-link checks; baseline 3-title tooltip; target test exit 0 with the new assertions; guardrail no paid geo host
- **change** — Card hover, `/portal?job=` new tab, z-index trap, full-bleed pane, no world wrap
- **evidence** — pass. `checks 54`. Pi serves `jobs-map-3` with `worldCopyJump: false`.
- **results** — `attempts/jobs-globe-map/hover-card-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/jobs-globe-map/hover-card-2026-12-04-cursor-grok47.md`

## load-more-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **parent** — hover-card-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Page the cluster hover list and show the same compact chips the job row already has, without clipping the last row.
- **hypothesis** — If the card scrolls only its list, pages 8 jobs per Load more click, and chips come from work mode, YOE, salary, direct apply, incomplete JD, and source, then `node dashboard/test_jobs_map.js` exits 0 and those strings are present, without a paid geo host.
- **metric** — hover page and chip checks; baseline 12-row cap; target test exit 0; guardrail no paid geo host
- **change** — Page size 8, Load more, catalog chips, footer under the scroll
- **evidence** — pass. `checks 59`. Pi `jobs-map-4`
- **results** — `attempts/jobs-globe-map/load-more-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/jobs-globe-map/load-more-2026-12-04-cursor-grok47.md`

## filters-stay-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **parent** — load-more-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Keep Filters open while the pointer moves onto the panel on the map, and drop the status line under the Filters button.
- **hypothesis** — If the map status bar no longer covers the Filters popover and the toolbar stacks above the map, then the existing hover bridge stays under the pointer and `node dashboard/test_jobs_map.js` exits 0 with no “on the map” status line, without editing portal.js.
- **metric** — map filters stay reachable, status line removed; baseline bar covers the popover; target test exit 0 and `jobs-map-5`; guardrail no portal.js edit
- **change** — Filters stack above the map; status line removed; globe sits left of Open; Open closes the map
- **evidence** — pass. `checks 63`. Pi `jobs-map-6`
- **results** — `attempts/jobs-globe-map/filters-stay-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/jobs-globe-map/filters-stay-2026-12-04-cursor-grok47.md`

## hover-fit-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/static/portal.js`, `dashboard/test_jobs_map.js`
- **parent** — filters-stay-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Show the full cluster card in free space, color its chips like the list, drop the close control, and fit the map to the markers.
- **hypothesis** — If the hover card flips into the open side of the marker, chips reuse list tag classes, the close control is removed, and fitBounds runs on the marker bounds without a zoom-4 cap, then the map test exits 0 at jobs-map-7.
- **metric** — hover placement, chip classes, close control, fitBounds; baseline fixed upward popup and maxZoom 4; target checks 68 and jobs-map-7; guardrail map-query-only portal.js edit
- **change** — placePopup, list tag classes, no close button, fitBounds maxZoom 6
- **evidence** — pass. `checks 68`. Pi `jobs-map-7`
- **results** — `attempts/jobs-globe-map/hover-fit-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/jobs-globe-map/hover-fit-2026-12-04-cursor-grok47.md`

## map-icon-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **parent** — hover-fit-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Show the globe beside Open before the map stylesheet loads.
- **hypothesis** — If the SVG has width and height and the idle styles live in portal.css, then the glyph is visible before Map is clicked.
- **metric** — idle globe markup; baseline unstyled SVG; target checks 70 and jobs-map-8
- **change** — SVG width/height plus portal.css button styles
- **evidence** — pass. `checks 70`. Pi `jobs-map-8`
- **results** — `attempts/jobs-globe-map/map-icon-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/jobs-globe-map/map-icon-2026-12-04-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — 46 checks, deployed
- 2026-12-04 — done — hover card, new-tab job link, stacking, full bleed, and no world wrap — checks 54, jobs-map-3 on Pi
- 2026-12-04 — done — hover pages 8 with Load more and list chips, last row not under the footer — checks 59, jobs-map-4 on Pi
- 2026-12-04 — done — filters stay reachable, status line gone, globe left of Open — checks 63, jobs-map-6 on Pi
- 2026-12-04 — done — hover card flips into free space, list chip colors, no close button, fitBounds to markers — checks 68, jobs-map-7 on Pi
- 2026-12-04 — done — idle globe sized in portal.css — checks 70, jobs-map-8 on Pi
