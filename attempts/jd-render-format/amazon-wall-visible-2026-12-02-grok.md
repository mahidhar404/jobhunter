# amazon-wall-visible-2026-12-02-grok

- **owner** — cursor:jd-visible
- **status** — closed
- **parent** — amazon-wall-2026-12-02-grok
- **type** — change
- **files** — dashboard/http_portal.py, dashboard/portal_standalone.py
- **since** — 2026-12-02T11:20-05:00

## Intent

Make the Amazon Buyer Abuse description show headings and paragraphs in the logged-in portal.

## Hypothesis

If `jd_format.js` is on the portal-user static allowlist, then a logged-in portal `GET /jd_format.js` moves from 403 to 200, `formatJdHtml` is defined in the portal page, and the Buyer Abuse description DOM has at least 8 `p` and 3 `h4` tags, without letting a portal user load `app.js`.

Belief this fork changes: the offline formatter already emits those tags; the live wall is the script never executing.

## Metric

- **name** — portal-session `GET /jd_format.js` status, then `p` and `h4` counts in `#portal-jd-box` for the Buyer Abuse job
- **baseline** — 403 JSON, `typeof formatJdHtml === "undefined"`, screenshot line gaps 4–6px with no short heading line (2026-12-02 11:12 screenshot)
- **target** — 200 and body contains `formatJdHtml`; live DOM `p>=8` and `h4>=3`; `GET /app.js` stays 403
- **guardrail** — portal user still denied `/app.js`; jobs.db not written; never submit
- **repeat** — logged-in `fetch('/jd_format.js?v=jd-format-3')` status; CDP `document.querySelectorAll('#portal-jd-box p, #portal-jd-box h4')`

## Change

Added `jd_format.js` to the portal-user static allowlist (`_PORTAL_ALLOWED_STATIC`) and to the standalone portal static map. Restarted `jobhunter-prod.service`.

## Evidence

pass. Logged-in portal `GET /jd_format.js?v=jd-format-3` 403 → 200 and `typeof formatJdHtml === "function"`. Buyer Abuse `#portal-jd-box` p=29, h4=3, li=16 (target p>=8, h4>=3). `GET /app.js` stayed 403. Guardrail: held.

## Results (immutable)

Root cause: the formatter file on the Pi matched the Mac (`md5 8bc16f3566f0171cadd3ce41d20fc8c2`) and `portal.js` calls `highlightJdPlain`, but a logged-in portal session got `403` for `/jd_format.js` (`Regular portal accounts can only access /portal and /api/u/*`). `formatJdHtml` was undefined, so `portal.js` fell through to escaped plain text. The 11:12 screenshot is 30 full-width lines with 4–6px gaps and no short heading line. CSS already spaces `.jd-p` / `.jd-heading`; a local preview of the formatter output with prod CSS showed headings and bullets.

After the allowlist change and prod restart, the same portal session loaded the script. Selecting `amazon-applied-scientist-l5-buyer-abuse-prevention-machine-learning-2` painted `#portal-jd-box` with p=29, h4=3, li=16. Snippet: `<h4 class="jd-heading">Key job responsibilities</h4><ul class="jd-list"><li>Own the full development…`. `GET /app.js` remained 403. Pytest `test_portal_user_allowlist_includes_jd_formatter` 1 passed. jobs.db not written.

Verify: reload `/portal`, open the Amazon Buyer Abuse row. Description should show bold section headings and bulleted responsibilities. Hard-refresh if an old tab still has the failed script.
