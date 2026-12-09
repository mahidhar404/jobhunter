# Skills recall and unseen discovery

- **question** — Why do real tools in Open job descriptions (Guidewire ClaimCenter, SOAP, Scrum, warehouse and integration tools) stay out of Skills, while title-echo tags such as “data engineer” still appear?
- **success** — Held-out micro recall of a fixed tech-probe set rises by at least 0.12 from the measure-node baseline, the Flexon fixture extracts the named tools, soft-skill emit rate on the same live sample does not rise, and discovered tags stay under the garbage caps.
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No applicant PII in this graph. Display-only: do not write jobs.db. No theme CSS edits. No whole-dashboard rsync.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-03T19:12-05:00` **open** `cursor:grok47` node `measure-recall-2026-12-03-cursor-grok47` parent `none` files: `attempts/skills-recall-gap/audit.js`
- `2026-12-03T19:20-05:00` **closed** `cursor:grok47` node `measure-recall-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T19:21-05:00` **open** `cursor:grok47` node `discover-recall-2026-12-03-cursor-grok47` parent `measure-recall-2026-12-03-cursor-grok47` files: `dashboard/static/skills_extract.js`, `dashboard/test_skills_extract.js`, `dashboard/static/index.html`, `dashboard/static/portal.html`, `attempts/skills-recall-gap/audit.js`, `attempts/skills-recall-gap/REPORT.md`
- `2026-12-03T19:55-05:00` **closed** `cursor:grok47` node `discover-recall-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-04T00:16-05:00` **open** `cursor:grok47` node `soft-heading-2026-12-04-cursor-grok47` parent `discover-recall-2026-12-03-cursor-grok47` files: `dashboard/static/skills_extract.js`, `dashboard/test_skills_extract.js`, `dashboard/static/index.html`, `dashboard/static/portal.html`
- `2026-12-04T00:40-05:00` **closed** `cursor:grok47` node `soft-heading-2026-12-04-cursor-grok47` evidence `pass`

## measure-recall-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `attempts/skills-recall-gap/audit.js`
- **parent** — none
- **type** — measure
- **intent** — Record baseline tech-probe recall, soft-skill emits, and title-echo tags on a fixed Open JD sample before any extractor edit.
- **hypothesis** — If the current `skills_extract.js` is scored read-only on at least 100 full Open JDs plus the Flexon fixture, the script prints held-out micro recall, Flexon hits, soft emit rate, and title-echo count without editing product code.
- **metric** — held-out micro probe recall, fraction; baseline this node; target the five numbers recorded and n ≥ 100; guardrail read-only jobs.db and no product edit
- **change** — none
- **evidence** — pass. Held-out micro recall 0.830 (127/153). Flexon extracted REST and data engineer. Soft emit 0.415. Title-echo tags 110.
- **results** — `attempts/skills-recall-gap/measure-recall-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/skills-recall-gap/measure-recall-2026-12-03-cursor-grok47.md`

## discover-recall-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/skills_extract.js`, `dashboard/test_skills_extract.js`, `dashboard/static/index.html`, `dashboard/static/portal.html`, `attempts/skills-recall-gap/audit.js`, `attempts/skills-recall-gap/REPORT.md`
- **parent** — measure-recall-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Raise tech-skill recall with a curated lexicon expansion and a grounded discovery pass that does not revive soft-skill or title-echo noise.
- **hypothesis** — If `skills_extract.js` gains the train-supported tool names (support at least 2, not bare C) plus Guidewire, SOAP, and Integration Gateway, and a discovery pass copies unseen CamelCase, tech-context acronyms, product-suffix phrases, and cue-led spans from the description only, then held-out micro recall moves from 0.830 to at least 0.950, the Flexon fixture emits Guidewire ClaimCenter, SOAP, Agile, Scrum, and Integration Gateway and does not emit data engineer, soft emit rate stays at or below 0.415, and mean detected tags stay at or below 3 with a narrative fixture at 0.
- **metric** — held-out micro probe recall, fraction; baseline 0.830 (127/153); target at least 0.950; guardrail soft emit rate ≤ 0.415, Python/SQL/AWS recall 1, mean detected ≤ 3, narrative detected 0, never submit
- **change** — lexicon expansion plus description-only discovery (Detected, cap 5); title-echo structured tags dropped; script query `skills-tags-5`
- **evidence** — pass. Held-out recall 0.830 → 0.967 (148/153). Soft emit 0.415 → 0.415. Mean detected 2.327. Deployed.
- **results** — `attempts/skills-recall-gap/discover-recall-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/skills-recall-gap/discover-recall-2026-12-03-cursor-grok47.md`, `attempts/skills-recall-gap/REPORT.md`

## soft-heading-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/skills_extract.js`, `dashboard/test_skills_extract.js`, `dashboard/static/index.html`, `dashboard/static/portal.html`
- **parent** — discover-recall-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Emit soft skills only from requirements-like headings so narrative fluff drops without moving tech recall or Detected.
- **hypothesis** — If a soft skill is kept only when its line sits under a requirements-like heading and that line has a nearby skill cue or is a short list item, then soft emit on the 171-job sample moves from 0.415 to at most 0.25, held-out micro recall stays at least 0.967, the Flexon tool list is unchanged, and mean detected tags stay at most 3.
- **metric** — soft emit rate, fraction of jobs; baseline 0.415 (71/171); target at most 0.25; guardrail held-out recall ≥ 0.967, Flexon tools unchanged, mean detected ≤ 3, never submit
- **change** — soft skills only under a short requirements-like heading, and only when that line has a nearby skill cue or is a list item
- **evidence** — pass. Soft emit 0.415 (71/171) → 0.246 (42/171). Held-out recall stayed 0.967 (148/153). Flexon tools unchanged. Mean detected 2.327. Deployed as skills-tags-6.
- **results** — `attempts/skills-recall-gap/soft-heading-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/skills-recall-gap/soft-heading-2026-12-04-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — held-out recall 0.967 (target ≥ 0.950) and soft emit stayed 0.415 — `attempts/skills-recall-gap.md`
- 2026-12-04 — done — soft emit 0.415 → 0.246 and held-out recall stayed 0.967 — `attempts/skills-recall-gap.md`
