# residual-url-fallback-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — open
- **parent** — fix-source-chip-click-2026-12-03-cursor-grok47
- **type** — fork
- **files** — `dashboard/static/catalog_tags.js`, `dashboard/test_catalog_tags.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/static/app.js`
- **since** — 2026-12-04T00:14-05:00

## Intent

Every named source chip resolves an http(s) URL when the job has one, including multi-source rows with no host match.

## Hypothesis

If `sourceUrlForName` tries host match, then path/query heuristics, then the primary listing URL for every named source (not only single-source rows), then multi-URL unmatched names stop rendering as dead chips and become real `<a target=_blank>` anchors, without breaking never-submit or the apply Brave opener.

Belief this fork changes: We were wrong that multi-source jobs should leave unmatched names empty; a listing URL (or path hit) is enough to keep the chip clickable.

## Metric

- **name** — residual source URL cases (count of named sources that resolve)
- **baseline** — expresskaam among `[expresskaam, greenhouse]` with only a greenhouse URL returns `""` (dead chip); path-only source tokens do not match
- **target** — that expresskaam resolves to the listing URL; a path/query heuristic resolves when host does not; a job with zero http URLs stays a titled dead span; render stays real `<a target="_blank">` when URL exists
- **guardrail** — apply anchors still use `data-open-brave`; never-submit; do not edit portal.js filter drawer or jd_format.js
- **repeat** — `node dashboard/test_catalog_tags.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`sourceUrlForName` now: host match → path/query heuristic → `primaryListingUrl` for every named source (dropped the multi-source empty return). Cache-bust `source-chips-2` on portal.html / index.html. Portal list and OmniDex already call `sourceChipModels` / `renderSourceChip`; no portal.js filter drawer or jd_format edits; app.js needs no code change.

## Evidence

pass. Residual cases 4/4 resolve when a URL exists; zero-URL stays dead. `node dashboard/test_catalog_tags.js` OK. Pi serves `source-chips-2`. Guardrail: held.

Verdict: pass. residual source URL cases baseline dead/`""` → 4 resolve + 1 dead titled span (target met). Guardrail: held.

## Results (immutable)

Before (pre-change probe of the same fixtures):

| case | url | chip |
|---|---|---|
| multi unmatched expresskaam | `""` | `<span dead>` |
| many urls no host match | `""` | `<span dead>` |
| path `/expresskaam/` | would miss host → `""` under multi-source rule | dead |
| zero urls | `""` | dead titled span |

After (`node` probe of shipped `catalog_tags.js`):

| case | url | chip |
|---|---|---|
| multi unmatched expresskaam | `https://boards.greenhouse.io/acme/jobs/1` | `<a target=_blank>` |
| many urls no host match | `https://careers.acme.com/jobs/1` | `<a target=_blank>` |
| path heuristic | `https://careers.acme.com/expresskaam/jobs/1` | `<a target=_blank>` |
| query `utm_source=linkedin` | that URL | `<a target=_blank>` |
| zero urls | `""` | `<span dead>` title set |
| host match ashby | ashby URL preferred over listing | `<a target=_blank>` |

`node dashboard/test_catalog_tags.js` → `OK test_catalog_tags.js`.

Pi: backup `/home/yoges/backup-source-chips-20261204`. Rsynced `catalog_tags.js`, `portal.html`, `index.html`. `systemctl --user restart jobhunter-prod.service` → `active`. `GET /portal` references `catalog_tags.js?v=source-chips-2` and `chips=source-chips-2`. Served body contains `pathHeuristicUrl` and listing fallback in `sourceUrlForName`. Did not edit portal.js or jd_format.js. Apply `data-open-brave` path in app.js untouched.

## Addendum
