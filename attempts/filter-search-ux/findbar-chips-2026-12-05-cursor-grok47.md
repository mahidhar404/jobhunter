# findbar-chips-2026-12-05-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — findbar-restore-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/list_search.js, dashboard/static/list_search.css, dashboard/test_list_search.js, dashboard/static/filters_snapshot.js, dashboard/static/portal.html, dashboard/static/portal.js, dashboard/static/app.js, dashboard/static/omnidex-shell.css
- **since** — 2026-12-05T11:07-05:00

## Intent

Ship the locked sticky Search|Filters findbar with removable operator chips so committed `company:` / `title:` / `location:` / `tag:` / `source:` constraints leave the text field short while free text and typeahead keep working.

## Hypothesis

If committed CHIP_OPS peel into removable chips beside the input, composed query drives ranking, Filters stays same-height quiet outline with `Filters · N`/dot when active, stamps bump to `list-search-7` / `findbar-chips-1`, and tests cover peel/compose/remove, then `node dashboard/test_list_search.js` moves from 41 to ≥48 without paid search, without moving Map into the findbar, and without breaking blaze debounce / typeahead / never-submit rules.

Belief this fork changes (forks only): n/a — root of approved UX polish after findbar-restore.

## Metric

- **name** — chip + findbar assertions in `node dashboard/test_list_search.js`; cache stamps `list-search-7` + `findbar-chips-1`; Map stays out of findbar
- **baseline** — 41 assertions; stamp `list-search-6`; ops stay inline in the text field
- **target** — ≥48 assertions; stamp `list-search-7`; peel/compose/remove covered; Filters quiet same-row; Pi deploy if reachable (bundle detail-meta-1 + new-since-1)
- **guardrail** — never submit / CAPTCHA / EEO / dummy autofill only; no paid search API; typeahead + blaze debounce held; `#map-toggle` not in `#jh-findbar`
- **repeat** — `node dashboard/test_list_search.js`; Pi curl stamps when online; hard-refresh `/portal`

## Change

1. `list_search.js` — peel/compose CHIP_OPS (`company`/`title`/`location`/`tag`/`source`); removable `#jh-op-chips`; typeahead kinds become chips; title tooltip for composed/clipped query; stamp `list-search-7` / `findbar-chips-1`; Map still restored to `#mission-stats` if stranded.
2. `list_search.css` — op-chip chrome; quiet same-height Filters; search grows in the list column; phone keeps one row.
3. `portal.js` / `app.js` — `__jhSearchQuery` / `__jhSearchSetQuery` for composed ranking; Filters label `Filters` / `Filters · N`.
4. `filters_snapshot.js` / `portal.html` / `omnidex-shell.css` — cache `list-search-7` / `findbar-chips-1`; quiet Filters shell; keeps `meta=detail-meta-1` + `banner=new-since-1`.
5. `test_list_search.js` — peel/compose/remove/suggest→chip asserts; 41→51.

## Evidence

Verdict: pass. assertions 41 → 51 (target ≥48). stamp list-search-7 + findbar-chips-1. Guardrail: held. Pi deploy: no (offline).

## Results (immutable)

Mac 2026-12-05T11:07-05:00:

```
node dashboard/test_list_search.js → pass 51
node dashboard/test_filter_drawer.js → pass 23
node dashboard/test_portal_extras.js → portal extras ok
.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py -q → 4 passed
```

Chip examples (peel/compose):
- `company:Stripe remote ` → chip `company:Stripe` + free `remote`
- `title:"ML Engineer"` (Enter) → chip `title:ML Engineer`
- typeahead company Notion → chip `company:Notion`
- typeahead skill Python → chip `tag:Python`
- `location:Austin` + `tag:python` (force) → two chips
- chip × removes that constraint and refilters via composed query

Stamps on disk: `list-search-7`, `findbar-chips-1`, `detail-meta-1`, `new-since-1`.

Pi deploy retry:
```
tailscale: orangepizero3w active; relay "mia"; offline, last seen 1d ago
ping 100.126.51.72 → 100% loss
ssh orangepi → Operation timed out
```

Ready scp when Pi is up:
```
scp dashboard/static/list_search.{js,css} dashboard/static/filters_snapshot.js \
  dashboard/static/portal.{js,css,html} dashboard/static/portal_extras.{js,css} \
  dashboard/static/app.js dashboard/static/omnidex-shell.css \
  orangepi:/home/yoges/job-hunter-staging/dashboard/static/
```

Hard-refresh: `https://orangepizero3w.tail393012.ts.net/portal` (Cmd/Ctrl-Shift-R) once Pi is back — need `suggest=list-search-7` + `findbar=findbar-chips-1` (+ bundled `meta=detail-meta-1`, `banner=new-since-1`).

## Addendum
