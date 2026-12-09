# Portal skills tags

- **question** — When a job is open, can the detail show every colored job chip plus a categorized skills tag cloud from structured fields and the description, without writing jobs.db?
- **success** — sample JD extractor hits from 0 categorized groups to Python, SQL, AWS, Docker, PyTorch, React, and Snowflake in the right groups; portal and OmniDex detail render those groups with colored tag classes
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; do not mutate jobs.db; no paid API; XSS-escape tag text; do not drop portal resume, theme, or stuck-queue behavior
- **status** — done

## Claims

- `2026-12-01T16:26-05:00` **open** `cursor:portal-skills` node `extract-tags-2026-12-01-grok` parent `none` files: `dashboard/static/skills_extract.js`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/app.js`, `dashboard/static/index.html`, `dashboard/static/omnidex-shell.css`, `dashboard/test_skills_extract.js`, `dashboard/test_portal_unified.py`
- `2026-12-01T16:32-05:00` **closed** `cursor:portal-skills` node `extract-tags-2026-12-01-grok` evidence `pass`

## extract-tags-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-skills
- **files** — `dashboard/static/skills_extract.js`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/app.js`, `dashboard/static/index.html`, `dashboard/static/omnidex-shell.css`, `dashboard/test_skills_extract.js`, `dashboard/test_portal_unified.py`
- **parent** — none
- **type** — change
- **intent** — Show colored job chips and categorized skill chips on an open job.
- **hypothesis** — If detail render merges stored tags with a rule lexicon and paints OmniDex color classes per category, a sample JD that names Python, SQL, AWS, Docker, PyTorch, React, and Snowflake yields those seven names in six category buckets and the detail HTML includes colored tag classes, without writing jobs.db.
- **metric** — sample-jd category hits, count of required names; baseline 0; target 7 names in the expected buckets; guardrail jobs.db untouched and tag text escaped
- **change** — rule lexicon plus colored category rows on portal and OmniDex detail
- **evidence** — pass. 7/7 sample names; `node dashboard/test_skills_extract.js` OK
- **results** — `attempts/portal-skills-tags/extract-tags-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-skills-tags/extract-tags-2026-12-01-grok.md`

## Stopped

- 2026-12-01 — done — success metric met and guardrails held — 7/7 sample skill names
