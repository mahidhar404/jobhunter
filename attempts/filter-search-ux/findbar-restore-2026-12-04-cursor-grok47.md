# findbar-restore-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — suggest-typeahead-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/list_search.js, dashboard/static/list_search.css, dashboard/test_list_search.js, dashboard/static/filters_snapshot.js, dashboard/static/portal.html, dashboard/static/portal.js, dashboard/static/filter_drawer.js, dashboard/static/filter_drawer.css
- **since** — 2026-12-04T07:18-05:00

## Intent

Restore sticky findbar to Search + Filters side-by-side, keep the globe left of OPEN in the header, and keep Filters N jobs in sync with the loaded Open count.

## Hypothesis

If list_search stops moving `#map-toggle` into `#jh-findbar`, findbar CSS keeps search+Filters on one nowrap row (meta may wrap), filter_drawer stops stomping the portal job-count phrase, and stamps bump to `list-search-5` / `filter-drawer-4`, then layout matches the locked UX, Filters N tracks Open when the catalog is loaded, typeahead (`list-search-4` behavior) and filter-drawer-3 behavior still pass their tests, without paid search or never-submit violations.

Belief this fork changes (forks only): blaze/list_search wrongly treated Map as a findbar control and narrow CSS wrapped Filters under search; drawer MutationObserver fought the portal job count.

## Metric

- **name** — layout + count checks: (1) `#map-toggle` parent is `#mission-stats` not `#jh-findbar`; (2) Filters button and search share one findbar row (same offsetTop); (3) `node dashboard/test_list_search.js` stays ≥40; (4) `node dashboard/test_filter_drawer.js` stays ≥22; (5) Pi serves `list-search-5`
- **baseline** — broken: map in findbar, Filters under search, Filters · 0 jobs while Open thousands; tests 40 / 22; Pi `list-search-4`
- **target** — map in header; search|Filters one row; Filters N ≈ Open when catalog loaded; tests ≥40 / ≥22; Pi `list-search-5`
- **guardrail** — never submit / CAPTCHA / EEO; typeahead + filter drawer keep working; no paid search API; dummy autofill only
- **repeat** — `node dashboard/test_list_search.js`; `node dashboard/test_filter_drawer.js`; Pi `curl` HTML/static stamps; hard-refresh Tailscale `/portal`

## Change

1. `list_search.js` — stop moving `#map-toggle` into findbar; restore it to `#mission-stats` if stranded; placeholder shortened to `Search titles, companies, skills…`; stamp `list-search-5`.
2. `list_search.css` — search flex grows beside Filters (`flex: 1 1 auto` + Filters `nowrap`); drop findbar `.map-toggle` rules; hide empty meta row.
3. `filter_drawer.js` — remove MutationObserver that stomped portal `FILTERS · N jobs`; `syncToggleWord` skips when job count present; stamp `filter-drawer-4`.
4. `portal.js` — Filters visible count from active-queue `res.counts`; blaze-4 comment.
5. `portal.html` / `filters_snapshot.js` — cache bust `list-search-5`, `filter-drawer-4`, `blaze-4`, `findbar-row-1`.

## Evidence

Verdict: pass. map stays in header; search|Filters one-row CSS; tests 40/22; Pi serves list-search-5 + filter-drawer-4 + blaze-4. Guardrail: held.


## Results (immutable)

```
node dashboard/test_list_search.js → pass 40
node dashboard/test_filter_drawer.js → pass 22
Pi GET /portal → list-search-5, filter-drawer-4, blaze-4, findbar-row-1
Pi list_search.js STAMP=list-search-5; no appendChild(mapBtn) into findbar
Backup /tmp/backup-findbar-restore-20261204072027
```

Hard-refresh required: https://orangepizero3w.tail393012.ts.net/portal (Cmd/Ctrl-Shift-R). Cursor embedded browser can lag Pi — use Tailscale URL.

## Addendum
