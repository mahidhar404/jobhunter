# Portal adversarial UI/UX audit

- **question** — Which portal UI/UX bugs/glitches/non-working cases remain on Pi `/portal` across findbar, typeahead, Filters, density, header, themes, JD, skills, Files, keyboard, empty states, narrow width, and map — and can they be fixed without thrashing the session scorecard?
- **success** — named coverage checks scored; blockers fixed or residual listed; fixed_count / residual_count recorded; Pi stamps hard-refresh verified
- **guardrails** — never submit; never CAPTCHA; never guess EEO; dummy portal account only (no real PII); do not edit `attempts/session-ask-scorecard/SCORECARD.md` or thrash open claim `finish-all-asks-2026-12-04-cursor-grok47` (823d3de8); surgical Pi deploy only; append findings to this graph
- **status** — solving

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-04T07:25-05:00` **open** `cursor:grok47-audit-ui` node `measure-adversarial-ui-2026-12-04-cursor-grok47-audit-ui` parent `none` files: `none`
- `2026-12-04T07:32-05:00` **closed** `cursor:grok47-audit-ui` node `measure-adversarial-ui-2026-12-04-cursor-grok47-audit-ui` evidence `partial`
- `2026-12-04T07:32-05:00` **open** `cursor:grok47-audit-ui` node `fix-findbar-onerow-2026-12-04-cursor-grok47-audit-ui` parent `measure-adversarial-ui-2026-12-04-cursor-grok47-audit-ui` files: `dashboard/static/list_search.css`, `dashboard/static/list_search.js`, `dashboard/test_list_search.js`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.html`

## measure-adversarial-ui-2026-12-04-cursor-grok47-audit-ui

- **status** — closed
- **owner** — cursor:grok47-audit-ui
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Hard-refresh Pi portal and score adversarial coverage checks; name blockers without product edits.
- **hypothesis** — If we hard-refresh stamped Pi `/portal` assets and exercise the named coverage areas with a disposable portal account, then we get a scored issues baseline (pass/fail/partial per area) and zero or named blockers without product edits.
- **metric** — coverage_areas_scored, count of 13 named areas; baseline this node is the baseline; target 13/13 scored with blockers named; guardrail no SCORECARD edits, never-submit, dummy account only
- **change** — none
- **evidence** — partial, 13/13 scored; findbar one-row fail
- **results** — `attempts/portal-audit-ui/measure-adversarial-ui-2026-12-04-cursor-grok47-audit-ui.md` section Results
- **documents** — `attempts/portal-audit-ui/measure-adversarial-ui-2026-12-04-cursor-grok47-audit-ui.md`
- forked-by: `fix-findbar-onerow-2026-12-04-cursor-grok47-audit-ui`

## fix-findbar-onerow-2026-12-04-cursor-grok47-audit-ui

- **status** — open
- **owner** — cursor:grok47-audit-ui
- **files** — `dashboard/static/list_search.css`, `dashboard/static/list_search.js`, `dashboard/test_list_search.js`, `dashboard/static/filters_snapshot.js`, `dashboard/static/portal.html`
- **parent** — measure-adversarial-ui-2026-12-04-cursor-grok47-audit-ui
- **type** — change
- **intent** — Keep Search and Filters on one findbar row in the ~300px queue pane.
- **hypothesis** — If `#jh-findbar .list-search` uses `flex: 1 1 0%` (basis 0) instead of `1 1 auto`, then Search and Filters share one row (Δy≤8px) in a 300px pane while meta can still wrap, without breaking typeahead tests or map-in-header.
- **metric** — findbar_same_row; baseline stacked (Δy≈52); target Δy≤8 with search w>80; guardrail list_search tests pass; map stays in header
- **change** — pending
- **evidence** — pending
- **results** — `attempts/portal-audit-ui/fix-findbar-onerow-2026-12-04-cursor-grok47-audit-ui.md` section Results
- **documents** — `attempts/portal-audit-ui/fix-findbar-onerow-2026-12-04-cursor-grok47-audit-ui.md`

## Stopped

