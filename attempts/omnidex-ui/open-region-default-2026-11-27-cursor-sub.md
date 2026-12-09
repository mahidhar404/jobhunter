# open-region-default-2026-11-27-cursor-sub

- **owner** — cursor:sub
- **parent** — dashboard-regression-2026-11-27-cursor-sub
- **type** — change
- **files** — dashboard/static/app.js
- **since** — 2026-11-27T05:14-05:00

## Intent

Open queue shows India jobs by default when `discover_india` is on (`regionFilter` All).

## Evidence

pass. Mac JS tests; Pi app.js deploy; health 200 integrity_ok.

## Results (immutable)

`defaultOpenRegionFilter()` → `""` when india enabled else `"us"`; Open family defaults + runtime status bump off stale US-only; Today preset still US.