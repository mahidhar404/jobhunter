# scaffold-map-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-map-2026-12-03-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/static/jobs_geo.js`, `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/vendor/leaflet/`, `dashboard/static/vendor/leaflet.markercluster/`, `dashboard/dashboard_auth.py`, `dashboard/test_security_headers.py`, `dashboard/test_jobs_map.js`
- **since** — 2026-12-03T19:25-05:00

## Intent

Open a filter-following clustered map from a Map button beside Filters.

## Hypothesis

If a Map button, offline locator, and Leaflet cluster layer are added, then `node dashboard/test_jobs_map.js` and the CSP header test pass, and unlocated jobs still have no coordinates.

Belief this fork changes (forks only): n/a — root. The measure node named the gap: no map control and no coordinate fields.

## Metric

- **name** — scaffold checks
- **baseline** — 0 (no map control, no locator)
- **target** — `node dashboard/test_jobs_map.js` exits 0 and `python -m pytest dashboard/test_security_headers.py::test_security_header_values -q` exits 0
- **guardrail** — a job the locator cannot place has no lat/lon; `jobs_map.js` does not call a paid geo host; never submit
- **repeat** — the two commands above

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Map button beside Filters on the portal and OmniDex. Offline locator (`jobs_geo.js`) plus a Leaflet/OSM cluster map (`jobs_map.js`) that plots the already-filtered list. CSP `img-src` allows OpenStreetMap tiles. CARTO was dropped after its basemap watermarked keyless requests.

## Evidence

pass. Scaffold checks 0 → 46. CSP test 1 passed. Headless map: 38 located, 1 unlocated, 2 clusters, drawer 12, India filter 12 located. Pi deploy sha256 match, `GET /portal` 200.

Verdict: pass. scaffold checks 0 → 46 (target both commands exit 0). Guardrail: held.

## Results (immutable)

`node dashboard/test_jobs_map.js` exit 0. Output: `checks 46 bulk_ms 38`.

`.venv/bin/python -m pytest dashboard/test_security_headers.py::test_security_header_values -q` exit 0. `1 passed`.

Headless Chrome on a dummy 39-job preview (not shipped):

```
open yes
pressed true
stats 38 on the map · 1 unlocated
clusters 2
view ?view=map
panel 1280x665
drawer 12 jobs
rows 12
tip yes
selected blr-11
india 12 on the map · 0 unlocated
empty No jobs match the current filters.
theme offwhite
tile https://a.tile.openstreetmap.org/3/5/4.png
```

The unlocated dummy (`Nowhereville`, region unknown) was not given a coordinate. India-only filter dropped the US pins. Cluster click listed 12 Bengaluru jobs. Hover showed a tooltip. OSM tile URL, not CARTO.

Pi `jobhunter-prod.service` restart → `active`. sha256 match Mac and `/home/yoges/job-hunter-staging` for `jobs_map.js` `74e88d006b334959edc0305aa1a488eac27b4729277c6eee72edaf4d7b24feb9`, `jobs_geo.js` `4ea740136867f157343744055f370c964e25f3b7ed4e9abafdf612d5af96ebb3`, `portal.html` `1ae3b0db69189301012e90bc360841f8ac822c72543419dbec08214d3fa446a1`, `dashboard_auth.py` `9718b2a8257dec7f79275df10801449ab3100d76d46c67053866b223b15c8731`. Loopback `GET /portal` 200, body contains `map-toggle` and `/jobs_map.js`. `GET /jobs_map.js?v=jobs-map-1` contains `tile.openstreetmap.org` and not `cartocdn`. CSP contains `tile.openstreetmap.org` and not `cartocdn`. Backup `/tmp/map-bak-20261203`.

Upgrade path: extend `jobs_geo.js` city table, or check in a local city cache. Do not add a paid geocoder or a CARTO key without approval. If OSM tile volume grows, self-host tiles or PMTiles. Dark themes invert the OSM tile pane; light and off-white use the tiles as published.

## Addendum

2026-12-03T19:37-05:00 — Tile URL tightened to the exact OSMF policy form `https://tile.openstreetmap.org/{z}/{x}/{y}.png` (no `{s}` subdomain). CARTO is what painted "API KEY REQUIRED": since 25 Sep 2026 their raster basemaps at `basemaps.cartocdn.com` serve that notice unless `?key=` is present (docs: https://docs.carto.com/faqs/carto-basemaps). No key was added. Mac and Pi `jobs_map.js` sha256 `928bc37cddbe4c6305f2e284f7505d421c65e75e88b661c12daf20fcbbcc4c23`. Pi CSP `img-src` allows `https://tile.openstreetmap.org` and does not allow CARTO. `node dashboard/test_jobs_map.js` after that edit: `checks 46 bulk_ms 13`. Patterns borrowed, not copied wholesale: OSMF tile policy URL and attribution; Leaflet.markercluster realworld example (OSM tiles + `addLayers` into a cluster group). Dark themes invert only the tile pane.
