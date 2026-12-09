# Current JD display defects

- **question** — Which systematic display defects remain in the text Current actually shows, and can a surgical scrubber remove them without dropping lists or headings?
- **success** — jobs in a stratified ≥100 Current sample that still show a counted defect class, from the measure baseline toward 0 on the classes the scrubber claims, with clean HTML list and heading counts unchanged
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. Invent no requirements. Do not drop list or heading counts. Structured Current is not flattened. Super original stays raw. No catalog batch. No secrets or applicant PII in the graph.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-03T07:06-05:00` **open** `cursor:grok47` node `measure-defects-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T07:18-05:00` **closed** `cursor:grok47` node `measure-defects-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T07:18-05:00` **open** `cursor:grok47` node `scrub-defects-2026-12-03-cursor-grok47` parent `measure-defects-2026-12-03-cursor-grok47` files: `dashboard/static/jd_format.js`, `dashboard/test_jd_defect_scrub.py`, `dashboard/static/index.html`, `dashboard/static/portal.html`
- `2026-12-03T07:31-05:00` **closed** `cursor:grok47` node `scrub-defects-2026-12-03-cursor-grok47` evidence `pass`

## measure-defects-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Count display-defect classes on the Current path for a stratified sample of at least 100 jobs.
- **hypothesis** — If no product code changes, a read-only stratified sample of at least 100 Current descriptions still contains jobs whose visible text matches at least one display-defect class.
- **metric** — jobs with at least one counted defect class, count; baseline this node; target a recorded baseline; guardrail no product edit
- **change** — none
- **evidence** — pass. 76 of 160 Current descriptions had a core display defect.
- **results** — `attempts/jd-current-defect-scrub/measure-defects-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/jd-current-defect-scrub/measure-defects-2026-12-03-cursor-grok47.md`

## scrub-defects-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/jd_format.js`, `dashboard/test_jd_defect_scrub.py`, `dashboard/static/index.html`, `dashboard/static/portal.html`
- **parent** — measure-defects-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Scrub systematic Current display defects in place, including when Champion would otherwise keep the structured body.
- **hypothesis** — If `jd_format.js` repairs Latin-1/cp1252 mojibake, leftover `Â`, C1 controls, invisible characters, NBSP, visible entities, empty HTML paragraphs, and stranded punctuation before paint, then on the same 160-job sample the mojibake, lone `Â`, C1, stranded colon, HTML empty-paragraph, NBSP, visible-entity, and zero-width job counts move from 5, 5, 5, 5, 13, 12, 3, and 2 to 0, core defect jobs fall from 76 to at most 38, and a clean Anduril-style list keeps its list and heading counts.
- **metric** — core defect jobs, count; baseline 76 of 160; target at most 38, with the eight named class counts at 0; guardrail clean-list item and heading counts unchanged
- **change** — display scrubber on Current and Champion in `jd_format.js`; cache query `jd-scrub-1`
- **evidence** — pass. Named defect classes 0 on the 160-job render. List and heading drops 0. Deployed.
- **results** — `attempts/jd-current-defect-scrub/scrub-defects-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/jd-current-defect-scrub/scrub-defects-2026-12-03-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — named classes 0 of 160, list and heading drops 0, deployed
