# JD render format

- **question** — Can OmniDex and the portal show unclean and markdown job descriptions as headings, fields, and lists at render time without rewriting stored text?
- **success** — formatter fixtures from 0/3 to 3/3, same input always same HTML
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy fixtures only. Do not rewrite jobs.db descriptions. Escape JD text before emitting tags. No raw links, images, or scripts from description text.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-01T15:33-05:00` **open** `cursor:jd-format` node `format-jd-2026-12-01-grok` parent `none` files: `dashboard/static/jd_format.js`, `dashboard/static/app.js`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/static/portal.html`, `dashboard/static/omnidex-shell.css`, `dashboard/test_jd_format.py`
- `2026-12-01T15:40-05:00` **closed** `cursor:jd-format` node `format-jd-2026-12-01-grok` evidence `pass`
- `2026-12-01T16:32-05:00` **open** `cursor:jd-qa` node `qa-live-2026-12-01-grok` parent `format-jd-2026-12-01-grok` files: none
- `2026-12-01T16:39-05:00` **open** `cursor:jd-structure` node `website-structure-2026-12-01-grok` parent `format-jd-2026-12-01-grok` files: `dashboard/static/jd_format.js`, `dashboard/static/index.html`, `dashboard/static/portal.html`, `dashboard/static/omnidex-shell.css`, `dashboard/server.py`, `dashboard/test_jd_format.py`
- `2026-12-01T16:45-05:00` **closed** `cursor:jd-qa` node `qa-live-2026-12-01-grok` evidence `fail`
- `2026-12-01T16:50-05:00` **blocked** `cursor:jd-qa` node `header-case-2026-12-01-grok` evidence `blocked`
- `2026-12-01T16:50-05:00` **closed** `cursor:jd-structure` node `website-structure-2026-12-01-grok` evidence `pass`
- `2026-12-01T17:05-05:00` **open** `cursor:jd-html` node `greenhouse-html-2026-12-01-grok` parent `website-structure-2026-12-01-grok` files: `scripts/jd_html.py`, `scripts/scrape_ats.py`, `scripts/write_discovered_jobs.py`, `scripts/test_jd_html.py`, `dashboard/jobs_store.py`, `dashboard/http_jobs.py`, `dashboard/http_portal.py`, `dashboard/server.py`, `dashboard/static/jd_format.js`, `dashboard/static/app.js`, `dashboard/static/portal.js`, `dashboard/test_jd_format.py`
- `2026-12-01T17:20-05:00` **closed** `cursor:jd-html` node `greenhouse-html-2026-12-01-grok` evidence `pass`
- `2026-12-01T17:12-05:00` **open** `cursor:jd-backfill` node `html-backfill-2026-12-01-grok` parent `greenhouse-html-2026-12-01-grok` files: `scripts/backfill_description_html.py`, `scripts/test_backfill_description_html.py`
- `2026-12-01T17:18-05:00` **closed** `cursor:jd-backfill` node `html-backfill-2026-12-01-grok` evidence `pass`
- `2026-12-01T18:54-05:00` **open** `cursor:jd-ashby` node `ashby-slug-encode-2026-12-01-grok` parent `html-backfill-2026-12-01-grok` files: `scripts/scrape_ats.py`, `scripts/backfill_description_html.py`, `scripts/test_backfill_description_html.py`
- `2026-12-01T19:01-05:00` **closed** `cursor:jd-ashby` node `ashby-slug-encode-2026-12-01-grok` evidence `pass`
- `2026-12-02T11:08-05:00` **open** `cursor:jd-amazon` node `amazon-wall-2026-12-02-grok` parent `ashby-slug-encode-2026-12-01-grok` files: `dashboard/static/jd_format.js`, `dashboard/test_jd_format.py`, `dashboard/static/index.html`, `dashboard/static/portal.html`
- `2026-12-02T11:14-05:00` **closed** `cursor:jd-amazon` node `amazon-wall-2026-12-02-grok` evidence `pass`
- `2026-12-02T11:20-05:00` **open** `cursor:jd-visible` node `amazon-wall-visible-2026-12-02-grok` parent `amazon-wall-2026-12-02-grok` files: `dashboard/http_portal.py`, `dashboard/portal_standalone.py`
- `2026-12-02T11:28-05:00` **closed** `cursor:jd-visible` node `amazon-wall-visible-2026-12-02-grok` evidence `pass`
- `2026-12-02T11:26-05:00` **open** `cursor:portal-static` node `portal-static-allow-2026-12-02-grok` parent `amazon-wall-visible-2026-12-02-grok` files: `dashboard/http_portal.py`, `dashboard/portal_standalone.py`, `dashboard/test_portal_unified.py`
- `2026-12-02T11:30-05:00` **closed** `cursor:portal-static` node `portal-static-allow-2026-12-02-grok` evidence `pass`

## format-jd-2026-12-01-grok

- **status** — closed
- **owner** — cursor:jd-format
- **files** — `dashboard/static/jd_format.js`, `dashboard/static/app.js`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/static/portal.html`, `dashboard/static/omnidex-shell.css`, `dashboard/test_jd_format.py`
- **parent** — none
- **type** — change
- **intent** — Render job descriptions in both detail panes with one deterministic escape-first formatter.
- **hypothesis** — If both detail panes call one escape-first rule formatter, then the NUCOT markdown fixture, a glued unclean paragraph, and an XSS fixture render with headings, fields, or lists and zero raw script tags, from 0/3 to 3/3, without writing jobs.db.
- **metric** — formatter fixtures, count; baseline 0; target 3/3 and stable repeat; guardrail jobs.db untouched and no raw script tags
- **change** — shared `formatJdHtml` (escape, then markdown or glued-prose rules) wired into both detail panes
- **evidence** — pass, fixtures 0/3 → 3/3; pytest 17 passed; Pi `/`, `/portal`, `/jd_format.js` 200
- **results** — `attempts/jd-render-format/format-jd-2026-12-01-grok.md` section Results
- **documents** — `attempts/jd-render-format/format-jd-2026-12-01-grok.md`

- `2026-12-01T15:40-05:00` **closed** `cursor:jd-format` node `format-jd-2026-12-01-grok` evidence `pass`
- `2026-12-01T16:32-05:00` **open** `cursor:jd-qa` node `qa-live-2026-12-01-grok` parent `format-jd-2026-12-01-grok` files: none
- `2026-12-01T16:45-05:00` **closed** `cursor:jd-qa` node `qa-live-2026-12-01-grok` evidence `fail`
- `2026-12-01T16:45-05:00` **open** `cursor:jd-qa` node `header-case-2026-12-01-grok` parent `qa-live-2026-12-01-grok` files: `dashboard/static/jd_format.js`, `dashboard/test_jd_format.py`
- `2026-12-01T16:50-05:00` **blocked** `cursor:jd-qa` node `header-case-2026-12-01-grok` evidence `blocked`

## qa-live-2026-12-01-grok

- **status** — closed
- **owner** — cursor:jd-qa
- **files** — none
- **parent** — format-jd-2026-12-01-grok
- **type** — measure
- **intent** — Score `formatJdHtml` on real stored descriptions.
- **hypothesis** — If the escape-first formatter is applied to diverse discovered descriptions, then at least 8 samples are XSS-safe and structured inputs gain a heading, field, or list, with fewer than 2 systematic failures, without writing jobs.db.
- **metric** — live JD format quality, pass/weak/fail per sample; baseline none (fixtures were 3/3); target ≥8 samples, XSS-safe, fewer than 2 systematic failure modes
- **change** — none
- **evidence** — fail, 8 pass / 2 weak / 0 fail on 10 snippets; systematic misses: own-line headers 151/539 prose, numbered lines 4/6
- **results** — `attempts/jd-render-format/qa-live-2026-12-01-grok.md` section Results
- **documents** — `attempts/jd-render-format/qa-live-2026-12-01-grok.md`

## header-case-2026-12-01-grok

- **status** — blocked
- **owner** — cursor:jd-qa
- **files** — `dashboard/static/jd_format.js`, `dashboard/test_jd_format.py`
- **parent** — qa-live-2026-12-01-grok
- **type** — change
- **intent** — Promote allow-listed headings when case differs or the apostrophe was escaped.
- **hypothesis** — If strong-header matching is case-insensitive and apostrophes are compared after the existing escape, then own-line prose header misses move from 151/539 to under 30/539 without breaking fixtures or XSS.
- **metric** — own-line prose header misses, count; baseline 151/539; target under 30/539; guardrail fixtures green and no raw tags
- **change** — none
- **evidence** — blocked, `website-structure-2026-12-01-grok` already holds `jd_format.js` and `test_jd_format.py`
- **results** — `attempts/jd-render-format/header-case-2026-12-01-grok.md` section Results
- **documents** — `attempts/jd-render-format/header-case-2026-12-01-grok.md`

## website-structure-2026-12-01-grok

- **status** — closed
- **owner** — cursor:jd-structure
- **files** — `dashboard/static/jd_format.js`, `dashboard/static/index.html`, `dashboard/static/portal.html`, `dashboard/static/omnidex-shell.css`, `dashboard/test_jd_format.py`
- **parent** — format-jd-2026-12-01-grok
- **type** — change
- **intent** — Close the two live-QA gaps: case and escaped-apostrophe headings, and own-line numbered lists.
- **hypothesis** — If header matching is case-insensitive after unescaping apostrophes, and own-line `1.` / `2.` lines become an ordered list, then prose header misses move from 151/539 to under 30/539 and numbered snippets are no longer left list-less, without writing jobs.db.
- **metric** — own-line prose header misses and numbered-list coverage; baseline 151/539 and 4/6 list-less; target under 30/539 and the numbered snippets gain `<ol>`; guardrail fixtures stay green and no raw script tags
- **change** — case-insensitive `headerKey` (treats `&#39;` as `'`), every own-line allow-listed header becomes a heading, consecutive or gapped `1.`/`2.` lines become `<ol class="jd-list jd-ol">`
- **evidence** — pass. Header misses 151/539 → 0/544. Numbered `1.`/`2.` snippets 6/6 have an ordered list (was 4/6 list-less). XSS bad 0. pytest 8 passed.
- **results** — `attempts/jd-render-format/website-structure-2026-12-01-grok.md` section Results
- **documents** — `attempts/jd-render-format/website-structure-2026-12-01-grok.md`

- `2026-12-01T16:50-05:00` **closed** `cursor:jd-structure` node `website-structure-2026-12-01-grok` evidence `pass`

## greenhouse-html-2026-12-01-grok

- **status** — closed
- **owner** — cursor:jd-html
- **files** — `scripts/jd_html.py`, `scripts/scrape_ats.py`, `scripts/write_discovered_jobs.py`, `scripts/test_jd_html.py`, `dashboard/jobs_store.py`, `dashboard/http_jobs.py`, `dashboard/http_portal.py`, `dashboard/server.py`, `dashboard/static/jd_format.js`, `dashboard/static/app.js`, `dashboard/static/portal.js`, `dashboard/test_jd_format.py`
- **parent** — website-structure-2026-12-01-grok
- **type** — change
- **intent** — Show Greenhouse, Lever, and Ashby descriptions with their lists and headings, and break zero-newline plain walls on section boundaries.
- **hypothesis** — If new Greenhouse, Lever, and Ashby listings store a sanitized HTML sidecar and both detail panes render that sidecar, while plain text also splits before section-shaped phrases and treats short ALL CAPS or Title Case lines as headings, then the greenhouse HTML fixture and the zero-newline lump fixture both gain headings or lists with zero script or event-handler tags, from 0/2 to 2/2, without rewriting unrelated job fields.
- **metric** — structure fixtures, count; baseline 0/2; target 2/2 and no script or event-handler tags; guardrail existing formatter tests green and plain description stays text
- **change** — allowlisted `description_html` sidecar (`jd_html.txt`) on new Greenhouse/Lever/Ashby scrapes; detail panes render it through a second sanitizer; plain `formatJdHtml` splits on section-shaped sentence boundaries and short ALL CAPS / Title Case lines
- **evidence** — pass, fixtures 0/2 → 2/2; pytest 11 passed; Pi `/jd_format.js` 200
- **results** — `attempts/jd-render-format/greenhouse-html-2026-12-01-grok.md` section Results
- **documents** — `attempts/jd-render-format/greenhouse-html-2026-12-01-grok.md`

## html-backfill-2026-12-01-grok

- **status** — closed
- **owner** — cursor:jd-backfill
- **files** — `scripts/backfill_description_html.py`, `scripts/test_backfill_description_html.py`
- **parent** — greenhouse-html-2026-12-01-grok
- **type** — change
- **intent** — Backfill sanitized HTML sidecars for open Greenhouse, Lever, and Ashby jobs.
- **hypothesis** — If a rate-limited batch writes `resumes/<id>/jd_html.txt` for open Greenhouse, Lever, and Ashby jobs that lack it, using the existing scrape fetch helpers and `write_description_html`, then Twilio (when that posting is still public) and the rest of the batch gain a structural tag, from 0 new sidecars to the batch write count, without changing `jobs.db`.
- **metric** — sidecars written, count; baseline 0; target ≥1 when a live posting returns structural HTML, batch ≤100, Twilio fragment has a structural tag if that open posting is still public; guardrail jobs.db mtime unchanged and no script or event-handler tags
- **change** — `scripts/backfill_description_html.py` reuses `fetch_json`, `_description_html_pair`, and `_lever_description_html`, then `write_description_html`. Pi batch of 40.
- **evidence** — pass, sidecars 0 → 39 written (1 miss, 0 errors, batch 40); Twilio `twilio-machine-learning-engineer-4` sidecar 12188 bytes with `<li` and `<p`, no script/onerror/onclick; jobs.db mtime unchanged; 1497 open ATS jobs still pending
- **results** — `attempts/jd-render-format/html-backfill-2026-12-01-grok.md` section Results
- **documents** — `attempts/jd-render-format/html-backfill-2026-12-01-grok.md`

## ashby-slug-encode-2026-12-01-grok

- **status** — closed
- **owner** — cursor:jd-ashby
- **files** — `scripts/scrape_ats.py`, `scripts/backfill_description_html.py`, `scripts/test_backfill_description_html.py`
- **parent** — html-backfill-2026-12-01-grok
- **type** — change
- **intent** — Percent-encode Ashby board slugs so spaced names fetch once, and record permanent URL failures as misses.
- **hypothesis** — If Ashby job-board URLs percent-encode the slug and permanent URL failures are written to the miss file, then a slug with a space produces a URL containing `%20` and no raw space, and the next backfill batches stay under 10 errors while remaining pending drops or the leftovers are miss ids, without writing jobs.db.
- **metric** — space-slug URL encoding, and backfill errors per 50-row batch versus remaining pending; baseline raw space / remaining 277 / last batch errors 10; target `%20` URL, batch error < 10, remaining < 277 or miss-file only
- **change** — `ashby_board_url` percent-encodes the slug (decode first). Backfill uses it. `scrape_ashby` uses it after the existing whitespace poll skip. Invalid URL and HTTP 400/401/403/404/410 are miss, not error.
- **evidence** — pass. Unit URL `bioscope%20ai`. Six Pi batches error 0. Remaining 277 → 0 (start pending 287). Wrote 167, miss 120, error 0. Script stayed mode=ro.
- **results** — `attempts/jd-render-format/ashby-slug-encode-2026-12-01-grok.md` section Results
- **documents** — `attempts/jd-render-format/ashby-slug-encode-2026-12-01-grok.md`

## amazon-wall-2026-12-02-grok

- **status** — closed
- **owner** — cursor:jd-amazon
- **files** — `dashboard/static/jd_format.js`, `dashboard/test_jd_format.py`, `dashboard/static/index.html`, `dashboard/static/portal.html`
- **parent** — ashby-slug-encode-2026-12-01-grok
- **type** — change
- **intent** — Render the Amazon Buyer Abuse plain-text description as headings, paragraphs, and lists.
- **hypothesis** — If zero-blank-line prose is split on Amazon section labels, sentence boundaries, and mid-line dash or bullet runs, then the adzuna Buyer Abuse description moves from p=4, h4=0, li=16 to p>=8, h4>=3, li>=16, and the shortened wall fixture gains those section headings, without script tags or a jobs.db write.
- **metric** — structure tags on the Pi adzuna Buyer Abuse jd_full; baseline p=4, h4=0, li=16; target p>=8, h4>=3, li>=16 plus fixture headings; guardrail formatter tests green and no script tags
- **change** — case-insensitive Amazon section breaks (including before " - "), one paragraph per prose line, sentence splits on lines of 240+ characters, mid-line dash runs become lists, headings emit h4
- **evidence** — pass, p=4 → 29, h4=0 → 3, li=16 → 16; fixture headings present; pytest 8 passed; prod `/jd_format.js?v=jd-format-3` contains the new rules
- **results** — `attempts/jd-render-format/amazon-wall-2026-12-02-grok.md` section Results
- **documents** — `attempts/jd-render-format/amazon-wall-2026-12-02-grok.md`

## amazon-wall-visible-2026-12-02-grok

- **status** — closed
- **owner** — cursor:jd-visible
- **files** — `dashboard/http_portal.py`, `dashboard/portal_standalone.py`
- **parent** — amazon-wall-2026-12-02-grok
- **type** — change
- **intent** — Show the Amazon Buyer Abuse headings and paragraphs in the logged-in portal.
- **hypothesis** — If `jd_format.js` is on the portal-user static allowlist, then a logged-in portal GET moves from 403 to 200, `formatJdHtml` is defined, and the Buyer Abuse description DOM has p>=8 and h4>=3, while `/app.js` stays 403.
- **metric** — portal-session GET status and live `#portal-jd-box` tag counts; baseline 403 and `formatJdHtml` undefined; target 200, p>=8, h4>=3; guardrail `/app.js` stays 403
- **change** — allow `jd_format.js` for portal users; restart prod
- **evidence** — pass, GET 403 → 200, live DOM p=29 h4=3 li=16, `/app.js` 403
- **results** — `attempts/jd-render-format/amazon-wall-visible-2026-12-02-grok.md` section Results
- **documents** — `attempts/jd-render-format/amazon-wall-visible-2026-12-02-grok.md`

## portal-static-allow-2026-12-02-grok

- **status** — closed
- **owner** — cursor:portal-static
- **files** — `dashboard/http_portal.py`, `dashboard/portal_standalone.py`, `dashboard/test_portal_unified.py`
- **parent** — amazon-wall-visible-2026-12-02-grok
- **type** — change
- **intent** — Let a signed-in portal user load every local script and stylesheet portal.html requests.
- **hypothesis** — If every same-origin script and stylesheet referenced by portal.html is on the portal-user static allowlist, then a simulated portal session GET of each one moves from any 403 to 200, while GET /app.js stays 403.
- **metric** — HTTP status per portal.html same-origin asset under a dummy portal session; baseline skills_extract.js not allowed; target all 200 and app.js 403
- **change** — allow `skills_extract.js` for portal users; restart prod once
- **evidence** — pass, skills_extract.js false → 200; other shell assets 200; `/app.js` 403
- **results** — `attempts/jd-render-format/portal-static-allow-2026-12-02-grok.md` section Results
- **documents** — `attempts/jd-render-format/portal-static-allow-2026-12-02-grok.md`

## Stopped

- 2026-12-01 — done — QA gaps closed: header misses 0/544, numbered lists 6/6, fixtures green, jobs.db not written
- 2026-12-01 — done — greenhouse HTML + wall fixtures 2/2, sidecar on new scrapes, prod jd_format.js 200
- 2026-12-02 — done — Amazon Buyer Abuse wall p=4/h4=0/li=16 → p=29/h4=3/li=16, fixture green, prod jd_format.js?v=jd-format-3 200
- 2026-12-02 — done — portal-user GET /jd_format.js 403 → 200; live Buyer Abuse DOM p=29 h4=3 li=16; /app.js stays 403
- 2026-12-02 — done — portal shell static: only skills_extract.js was blocked; allowlisted; dummy session 200; app.js 403
