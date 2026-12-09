# soft-heading-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — discover-recall-2026-12-03-cursor-grok47
- **type** — change
- **files** — dashboard/static/skills_extract.js, dashboard/test_skills_extract.js, dashboard/static/index.html, dashboard/static/portal.html
- **since** — 2026-12-04T00:16-05:00

## Intent

Emit soft skills only from requirements-like headings so narrative fluff drops without moving tech recall or Detected.

## Hypothesis

If a soft skill is kept only when its line sits under a requirements-like heading and that line has a nearby skill cue or is a short list item, then soft emit on the 171-job sample moves from 0.415 to at most 0.25, held-out micro recall stays at least 0.967, the Flexon tool list is unchanged, and mean detected tags stay at most 3.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — soft emit rate
- **baseline** — 0.415 (71/171)
- **target** — at most 0.25
- **guardrail** — held-out micro recall ≥ 0.967; Flexon tool names unchanged; mean detected ≤ 3; never submit
- **repeat** — `node attempts/skills-recall-gap/audit.js /tmp/jh-skills-full.jsonl`; `node dashboard/test_skills_extract.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Soft skills are taken only from a short requirements, qualifications, must-have, or skills heading. The line must carry a nearby skill cue or be a comma/bullet list item. Free-floating “must” / “ability” sentences no longer qualify. Leadership-team, career-center, and git-collaboration lines stay out. Detected is unchanged.

## Evidence

pass. Soft emit 0.415 (71/171) → 0.246 (42/171). Held-out recall 0.967 (148/153) unchanged. Flexon tools unchanged. Mean detected 2.327. Deployed.

## Results (immutable)

2026-12-04T00:40-05:00. Same sample as the recall node: `node attempts/skills-recall-gap/audit.js /tmp/jh-skills-full.jsonl` (171 `jd_full.txt` jobs, 34 held out).

Soft emit 71/171 = 0.415 → 42/171 = 0.246 (target ≤ 0.25). Held-out micro recall 148/153 = 0.967 (guardrail ≥ 0.967). Python/SQL/AWS 214/214. Title-echo tags 0. Mean detected 2.327, max 5. Flexon names unchanged: REST, Guidewire ClaimCenter, Guidewire, ClaimCenter, Guidewire Cloud, Integration Gateway, SOAP, Agile, Scrum, Event-driven, On-premise.

`node dashboard/test_skills_extract.js` OK. `node dashboard/test_jd_highlight_colors.js` OK. A sentence with “must have excellent communication” and no requirements heading emits no soft tag. The Requirements fixture still emits Communication and Problem solving.

Deploy: Pi and public `GET /skills_extract.js?v=skills-tags-6` sha256 `002e12296f65d2b54655e486e9393ec7e8d1cd75edcdd1e5ff7620801b6f2df1`. Public `GET /portal` references `skills-tags-6`. Pi `index.html` script query bumped 5 → 6. No service restart. No jobs.db write. Portal filter UI and map were not edited.

## Addendum
