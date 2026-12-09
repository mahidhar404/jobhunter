# Portal efficiency / waste audit

- **question** — Which portal client wastes (double catalog, skills walks, syncAll storms, dead listeners, large reflows, console errors) are still live after blaze-2/4, and can safe cuts land without regressing those stamps?
- **success** — waste_cuts_bundle: each named waste has a before number and after cut or reject; blaze-2/4 markers + page-first/idle-extras/stamp-poll behaviors held; Pi serves new stamp
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; do not print secrets; do not regress blaze-2/4 (page-first paint, idle extras, stamp live poll, retained HTML markers); surgical Pi rsync only
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-04T12:26:00Z` **open** `cursor:grok47-audit-eff` node `measure-waste-2026-12-04-cursor-grok47-audit-eff` parent `none` files: `none`
- `2026-12-04T12:28:00Z` **closed** `cursor:grok47-audit-eff` node `measure-waste-2026-12-04-cursor-grok47-audit-eff` evidence `pass`
- `2026-12-04T12:28:10Z` **open** `cursor:grok47-audit-eff` node `cut-safe-waste-2026-12-04-cursor-grok47-audit-eff` parent `measure-waste-2026-12-04-cursor-grok47-audit-eff` files: `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/filter_drawer.js`, `dashboard/test_portal_unified.py`, `dashboard/test_filter_drawer.js`
- `2026-12-04T12:29:30Z` **closed** `cursor:grok47-audit-eff` node `cut-safe-waste-2026-12-04-cursor-grok47-audit-eff` evidence `pass`

## measure-waste-2026-12-04-cursor-grok47-audit-eff

- **status** — closed
- **owner** — cursor:grok47-audit-eff
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Quantify residual portal waste so safe cuts have a before number.
- **hypothesis** — If we statically + microbench portal.js / filter_drawer.js for double catalog flight, ungated harvestSkills, refreshRegion-every-render, dead posted-filter, JD-load full list render, and syncAll callers, then the ranked safe-cut list is actionable without shipping yet.
- **metric** — waste_baseline; unit multi-metric counts + ms; baseline this node; target documented report; guardrail change=none
- **change** — none
- **evidence** — pass — ranked table in node Results (double catalog flight, ungated harvest 2.35ms/8k, JD full render, region every render, dead posted-filter)
- **results** — `attempts/portal-audit-efficiency/measure-waste-2026-12-04-cursor-grok47-audit-eff.md` section Results
- **documents** — `attempts/portal-audit-efficiency/measure-waste-2026-12-04-cursor-grok47-audit-eff.md`

## cut-safe-waste-2026-12-04-cursor-grok47-audit-eff

- **status** — closed
- **owner** — cursor:grok47-audit-eff
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/filter_drawer.js`, `dashboard/static/filters_snapshot.js`, `dashboard/test_portal_unified.py`, `dashboard/test_filter_drawer.js`
- **parent** — measure-waste-2026-12-04-cursor-grok47-audit-eff
- **type** — change
- **intent** — Ship safe waste cuts with before→after evidence; keep blaze-2/4.
- **hypothesis** — If we share catalog fetch flight, gate harvestSkills, detail-only JD rebind, cache region refresh, fix date-filter listener, and cache portalWorkMode once per row, then waste needles drop vs measure baseline without breaking blaze-2/4 page-first/idle-extras/stamp-poll.
- **metric** — waste_cuts_bundle; baseline measure table; target catalogFlight present + harvest gated + no JD full render + region cached + posted-filter gone + Pi stamp; guardrail blaze-2/4 markers + behaviors
- **change** — catalogFlight; harvestKey gate; renderDetail on JD load; regionFilterKey; date-filter listener; portalWorkMode×1; filter-drawer-5; Pi eff-1
- **evidence** — pass — needles met; tests 2+8+23; Pi MD5 match; `/portal` eff-1 + blaze-4 + guard=blaze-2
- **results** — `attempts/portal-audit-efficiency/cut-safe-waste-2026-12-04-cursor-grok47-audit-eff.md` section Results
- **documents** — `attempts/portal-audit-efficiency/cut-safe-waste-2026-12-04-cursor-grok47-audit-eff.md`

## Stopped

- 2026-12-04 — done — waste_cuts_bundle met; blaze-2/4 retained; Pi eff-1 live — hard-refresh

