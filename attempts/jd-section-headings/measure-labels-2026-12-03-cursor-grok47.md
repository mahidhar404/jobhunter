# measure-labels-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T06:40-05:00

## Intent

Record which section labels `formatJdHtml` already promotes, and which false friends it already leaves alone.

## Hypothesis

If no product code changes, glued `QualificationsWe` emits 0 headings, and the probed false-friend sentences emit 0 headings.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — headings on the glued fixture
- **baseline** — this node is the baseline
- **target** — a recorded count
- **guardrail** — no product edit
- **repeat** — node require of `dashboard/static/jd_format.js` `formatJdHtml` on the probe strings in Results

## Change

none

## Evidence

Verdict: pass. Glued Qualifications headings 0. False-friend probe headings 0. Guardrail: held.

## Results (immutable)

Probe of the pre-change formatter:

- `QualificationsWe are looking for a scientist who ships models.` headings 0
- `Our benefits package includes medical, dental, and vision coverage for the team.` headings 0
- `- Requirements gathering with stakeholders is part of the analyst job every week.` headings 0, list items 1
- `About us` on its own line headings 1
- `Equal Opportunity Employer` on its own line headings 1
- `Compensation`, `Location:`, `EEO`, `EOE`, and `Must have` on their own lines headings 0
- Greenhouse HTML via `renderStoredJdHtml` kept 1 heading and 2 list items

Own-line labels already in `STRONG_HEADERS` promote. Glued CamelCase and the short labels Compensation, Location, EEO, EOE, and Must have do not. The probed false friends do not promote.

## Addendum
