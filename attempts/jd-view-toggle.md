# JD view toggle

Three-way description pane beside Copy JD. Current stays the default. Champion runs only when selected.

- **question** — Can OmniDex and the portal switch one job's description among untouched plain text, today's render, and chain-decode-rules without making champion the default?
- **success** — view modes beside Copy JD from 0 to 3, with Current selected on load; champion HTML for one fixture matches decode → `formatJdHtml` → dash/equals restore; the existing `formatJdHtml` path stays the default render
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. Do not deploy champion as the always-on formatter. Do not precompute the catalog. Do not edit open `attempts/prune-to-filters.md` claim paths. No secrets or real applicant PII. No whole-dashboard rsync.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

`attempts/prune-to-filters.md` node `hard-prune-2026-12-03-cursor-grok47` is open and lists `dashboard/static/app.js`, `portal.js`, `index.html`, `portal.html`, `portal.css`, `http_portal.py`, `server.py`, and `jobs_store.py`. This task does not edit those paths.

## Claims

- `2026-12-03T05:38-05:00` **open** `cursor:grok47` node `measure-copy-jd-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T05:39-05:00` **closed** `cursor:grok47` node `measure-copy-jd-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T05:39-05:00` **open** `cursor:grok47` node `view-toggle-2026-12-03-cursor-grok47` parent `measure-copy-jd-2026-12-03-cursor-grok47` files: `dashboard/static/jd_format.js`, `dashboard/http_jobs.py`, `dashboard/test_jd_view.py`
- `2026-12-03T05:48-05:00` **open** `cursor:grok47` node `view-toggle-2026-12-03-cursor-grok47` parent `measure-copy-jd-2026-12-03-cursor-grok47` files: `dashboard/static/jd_format.js`, `dashboard/http_jobs.py`, `dashboard/http_static.py`, `dashboard/test_jd_view.py`
- `2026-12-03T05:52-05:00` **closed** `cursor:grok47` node `view-toggle-2026-12-03-cursor-grok47` evidence `pass`

## measure-copy-jd-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Count description view modes beside Copy JD before adding any.
- **hypothesis** — If no product code changes, the Copy JD toolbar exposes 0 view modes and the description body is only today's `formatJdHtml` / stored-HTML path.
- **metric** — view modes beside Copy JD, count; baseline unknown; target a recorded baseline; guardrail no product edit
- **change** — none
- **evidence** — pass. view modes 0. Guardrail held.
- **results** — `attempts/jd-view-toggle/measure-copy-jd-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/jd-view-toggle/measure-copy-jd-2026-12-03-cursor-grok47.md`

## view-toggle-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/jd_format.js`, `dashboard/http_jobs.py`, `dashboard/http_static.py`, `dashboard/test_jd_view.py`
- **parent** — measure-copy-jd-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Add Super original, Current, and Champion beside Copy JD, with Current as the load default and Champion computed for one job on selection.
- **hypothesis** — If `jd_format.js` installs a three-way control beside Copy JD and Champion is `decodeJdEntities` → `formatJdHtml` → `restoreJdRuleLines` only after that mode is selected, then view modes move from 0 to 3, Current is checked on load, the fixture champion HTML matches that chain, and `formatJdHtml` remains the default body renderer.
- **metric** — view modes beside Copy JD, count; baseline 0; target 3 with Current checked on load and one fixture champion HTML equal to the chain; guardrail `formatJdHtml` does not call the champion, no catalog batch, prune claim paths untouched
- **change** — view control and on-demand champion in `jd_format.js`; one-job raw route in `http_jobs.py`; `jd_format.js` ETag includes mtime and size
- **evidence** — pass. view modes 0 → 3, Current checked on load, fixture champion HTML matched the chain. Guardrail held.
- **results** — `attempts/jd-view-toggle/view-toggle-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/jd-view-toggle/view-toggle-2026-12-03-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — view modes 3, Current default, champion chain matched on the fixture
