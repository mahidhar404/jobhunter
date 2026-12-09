# extract-tags-2026-12-01-grok

- **owner** — cursor:portal-skills
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/skills_extract.js, dashboard/static/portal.js, dashboard/static/portal.html, dashboard/static/app.js, dashboard/static/index.html, dashboard/static/omnidex-shell.css, dashboard/test_skills_extract.js, dashboard/test_portal_unified.py
- **since** — 2026-12-01T16:26-05:00

## Intent

Show colored job chips and categorized skill chips when a job is open.

## Hypothesis

If detail render merges stored tags with a rule lexicon and paints OmniDex color classes per category, a sample JD that names Python, SQL, AWS, Docker, PyTorch, React, and Snowflake yields those seven names in six category buckets and the detail HTML includes colored tag classes, without writing jobs.db.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — sample-jd required skill names placed in the expected category
- **baseline** — 0 (no extractor)
- **target** — 7 (Python, SQL, AWS, Docker, PyTorch, React, Snowflake)
- **guardrail** — jobs.db not written; tag text HTML-escaped; portal stuck-queue markers stay
- **repeat** — `node dashboard/test_skills_extract.js`

## Change

Shared rule lexicon in `dashboard/static/skills_extract.js` (no LLM, no jobs.db write). Portal and OmniDex detail render colored job chips plus six skill category rows. Category colors reuse OmniDex blue / green / blood-orange / orange tokens.

## Evidence

pass. sample-jd required names 0 → 7 (Python, SQL, AWS, Docker, PyTorch, React, Snowflake in languages, cloud, frameworks, data). Guardrail: held (extractor does not open jobs.db; hostile label renders as `&lt;img`).

Verdict: pass. sample-jd required names 0 → 7 (target 7). Guardrail: held.

## Results (immutable)

`node dashboard/test_skills_extract.js` → `OK test_skills_extract.js` (exit 0). `node --check` on skills_extract.js, portal.js, and app.js exit 0.

Prod rsync of the six static files to `/home/yoges/job-hunter-staging/dashboard/static/`. Follow-up GETs: `/skills_extract.js?v=skills-tags-1` 200, `/portal.js?v=portal-skills-1` 200 (skillsSectionHtml present), `/omnidex-shell.css?v=skills-tags-1` 200. No service restart; static is read from disk.

## Addendum
