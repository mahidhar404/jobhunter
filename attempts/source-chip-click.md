# Source chip clicks

- **question** — Why does a SOURCES chip such as expresskaam not open a link, on the portal and on OmniDex?
- **success** — every named source chip in the list and the detail SOURCES row opens that source’s http(s) URL in a new tab; a chip with no URL is not clickable and its title says why. Baseline: expresskaam detail click is a no-op (OmniDex `data-open-brave` swallows it; multi-URL jobs with no host match render a dead span and no title). Target: expresskaam, greenhouse, ashby, rippling, indeed, and linkedin each resolve their own URL, and a click opens one new tab.
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No applicant PII in this graph. Apply links keep the Brave opener. No theme CSS edits. No whole-dashboard rsync.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-03T19:12-05:00` **open** `cursor:grok47` node `measure-source-chip-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T19:12-05:00` **closed** `cursor:grok47` node `measure-source-chip-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T19:13-05:00` **open** `cursor:grok47` node `fix-source-chip-click-2026-12-03-cursor-grok47` parent `measure-source-chip-2026-12-03-cursor-grok47` files: `dashboard/static/catalog_tags.js`, `dashboard/static/portal.js`, `dashboard/static/app.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_catalog_tags.js`
- `2026-12-03T19:16-05:00` **closed** `cursor:grok47` node `fix-source-chip-click-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-04T00:14-05:00` **open** `cursor:grok47` node `residual-url-fallback-2026-12-04-cursor-grok47` parent `fix-source-chip-click-2026-12-03-cursor-grok47` files: `dashboard/static/catalog_tags.js`, `dashboard/test_catalog_tags.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/static/app.js`
- `2026-12-04T00:16-05:00` **closed** `cursor:grok47` node `residual-url-fallback-2026-12-04-cursor-grok47` evidence `pass`

## measure-source-chip-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Name why the expresskaam SOURCES chip does not open a tab.
- **hypothesis** — If the live job row and the served click path are read only, then the no-op is either a missing href or a click handler that never opens the user’s browser.
- **metric** — expresskaam URL-field shape and whether the detail chip uses `data-open-brave`; baseline this node; target a named cause; guardrail read-only jobs.db
- **change** — none
- **evidence** — pass. 8/8 Deloitte expresskaam rows have one URL pair (apply host apply.deloitte.com, equal to job_url, no sources, no alternates). All expresskaam: 1056 same-URL, 12 differ, 1068 total. Served `app.js` detail chips use `safeExternalAnchor` (`data-open-brave`), whose capture click `preventDefault`s and POSTs `/api/open-url` on the Pi. `sourceUrlForName` returns "" when more than one URL exists and the host does not contain the source name, and the dead span has no title. Portal list renders only the first source name.
- **results** — `attempts/source-chip-click/measure-source-chip-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/source-chip-click/measure-source-chip-2026-12-03-cursor-grok47.md`

## fix-source-chip-click-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/catalog_tags.js`, `dashboard/static/portal.js`, `dashboard/static/app.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_catalog_tags.js`
- **parent** — measure-source-chip-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Every named source chip opens its own http(s) URL in a new tab.
- **hypothesis** — If each source name resolves its own URL (single-source falls back to the listing URL) and a capture click on `a.source-chip` / `a.tag.source` calls `window.open` before the Brave handler, then expresskaam, greenhouse, ashby, rippling, indeed, and linkedin chips open that URL in one new tab, and a chip with no URL is a span whose title says why, without breaking never-submit or the apply-link Brave opener.
- **metric** — source URL cases and click opens, count; baseline expresskaam multi-URL returns "" and detail click is `data-open-brave`; target 6 named sources resolve, missing URL title set, one `window.open` per click, dossier source chips have no `data-open-brave`; guardrail apply anchors still use `data-open-brave`
- **change** — source URL match plus single-source listing fallback; shared anchor renderer; capture click stops the Brave handler and leaves the anchor default
- **evidence** — pass. 6 sources resolve. Missing URL title set. Click opened 1 tab. Dossier has no `data-open-brave`. Apply links still do. `window.open` plus `preventDefault` opened 0 tabs and was not shipped.
- **results** — `attempts/source-chip-click/fix-source-chip-click-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/source-chip-click/fix-source-chip-click-2026-12-03-cursor-grok47.md`

## residual-url-fallback-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/catalog_tags.js`, `dashboard/test_catalog_tags.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/static/app.js`
- **parent** — fix-source-chip-click-2026-12-03-cursor-grok47
- **type** — fork
- **intent** — Every named source chip resolves an http(s) URL when the job has one, including multi-source rows with no host match.
- **hypothesis** — If `sourceUrlForName` tries host match, then path/query heuristics, then the primary listing URL for every named source (not only single-source rows), then multi-URL unmatched names stop rendering as dead chips and become real `<a target=_blank>` anchors, without breaking never-submit or the apply Brave opener.
- **metric** — residual source URL cases; baseline expresskaam among two names with only greenhouse URL returns `""`; target that case plus path heuristic resolve, zero-URL stays dead titled span; guardrail apply Brave opener, no portal.js filter drawer / jd_format edits
- **change** — path/query heuristic + always-on listing fallback; cache-bust `source-chips-2`
- **evidence** — pass. Multi unmatched + many-URL + path + query resolve to `<a target=_blank>`; zero-URL stays titled dead span. Pi `source-chips-2`.
- **results** — `attempts/source-chip-click/residual-url-fallback-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/source-chip-click/residual-url-fallback-2026-12-04-cursor-grok47.md`

forked-by (on parent fix-source-chip-click): residual-url-fallback-2026-12-04-cursor-grok47

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — 6 sources resolve; 1 new tab on click; apply Brave opener unchanged
- 2026-12-04 — reopened for residual — multi-URL unmatched names still dead chips — fork residual-url-fallback-2026-12-04-cursor-grok47
- 2026-12-04 — done — residual closed — host / path / listing fallback; `source-chips-2` on Pi
