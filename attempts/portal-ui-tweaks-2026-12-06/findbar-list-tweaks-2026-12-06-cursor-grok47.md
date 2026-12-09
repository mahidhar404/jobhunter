# findbar-list-tweaks-2026-12-06-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/portal.css, dashboard/static/portal.html, dashboard/static/portal_extras.css, dashboard/static/portal.js, dashboard/test_portal_extras.js
- **since** — 2026-12-06T09:16-05:00

## Intent

Ship Yogesh's five /portal UI tweaks: icon-only smaller Filters button, wider search input, wider Open list column, no blue edge on unselected rows, blue (not orange) border on the selected row.

## Hypothesis

If the portal-scoped CSS overrides in `portal.css` (findbar button 32×32 icon, list column 300→340px / 260→290px at ≤1100px, selected row `border-color: var(--blue)`), the inline SVG funnel in `portal.html`, and `portal_extras.css` `.job-row.is-new` inset set to `transparent` are applied, then the five measured values below hit their targets without changing row height or breaking the existing JS tests.

Belief this fork changes (forks only): n/a — root.

## Metric

Measured with Playwright (Chromium, 1440×900) on `dashboard/portal_standalone.py` serving a fixture `jobs.db` in `/tmp` and a dummy `@example.test` account in a `/tmp` portal DB (no real data, no prod).

- **name** — five layout/colour observations + row height
  1. Filters toggle box (w×h px) and visible text
  2. Search input width (px)
  3. `#queue-pane` width (px)
  4. Unselected `.job-row` (incl. `.is-new`) left-edge colour: computed `box-shadow` + `border-left-color`
  5. Selected `.job-row` border colour vs theme `--blue` / `--orange`
  6. Guardrail: unselected and selected row heights (px) unchanged
- **baseline** — this node measures the baseline before the change (Results § Baseline)
- **target** — (1) ≤ 32×32 and ≥ 32×32, no visible text, `aria-label`/`title` start with "Filters", funnel SVG present, `.has-active` shows a dot; (2) search input ≥ baseline × 1.10; (3) queue pane +10–15% (300→340 at 1440); (4) no blue on unselected rows (box-shadow colour transparent, no blue border); (5) selected border = theme `--blue` on a dark (classic) and a light (light) theme; one row on desktop at 1280/1440/1920 (Filters top within 8px of search top, Δy ≤ 8)
- **guardrail** — row heights identical before/after; `node dashboard/test_list_search.js`, `node dashboard/test_portal_extras.js`, `node dashboard/test_filter_drawer.js`, `node dashboard/test_jobs_map.js` pass; `node --check` on changed JS; ≤900px narrow layout still single column; never-submit / no PII untouched (CSS/markup only)
- **repeat** — `/tmp/portal-ui-tweaks/measure.py` (Playwright script described in Results) against `portal_standalone.py --jobs-db /tmp/portal-ui-tweaks/jobs.db --portal-db /tmp/portal-ui-tweaks/user_portal.db --port 8791`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

- `dashboard/static/portal.css`
  - `#portal-app .ops-body` columns `300px 1fr` → `340px 1fr`; `@media (max-width: 1100px)` `260px` → `290px` (≤900px single-column rule untouched).
  - New `#portal-app #jh-findbar .filters-toggle` block (specificity 2,1,0 beats `list_search.css` 1,2,1): 32×32, `padding: 0`, `align-self: flex-end; margin-bottom: 1px` (centres on the input, stays on the input line when operator chips show); `.filters-toggle-icon` display block; `.filters-toggle-label` `display: none` (portal.js still paints it; `title`/`aria-label` carry "Filters · N"); `:focus-visible` 2px `var(--blue)` outline; `.has-active::after` 7px `var(--blue)` dot top-right.
  - New `#portal-app .job-row.selected { border-color: var(--blue, #3b9eff) }` (overrides `omnidex-shell.css` `.job-row.selected` / `.job-row.nested.selected` `border: 1px solid var(--orange)`; deleted-theme red rule 1,3,0 still wins) + `html[data-theme="umber"]` override `#5eb0ff` because umber maps `--blue` to amber `#e2a84a`.
- `dashboard/static/portal_extras.css` — `#portal-app .job-row.is-new` `box-shadow: inset 3px 0 0 var(--blue, #6ea8fe)` → `inset 3px 0 0 transparent` (source of the blue left stripe on every row newer than the last-visit mark).
- `dashboard/static/portal.html` — `#filters-toggle` gets `aria-label="Filters" title="Filters"` + inline 16px SVG funnel (`aria-hidden`); portal.css stamp `+&findbar=findbar-icon-1&list=list-panel-1`; portal.js stamp `+&edge=row-edge-1`.
- `dashboard/static/portal.js` — loader stamp `portal_extras.css?v=new-since-1` → `?v=new-since-1&edge=row-edge-1` (only change; keeps `test_portal_extras.js` substring assertion valid, so that test file was not edited).
- Not touched: `list_search.css/js` (its stamp lives in `list_search.js` + generated `filters_snapshot.js`, so overrides went in portal.css), `omnidex-shell.css` (shared with OmniDex and differs Mac vs Pi), row padding/heights, the 8px `.status-rail.open` blue status dot.

## Evidence

Verdict: pass. Filters 59.1×38 "Filters" → 32×32 icon-only; search input 215.9 → 283 px (+31%; target ≥ +10%); queue pane 300 → 340 px (+13.3%; ≤1100px 260 → 290, +11.5%); unselected `.is-new` edge `rgb(59,158,255) 3px inset` → `rgba(0,0,0,0)`; selected border orange `rgb(232,145,58)` / light `rgb(162,59,0)` → theme blue `rgb(59,158,255)` / light `rgb(9,78,214)` / umber `rgb(94,176,255)`. Guardrail: held (row heights 97.2 / 98.2 px unchanged; JS tests pass; one row Δmid ≤ 0.6 px at 1024/1280/1440/1920; 800px single column).

## Results (immutable)

Setup: fixture `jobs.db` (60 dummy "Fixture AI" rows, revision 990612) + dummy `uitweaks@example.test` account in `/tmp/portal-ui-tweaks/`, served by `dashboard/portal_standalone.py --port 8791` on the Mac; system Chrome headless via Playwright (`/tmp/portal-ui-tweaks/measure.py`, `extra.py`). Script clicks "Skip setup", selects row 2, forces `is-new` on an unselected row to read its computed style, forces `has-active` on the toggle to read `::after`. Fixture catalog snapshot `data/portal_catalog_snap/r990612-*` trashed afterwards; server stopped.

Pre-check: Mac vs Pi sha256 identical for portal.html/css/js, portal_extras.css, list_search.css/js, filter_drawer.css, theme.css (omnidex-shell.css differs; not touched). Re-checked identical right before deploy.

Baseline (before change):

| width/theme | Filters w×h, text | search px | queue px | dossier px | findbar h | row h unsel/sel | is-new edge | selected border |
|---|---|---|---|---|---|---|---|---|
| 1280 classic | 59.1×38 "Filters" | 215.9 | 300 | 980 | 55 | 97.2 / 98.2 | rgb(59,158,255) 3px inset | 1px rgb(232,145,58) |
| 1440 classic | 59.1×38 "Filters" | 215.9 | 300 | 1140 | 55 | 97.2 / 98.2 | rgb(59,158,255) 3px inset | 1px rgb(232,145,58) |
| 1440 light | 59.1×38 "Filters" | 215.9 | 300 | 1140 | 55 | 97.2 / 98.2 | rgb(9,78,214) 3px inset | 1px rgb(162,59,0) |
| 1920 classic | 59.1×38 "Filters" | 215.9 | 300 | 1620 | 55 | 97.2 / 98.2 | rgb(59,158,255) 3px inset | 1px rgb(232,145,58) |
| 800 classic | 59.1×38 | 712.9 | 800 (1 col) | — | — | — | — | — |

After (final, margin-bottom 1px):

| width/theme | Filters w×h, text | search px | queue px | dossier px | findbar h | row h unsel/sel | is-new edge | selected border | Δ mid toggle vs search |
|---|---|---|---|---|---|---|---|---|---|
| 1280 classic | 32×32 "" svg | 283 | 340 | 940 | 51.8 | 97.2 / 98.2 | rgba(0,0,0,0) 3px inset | 1px rgb(59,158,255) | 0.6 |
| 1440 classic | 32×32 "" svg | 283 | 340 | 1100 | 51.8 | 97.2 / 98.2 | rgba(0,0,0,0) | 1px rgb(59,158,255) | 0.6 |
| 1440 light | 32×32 "" svg | 283 | 340 | 1100 | 51.8 | 97.2 / 98.2 | rgba(0,0,0,0) | 1px rgb(9,78,214) | 0.6 |
| 1920 classic | 32×32 "" svg | 283 | 340 | 1580 | 51.8 | 97.2 / 98.2 | rgba(0,0,0,0) | 1px rgb(59,158,255) | 0.6 |
| 1024 classic | 32×32 | 233 | 290 | 734 | — | — | — | rgb(59,158,255) | 0.4 |
| 1440 umber | 32×32 | 283 | 340 | 1100 | — | — | — | rgb(94,176,255) (theme --blue #e2a84a) | 0.4 |
| 1440 dim | 32×32 | 283 | 340 | 1100 | — | — | — | rgb(94,176,255) | 0.4 |
| 1440 paper | 32×32 | 283 | 340 | 1100 | — | — | — | rgb(26,79,140) | 0.4 |
| 800 classic | 32×32 | 740 | 800 (1 col) | — | — | — | — | — | ~1 |

Toggle: `aria-label`/`title` = "Filters" (portal.js repaints to "Filters · N" when filters are active); `.has-active::after` = 7×7 px dot, background = theme blue. Findbar height 55 → 51.8 px because the 38px button no longer sets the line height (rows untouched). Search growth split: ~27 px from the smaller button (+12.5%) and ~40 px from the wider pane.

Screenshots (1440 wide, queue pane + detail edge, row 2 selected): `/tmp/portal-ui-tweaks/baseline-1440-classic.png`, `baseline-1440-light.png`, `after-1440-classic.png`, `after-1440-light.png`, `after-1440-umber.png`, `after-800-classic.png`.

Tests (repo root):
- `node --check dashboard/static/portal.js` → ok
- `node dashboard/test_list_search.js` → pass 51
- `node dashboard/test_portal_extras.js` → portal extras ok
- `node dashboard/test_filter_drawer.js` → pass 23
- `node dashboard/test_jobs_map.js` → checks 80
- `.venv/bin/python3 -m pytest -q dashboard/test_portal_detail_parity.py` → 4 passed
- `.venv/bin/python3 -m pytest -q dashboard/test_portal_unified.py dashboard/test_portal_b.py dashboard/test_portal_audit_api.py dashboard/test_portal_account_safety.py` → 39 passed

Deploy (Tailscale `yoges@100.126.51.72`, key `~/.ssh/jobhunter_pi`):
- Backup → `/home/yoges/job-hunter-staging/backup-pre-ui-tweaks-2026-12-06/` (portal.html 0fee31e2…, portal.css 22be8ca5…, portal.js 6c011ae1…, portal_extras.css 1340ba88…).
- scp 4 files → `/home/yoges/job-hunter-staging/dashboard/static/`. Mac == Pi sha256: portal.html `5b70f4c3f42cf524740b00fa7f93bb7a61b1d264c82f4e14e03d4d9e08ce2bf2`, portal.css `1e97bdc6de2aeb2119226832435d19ce08b52caa125e2949a1a01d7151cc382b`, portal.js `1c2130f225d5db6aadbfe686ee3ce76749c670796ef59e6ed833ecd1dfcc937a`, portal_extras.css `92db4a4aeb398ad7a00dac54ca15d39cdae04de6e4ba3b6e85e57cfaa53069af`.
- Pi `curl http://127.0.0.1:8788/portal` → 200; stamps present: findbar-icon-1, list-panel-1, row-edge-1, detail-meta-1, new-since-1, findbar-chips-1, list-search-7; `filters-toggle-icon` present. Served portal.css has `340px 1fr`; portal_extras.css has `inset 3px 0 0 transparent`; portal.js has `edge=row-edge-1`.
- Pi `/api/u/auth/me` no cookie → 401. Mac `https://orangepizero3w.tail393012.ts.net/portal` → 200 with new stamps.
- `jobhunter-prod.service` active; no restart. No rsync; skills_extract.js and job-age-cap not deployed.

Claim note: stale open claims from other owner tokens still list some of these paths (`cursor:portal-parity` `thorough-fix-2026-12-01-grok`, `cursor:grok47-audit-ui` `fix-findbar-onerow-2026-12-04-…`). Both are from finished multitask sessions on 12-01 / 12-04, later `cursor:grok47` nodes already shipped edits over them, and `git status` showed no foreign in-flight edits. I proceeded and did not touch their node docs.

## Addendum

