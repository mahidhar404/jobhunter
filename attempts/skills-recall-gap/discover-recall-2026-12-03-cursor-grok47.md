# discover-recall-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-recall-2026-12-03-cursor-grok47
- **type** — change
- **files** — dashboard/static/skills_extract.js, dashboard/test_skills_extract.js, dashboard/static/index.html, dashboard/static/portal.html, attempts/skills-recall-gap/audit.js, attempts/skills-recall-gap/REPORT.md
- **since** — 2026-12-03T19:21-05:00

## Intent

Raise tech-skill recall with a curated lexicon expansion and a grounded discovery pass that does not revive soft-skill or title-echo noise.

## Hypothesis

If `skills_extract.js` gains the train-supported tool names (support at least 2, not bare C) plus Guidewire, SOAP, and Integration Gateway, and a discovery pass copies unseen CamelCase, tech-context acronyms, product-suffix phrases, and cue-led spans from the description only, then held-out micro recall moves from 0.830 to at least 0.950, the Flexon fixture emits Guidewire ClaimCenter, SOAP, Agile, Scrum, and Integration Gateway and does not emit data engineer, soft emit rate stays at or below 0.415, and mean detected tags stay at or below 3 with a narrative fixture at 0.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — held-out micro probe recall
- **baseline** — 0.830 (127/153)
- **target** — at least 0.950
- **guardrail** — soft emit rate ≤ 0.415; Python/SQL/AWS recall 1; mean detected tags ≤ 3; narrative fixture detected 0; never submit
- **repeat** — `node attempts/skills-recall-gap/audit.js /tmp/jh-skills-full.jsonl`; `node dashboard/test_skills_extract.js`; `node dashboard/test_jd_highlight_colors.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Curated lexicon rows for train-supported tools and the Flexon products, a description-only discovery pass (Detected, cap 5) that copies product-shaped spans, and structured title-echo tags no longer dumped into Soft/Other. Script URL is `skills_extract.js?v=skills-tags-5`.

## Evidence

pass. Held-out micro recall 0.830 (127/153) → 0.967 (148/153). Soft emit 0.415 → 0.415. Mean detected 2.327. Narrative fixture 0. Python/SQL/AWS 214/214. Deployed.

## Results (immutable)

2026-12-03T19:55-05:00. `node attempts/skills-recall-gap/audit.js /tmp/jh-skills-full.jsonl`.

Held-out 148/153 = 0.967 (target ≥ 0.950). All-sample 810/864 = 0.938. Python/SQL/AWS 214/214. Soft emit 71/171 = 0.415 (baseline 0.415). Title-echo tags 110 → 0. Mean detected tags 2.327, max 5. Flexon names: REST, Guidewire ClaimCenter, Guidewire, ClaimCenter, Guidewire Cloud, Integration Gateway, SOAP, Agile, Scrum, Event-driven, On-premise. No data engineer, no bare cloud. Narrative fixture chip count 0.

`node dashboard/test_skills_extract.js` OK. `node dashboard/test_jd_highlight_colors.js` OK. Flexon marks include Guidewire ClaimCenter, SOAP, Agile, Scrum, Integration Gateway, REST, event-driven, on-premise.

Held-out probes still missed: Visual Basic, Cloudflare, Zig, GitLab CI, Argo CD (one each).

Deploy: Pi `dashboard/static/skills_extract.js` sha256 `f95ba58d64d1addd77b52f2cbdaf7ad0dc93690a511c084354aac2377fc90fe5` matches Mac and public `GET /skills_extract.js?v=skills-tags-5` (HTTP 200). Public `GET /portal` contains that query. Pi `index.html` and `portal.html` script tags bumped from `skills-tags-3` to `skills-tags-5`. No service restart. No jobs.db write.

## Addendum
