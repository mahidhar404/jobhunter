# measure-edges-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T19:16-05:00

## Intent

Name which shipped portal and OmniDex edges fail, and which files are already claimed.

## Hypothesis

If the live static tree and the exported formatters are probed read-only, then the failing edges are a missing portal raw route, an unclosed JD anchor, and a raw-load note that stays on “loading”, without breaking never-submit.

## Metric

- **name** — failing edge checks
- **baseline** — this node is the baseline
- **target** — a named list of failures and the open claims that block other fixes
- **guardrail** — read-only product files; no secrets
- **repeat** — node probe of `formatJdHtml`, `sanitizeJdHtml`, `catalogRegionForJob`, `sourceUrlForName`, `extractSkillGroups`, plus a search of `dashboard/http_portal.py` for `parts[5] == "raw"`

## Change

none

## Evidence

pass. Three failing checks. Open claims block theme.css, portal.js, catalog_tags.js, index.html, portal.html, http_portal.py, and skills_extract.js.

## Results

Probe on 2026-12-03, Mac static tree matching Pi hashes for `jd_format.js` (`42761f85beb5`).

Passed: split heading `S` / `alary` renders `Salary`; https anchors stay; `javascript:` href is dropped; tables stay; empty skills render nothing; leadership-team soft line does not emit Leadership while Python stays; French prose keeps Python and SQL; UNKNOWN region chip slug is empty; `Remote, France` is `fr`; one URL links; missing URL is empty; Greenhouse among two URLs resolves to greenhouse.io; champion returns a list.

Failed:
1. `dashboard/http_portal.py` has no `description/raw` branch. Portal Super original requests `/api/u/jobs/<id>/description/raw` and receives the generic 404. Personal OmniDex already has the route in `http_jobs.py`.
2. `sanitizeJdHtml` treats `</a>` as an anchor with no href and drops it, so `role</a> and <a href="javascript:…">bad` becomes one open link whose text is `role and bad`.
3. A failed raw fetch stores `missing: true` and the note stays `loading stored text…`.

Not edited here because another open claim lists the file: paper/off-white contrast (`multi-theme-paper.md` owns `theme.css`, `theme.js`, `index.html`); source chips (`source-chip-click.md` owns `catalog_tags.js`, `portal.js`, `app.js`, `portal.html`, `index.html`); skills recall (`skills-recall-gap.md` owns only its audit script, lexicon left untouched); `http_portal.py` is still listed on open `attempts/portal-parity.md` `thorough-fix-2026-12-01-grok`.

Mac and Pi hashes matched before this node for `server.py`, `portal_standalone.py`, `http_portal.py`, and `jd_format.js`.
