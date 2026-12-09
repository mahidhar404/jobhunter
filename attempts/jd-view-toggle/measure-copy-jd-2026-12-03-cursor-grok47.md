# measure-copy-jd-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T05:38-05:00

## Intent

Count description view modes beside Copy JD before adding any.

## Hypothesis

If no product code changes, the Copy JD toolbar exposes 0 view modes and the description body is only today's `formatJdHtml` / stored-HTML path.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — view modes beside Copy JD
- **baseline** — this node is the baseline
- **target** — a recorded count
- **guardrail** — no product edit
- **repeat** — search `dashboard/static/app.js`, `dashboard/static/portal.js`, and `dashboard/static/jd_format.js` for a description view control

## Change

none

## Evidence

Verdict: pass. view modes 0 (target: a recorded baseline). Guardrail: held.

## Results (immutable)

Searched on 2026-12-03 before any view-toggle edit.

`dashboard/static/app.js` `jdToolbarHtml` renders Fetch, `jdCopyButtonHtml` (icon button `id="jd-copy-btn"`, aria-label "Copy job description"), and Edit. No view mode control.

`dashboard/static/portal.js` `jdCopyButton` is the only description toolbar button (`data-act="copy-jd"`). `jdHtmlText` uses `renderStoredJdHtml` when a sidecar exists, otherwise `highlightJdPlain` / `formatJdHtml`.

`dashboard/static/jd_format.js` exports `formatJdHtml`, `highlightJdPlain`, `sanitizeJdHtml`, and `renderStoredJdHtml`. It has no view mode and no champion chain.

View modes beside Copy JD: 0. This node is the baseline.

## Addendum
