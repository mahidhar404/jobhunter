# Portal QA detail — JD / skills / chips / themes / files / extras / live poll

- **question** — Do Super/Current/Champion JD views, skills+Detected, source-chip clicks, all 11 themes with contrast, Files for this role, extras-in-Filters (not list strip), and live poll without logout all work on Pi portal?
- **success** — scorecard pass-rate from unknown (first node measures) to 7/7 named checks pass (blockers = 0); each check scored pass/fail/partial with evidence
- **guardrails** — never submit; never CAPTCHA; never guess EEO; dummy autofill only; no whole-dashboard rsync; do not rival peers’ open claims on jobs_map* / list_search* / filter_drawer*; load-efficient fixes only
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-04T07:12-05:00` **open** `cursor:grok47-qa3` node `measure-detail-qa-2026-12-04-grok47-qa3` parent `none` files: `none`
- `2026-12-04T07:15-05:00` **closed** `cursor:grok47-qa3` node `measure-detail-qa-2026-12-04-grok47-qa3` evidence `partial`
- `2026-12-04T07:15-05:00` **open** `cursor:grok47-qa3` node `fix-ensurebar-nested-2026-12-04-grok47-qa3` parent `measure-detail-qa-2026-12-04-grok47-qa3` files: `dashboard/static/portal_extras.js`, `dashboard/test_portal_extras.js`, `dashboard/static/portal.js`, `dashboard/static/portal.html`
- `2026-12-04T07:18-05:00` **closed** `cursor:grok47-qa3` node `fix-ensurebar-nested-2026-12-04-grok47-qa3` evidence `pass`

## measure-detail-qa-2026-12-04-grok47-qa3

- **status** — closed
- **owner** — cursor:grok47-qa3
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Score the seven detail/session QA checks on live Pi portal and name any blockers.
- **hypothesis** — If we hard-refresh stamped Pi assets and exercise the seven named checks, then we get a scored baseline scorecard and zero or named blockers without product edits.
- **metric** — checklist_pass_count, count of 7 named checks; baseline this node is the baseline; target ≥7/7 pass and 0 blockers; guardrail never-submit / no real PII / no rival peer files
- **change** — none
- **evidence** — partial. 6/7; Files blocked by ensureBar NotFoundError on nested filters-popover-actions.
- **results** — `attempts/portal-qa-detail/measure-detail-qa-2026-12-04-grok47-qa3.md` section Results
- **documents** — `attempts/portal-qa-detail/measure-detail-qa-2026-12-04-grok47-qa3.md`
- forked-by: `fix-ensurebar-nested-2026-12-04-grok47-qa3`

## fix-ensurebar-nested-2026-12-04-grok47-qa3

- **status** — closed
- **owner** — cursor:grok47-qa3
- **files** — `dashboard/static/portal_extras.js`, `dashboard/test_portal_extras.js`, `dashboard/static/portal.js`, `dashboard/static/portal.html`
- **parent** — measure-detail-qa-2026-12-04-grok47-qa3
- **type** — change
- **intent** — Unblock Files / detail extras by fixing nested Filters insertBefore and extras auth retry.
- **hypothesis** — If ensureBar inserts via anchor.parentNode and start clears latched authFailed, then afterRender paints Files and tests pass without never-submit regression.
- **metric** — files_heading_present + ensureBar_no_throw + extras_test; baseline Files absent; target Files present + test 0 + 7/7
- **change** — nested insertBefore; authFailed reset; test mock; cache list-density-6
- **evidence** — pass. Files heading present; test ok; 7/7.
- **results** — `attempts/portal-qa-detail/fix-ensurebar-nested-2026-12-04-grok47-qa3.md` section Results
- **documents** — `attempts/portal-qa-detail/fix-ensurebar-nested-2026-12-04-grok47-qa3.md`, `attempts/portal-qa-detail/SCORECARD.md`

## Stopped

- 2026-12-04 — done — success metric 7/7 met after ensureBar fix — see SCORECARD.md
