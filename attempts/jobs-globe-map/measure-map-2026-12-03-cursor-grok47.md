# measure-map-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T19:21-05:00

## Intent

Record whether the Open chrome can already plot jobs, and which location fields exist.

## Hypothesis

If the portal toolbar and catalog projection are read, then map controls are 0 and coordinate fields are 0, without breaking never-submit.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — map controls and coordinate fields
- **baseline** — this node is the baseline
- **target** — a named gap (counts, not a fix)
- **guardrail** — read-only; never submit
- **repeat** — search `dashboard/static/portal.html` for `map-toggle`; search `dashboard/portal_catalog.py` catalog SELECT for `latitude` / `longitude`

## Change

none

## Evidence

pass. Map controls 0. Coordinate fields 0.

Verdict: pass. map controls 0 → 0 and coordinate fields 0 → 0 (target a named gap). Guardrail: held.

## Results (immutable)

Read-only inspection before the map edit.

- `dashboard/static/portal.html` toolbar has `#filters-toggle` and no `#map-toggle`. Count of `map-toggle`: 0.
- `dashboard/static/index.html` list toolbar has Filters and Empty deleted, and no map button.
- `dashboard/portal_catalog.py` slim catalog SELECT reads `location` and `json_extract(payload_json, '$.region')`. It does not read latitude or longitude. Count of coordinate columns in that projection: 0.
- Bottleneck: there is no map surface, and placement has to come from the location string or the region stamp. An offline city/country table is the v1 source. Jobs that miss it must stay unlocated.

## Addendum
