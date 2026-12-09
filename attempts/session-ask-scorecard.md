# Session ask scorecard (2026-12-04)

- **question** — Which of Yogesh’s recent portal asks actually shipped on disk and on the Pi, and which free gaps are still missing?
- **success** — scorecard covers every named ask with done / partial / missing / blocked-by-peer, Mac↔Pi hash or HTTP check recorded, and free gaps either fixed or listed with owner
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No secrets. Do not rival Filters visual redesign. Do not restart champion bakeoff. Do not edit open peer claims on filter chrome or extras while those claims are open. No whole-dashboard rsync.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-04T00:10-05:00` **open** `cursor:grok47` node `measure-scorecard-2026-12-04-cursor-grok47` parent `none` files: `attempts/session-ask-scorecard.md`, `attempts/session-ask-scorecard/SCORECARD.md`, `memory/2026-12-04.md`
- `2026-12-04T00:12-05:00` **closed** `cursor:grok47` node `measure-scorecard-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T00:12-05:00` **open** `cursor:grok47` node `files-discover-2026-12-04-cursor-grok47` parent `measure-scorecard-2026-12-04-cursor-grok47` files: `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- `2026-12-04T00:14-05:00` **closed** `cursor:grok47` node `files-discover-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T06:06-05:00` **open** `cursor:grok47` node `finish-verify-2026-12-04-cursor-grok47` parent `files-discover-2026-12-04-cursor-grok47` files: `attempts/session-ask-scorecard/SCORECARD.md`, `attempts/yesterday-finish.md`, `dashboard/test_skills_extract.js`
- `2026-12-04T06:10-05:00` **closed** `cursor:grok47` node `finish-verify-2026-12-04-cursor-grok47` evidence `pass`

## finish-verify-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `attempts/session-ask-scorecard/SCORECARD.md`, `attempts/yesterday-finish.md`, `dashboard/test_skills_extract.js`
- **parent** — files-discover-2026-12-04-cursor-grok47
- **type** — measure
- **intent** — Re-verify yesterday’s asks on Pi, fix free residuals, publish blunt finish report.
- **hypothesis** — If Pi cache needles are checked without editing open peer paths, then SCORECARD/yesterday-finish refresh and the skills lazy-load test can pass without rivaling hover-fit or prod-search.
- **metric** — scorecard asks verified + skills test exit; baseline stale SCORECARD + failing eager skills assert; target refreshed docs + skills test 0; guardrail peer paths untouched
- **change** — SCORECARD + yesterday-finish; test_skills_extract.js lazy assert only
- **evidence** — pass. Pi needles OK; skills test OK; 51 pytest; peers left alone.
- **results** — `attempts/session-ask-scorecard/finish-verify-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/session-ask-scorecard/finish-verify-2026-12-04-cursor-grok47.md`, `attempts/session-ask-scorecard/SCORECARD.md`, `attempts/yesterday-finish.md`

## measure-scorecard-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `attempts/session-ask-scorecard.md`, `attempts/session-ask-scorecard/SCORECARD.md`, `memory/2026-12-04.md`
- **parent** — none
- **type** — measure
- **intent** — Record which Yogesh asks are done, partial, missing, or blocked-by-peer on Mac and Pi.
- **hypothesis** — If each ask is checked on disk (feature marker) and on Pi (HTTP 200 + matching md5 or cache query), then the scorecard lists a status and how-to-see for every ask without editing product code.
- **metric** — asks scored, count; baseline this node; target every named ask has a status; guardrail read-only product paths on this node
- **change** — none (docs only)
- **evidence** — pass. 18 asks scored. SCORECARD.md written. Pi `/portal` 200; Mac↔Pi hashes matched.
- **results** — `attempts/session-ask-scorecard/measure-scorecard-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/session-ask-scorecard/measure-scorecard-2026-12-04-cursor-grok47.md`, `attempts/session-ask-scorecard/SCORECARD.md`

## files-discover-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- **parent** — measure-scorecard-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Make per-job resume and JD upload visible without scrolling past Similar and Notes.
- **hypothesis** — If Files for this role sits above Similar/Notes with a Files action that focuses `#ux-files`, and the cache query becomes `user-centric-4`, then a signed-in detail render shows the files heading before “Your notes”, and `node dashboard/test_portal_extras.js` still exits 0, without editing Filters visual chrome or map files.
- **metric** — files heading order + extras test; baseline Files after notes / `user-centric-3`; target Files before notes + Files action + test exit 0 + `user-centric-4`
- **change** — Files block moved above Similar/Notes; Files action; `#ux-files`; cache `user-centric-4`; Pi scp of three static files
- **evidence** — pass. `node dashboard/test_portal_extras.js` → portal extras ok. Live `/portal` serves `user-centric-4`. Mac↔Pi md5 match.
- **results** — `attempts/session-ask-scorecard/files-discover-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/session-ask-scorecard/files-discover-2026-12-04-cursor-grok47.md`

## Stopped

- 2026-12-04 — done — scorecard complete; Files discoverability shipped as `user-centric-4` — visual Filters left for peer
- 2026-12-04 — done — finish-verify pass — Pi needles OK; skills lazy test fixed; map/search peers still open (hover-fit, prod-search)
