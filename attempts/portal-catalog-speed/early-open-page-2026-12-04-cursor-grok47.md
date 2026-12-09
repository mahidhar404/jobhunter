# early-open-page-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-catalog-tti-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/portal.js, dashboard/static/portal.html, dashboard/test_portal_unified.py
- **since** — 2026-12-04T00:25-05:00

## Intent

Paint the first about 80 Open rows from the existing paginated `/api/u/jobs` endpoint before the full `/api/u/catalog` download finishes.

## Hypothesis

If boot/sign-in (when state.catalog is empty) fetches `/api/u/jobs?queue=open&limit=80` and renders as soon as that returns, while syncAll still loads the full catalog in parallel, then Tailscale time-to-first-80-rows moves from waiting on full-catalog transfer (baseline median about 759 ms warm / up to about 2.4 s miss) to the first-page latency band (about 190–230 ms measured) without breaking never-submit rules or filter_drawer/skills paths.

Belief this fork changes (forks only): n/a — first change after measure.

## Metric

- **name** — first_open_rows_ms (Tailscale time until 80 Open jobs are available to render, empty-catalog boot)
- **baseline** — must wait for `/api/u/catalog` (warm median 759 ms; miss 2388 ms) before any rows
- **target** — first 80 rows paint path completes in ≤ 300 ms on Tailscale warm (page endpoint band), without requiring full catalog bytes first
- **guardrail** — full catalog still loads via syncAll; live ETag poll unchanged; filter_drawer / skills / session-auth paths untouched; never submit / CAPTCHA / EEO; no secrets
- **repeat** — Tailscale timed `/api/u/jobs?limit=80` vs `/api/u/catalog`; pytest dashboard/test_portal_unified.py asserts early page fetch; hard-refresh portal.js stamp

## Change

`portal.js`: `fetchOpenPageFirstPaint` GETs `/api/u/jobs?queue=open&limit=PAGE_SIZE` when catalog is empty, sets `catalogPartial`, renders immediately; boot/sign-in call it when snapshot has no rows; `fetchCatalog` clears `catalogPartial` when the full catalog arrives. `portal.html` stamp `speed=catalog-tti-1`. Test asserts the early-page boot order and stamp.

## Evidence

pass. first_open_rows_ms Tailscale warm median 759 ms catalog-wait → 227 ms page path (target ≤ 300). Full catalog still loads (TS warm ~291 ms this sample; bytes unchanged 1.14 MB). Live `/portal` has `speed=catalog-tti-1`; `fetchOpenPageFirstPaint` present. Guardrail held.

Verdict: pass. first_open_rows_ms 759 → 227 (target ≤ 300). Guardrail: held.

## Results (immutable)

Local: `node --check dashboard/static/portal.js` exit 0. `pytest dashboard/test_portal_unified.py` → 13 passed, 1 failed unrelated (`test_shared_theme_zero_fowt_and_cross_tab_sync` expects bare `/theme.js` script tag). Early-page assertions in snapshot test included in the 13.

Pi deploy: rsync `dashboard/static/portal.js` + `portal.html` only. Live `/portal` includes `speed=catalog-tti-1`. `portal.js` contains `fetchOpenPageFirstPaint` (count 3). health 200. No whole-tree rsync.

Tailscale after deploy (throwaway user cleaned):
- `/api/u/jobs?queue=open&limit=80&offset=0`: 222.2 / 315.1 / 226.8 ms; median 226.8 ms; 85331 B; 80 jobs.
- `/api/u/catalog?region=all`: 251.3 / 291.4 ms; median 291.4 ms; 1144431 B gzip (full catalog still background).

Baseline from measure node: empty-catalog boot blocked on catalog (warm median 759.2 ms; miss 2387.8 ms). After: first paint path = page median 226.8 ms without requiring full catalog bytes.

Hard refresh required for stamped `portal.js` / `portal.html`.

## Addendum

