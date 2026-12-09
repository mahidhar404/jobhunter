# measure-scorecard-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — attempts/session-ask-scorecard.md, attempts/session-ask-scorecard/SCORECARD.md, memory/2026-12-04.md
- **since** — 2026-12-04T00:10-05:00

## Intent

Record which Yogesh asks are done, partial, missing, or blocked-by-peer on Mac and Pi.

## Hypothesis

If each ask is checked on disk (feature marker) and on Pi (HTTP 200 + matching md5 or cache query), then the scorecard lists a status and how-to-see for every ask without editing product code.

Belief this fork changes (forks only): n/a — root

## Metric

- **name** — asks scored
- **baseline** — this node is the baseline
- **target** — every named ask has done / partial / missing / blocked-by-peer plus how-to-see
- **guardrail** — read-only product paths on this node; never-submit
- **repeat** — compare Mac/Pi md5 for portal static assets; `curl -sI https://orangepizero3w.tail393012.ts.net/portal`; grep `?v=` in served `/portal`

## Change

none

## Evidence

Verdict: pass. Asks scored 18/18 with status. Guardrail: held (docs only).

## Results (immutable)

2026-12-04 measure on Mac + Pi (`https://orangepizero3w.tail393012.ts.net/portal` → 200).

Mac md5 matched Pi for: jd_format.js, skills_extract.js, theme.css, theme.js, jobs_map.js, list_search.js, portal_extras.js, portal.html, portal.js, catalog_tags.js.

Live shell queries: themes-color-2, skills-tags-5, jd-links-1, jobs-map-3, user-centric-3, source-chips-1, live=portal-live-2; onboarding injected; list_search via filters_snapshot document.write.

Scorecard written to `attempts/session-ask-scorecard/SCORECARD.md`. Free gap named: per-job Files buried under Similar/Notes. Visual Filters missing; leave to peer. Map closed at jobs-map-3. Extras tuck claim closed.

## Addendum
