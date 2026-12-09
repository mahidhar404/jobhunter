# greenhouse-html-2026-12-01-grok

- **owner** — cursor:jd-html
- **status** — closed
- **parent** — website-structure-2026-12-01-grok
- **type** — change
- **files** — `scripts/jd_html.py`, `scripts/scrape_ats.py`, `scripts/write_discovered_jobs.py`, `scripts/test_jd_html.py`, `dashboard/jobs_store.py`, `dashboard/http_jobs.py`, `dashboard/http_portal.py`, `dashboard/server.py`, `dashboard/static/jd_format.js`, `dashboard/static/app.js`, `dashboard/static/portal.js`, `dashboard/test_jd_format.py`
- **since** — 2026-12-01T17:05-05:00

## Intent

Show Greenhouse (and Lever/Ashby) descriptions with their lists and headings, and break zero-newline plain walls on section boundaries.

## Hypothesis

If new Greenhouse, Lever, and Ashby listings store a sanitized HTML sidecar and both detail panes render that sidecar, while plain text also splits before section-shaped phrases and treats short ALL CAPS or Title Case lines as headings, then the greenhouse HTML fixture and the zero-newline lump fixture both gain headings or lists with zero script or event-handler tags, from 0/2 to 2/2, without rewriting unrelated job fields.

Belief this fork changes (forks only): n/a — root of this branch. The prior formatter never saw the original HTML because scrape stored `get_text` only.

## Metric

- **name** — structure fixtures (greenhouse HTML + zero-newline lump)
- **baseline** — 0/2
- **target** — 2/2, each stable, and no `<script`, `onerror`, or `onclick` in the rendered HTML
- **guardrail** — existing `dashboard/test_jd_format.py` stays green; plain `description` remains text; no jobs.db field rewrite beyond an optional `jd_html.txt` sidecar on new ingests; never submit, never CAPTCHA, never guess EEO, dummy fixtures only
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_jd_format.py scripts/test_jd_html.py -q`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Allowlisted `description_html` sidecar for new Greenhouse, Lever, and Ashby listings (`resumes/<id>/jd_html.txt`). Detail APIs return it. OmniDex and the portal render it only after a second tag allowlist. Plain `formatJdHtml` splits before About / Requirements / Responsibilities / What You / We are / Qualifications / Benefits and treats short ALL CAPS or Title Case lines as headings. No backfill.

## Evidence

pass. Structure fixtures 0/2 → 2/2. Guardrail held: existing formatter tests green, plain description has no tags, no jobs.db rewrite.

## Results (immutable)

`.venv/bin/python3 -m pytest dashboard/test_jd_format.py scripts/test_jd_html.py -q` → 11 passed.

Greenhouse entity fixture → `<h2>`, `<li>Python</li>`, `<li>SQL</li>`, no `<script`, `onerror`, or `onclick`. Plain text contains Python and does not contain `alert(1)`.

Zero-newline / short-line fixture → headings `THE ROLE`, `Team Culture`, `Benefits`. Stable repeat. No `<script`.

Lever compose tests: 2 passed (`test_lever_compose_when_description_plain_empty`, `test_lever_compose_includes_lists_when_plain_present`).

Backfill not run. New scrapes write `jd_html.txt` only when the stored plain text is still the listing text. Open Greenhouse rows already in jobs.db stay plain until the next fetch.

Deploy: rsync of the JD HTML files to `/home/yoges/job-hunter-staging`. `systemctl --user restart jobhunter-prod` → active. `GET http://127.0.0.1:8788/jd_format.js` 200 and the body contains `renderStoredJdHtml`. Pi `jd_html.description_html_or_blank("<p>Hi</p><script>x</script>")` → `<p>Hi</p>`.

## Addendum
