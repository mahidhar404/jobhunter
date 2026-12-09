# filters-stay-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — load-more-2026-12-04-cursor-grok47
- **type** — change
- **files** — `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **since** — 2026-12-04T05:50-05:00

## Intent

Keep Filters open while the pointer moves onto the panel on the map, and drop the status line under the Filters button.

## Hypothesis

If the map status bar no longer covers the Filters popover and the toolbar stacks above the map, then the existing hover bridge stays under the pointer and `node dashboard/test_jobs_map.js` exits 0 with no “on the map” status line, without editing portal.js session or speed paths.

Belief this fork changes (forks only): the panel was closing because the map chrome covered the hover bridge, not because list-view Filters logic is wrong.

## Metric

- **name** — map filters stay reachable, status line removed
- **baseline** — map bar is z-index 30, same as the toolbar and later in the tree, so it covers the popover; the bar text is “N on the map · M unlocated” plus the offline-estimates sentence
- **target** — `node dashboard/test_jobs_map.js` exits 0; jobs_map.js has neither status sentence; portal.html and index.html reference `jobs-map-5`
- **guardrail** — do not edit `portal.js`; never submit; no paid geo host
- **repeat** — `node dashboard/test_jobs_map.js`

## Change

Map status bar removed so it no longer covers the Filters popover; toolbar stacks at z-index 80 with a taller hover bridge. Globe button moved to the left of the Open tab. Clicking that icon opens `/portal?view=map`. Clicking Open, captured in `jobs_map.js`, closes the map back to the list. `/portal` and `?view=list` stay on the list. `portal.js` was not edited.

## Evidence

pass. Scaffold checks 46-range → 63. Status sentences absent. Pi portal 200 serves `jobs_map.js?v=jobs-map-6`, icon before Open, not in the filters toolbar.

Verdict: pass. checks 63 (target test exit 0, jobs-map-6). Guardrail: held. portal.js not edited.

## Results (immutable)

`node dashboard/test_jobs_map.js` exit 0. Output: `checks 63 bulk_ms 18`.

Pi loopback after rsync of `jobs_map.js`, `jobs_map.css`, `portal.html`, `index.html`: `GET /portal` 200, body contains `jobs_map.js?v=jobs-map-6`. Icon index is before `data-queue="open"`. Filters toolbar does not contain `map-toggle`. `jobs_map.js` closes the map only for queue `open`, has no “on the map” or “offline estimates” strings, and uses `https://tile.openstreetmap.org/{z}/{x}/{y}.png`.

## Addendum
