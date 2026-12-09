# format-jd-2026-12-01-grok

- **owner** — cursor:jd-format
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/jd_format.js, dashboard/static/app.js, dashboard/static/portal.js, dashboard/static/index.html, dashboard/static/portal.html, dashboard/static/omnidex-shell.css, dashboard/test_jd_format.py
- **since** — 2026-12-01T15:33-05:00

## Intent

Render job descriptions in OmniDex and the portal with a deterministic, escape-first formatter, without rewriting stored descriptions.

## Hypothesis

If both detail panes call one escape-first rule formatter, then the NUCOT markdown fixture, a glued unclean paragraph, and an XSS fixture render with headings, fields, or lists and zero raw script tags, from 0/3 to 3/3, without writing jobs.db.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — formatter fixtures passing
- **baseline** — 0 (no shared formatter)
- **target** — 3/3 (NUCOT markdown, glued unclean paragraph, XSS stays escaped) and the same input always returns the same HTML
- **guardrail** — jobs.db untouched; never submit; never CAPTCHA; never guess EEO; dummy fixtures only; no raw script, image, or anchor tags from JD text; portal_unified and http_caching stay green
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_jd_format.py dashboard/test_portal_unified.py dashboard/test_http_caching.py -q` and `node --check` on jd_format.js, app.js, portal.js

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Shared `dashboard/static/jd_format.js` (`formatJdHtml`). Whitespace normalize, HTML-escape the whole string, then either the markdown path (`**Label:**` fields, `**text**` strong, `---`/`===` headings, `*`/`-` bullets, paragraphs) or the prose path (section-header breaks, `You will:` semicolon lists, numbered and `•` lists). OmniDex `formatJobDescriptionHtml` calls it when the script is loaded, still wrapping prune/search marks. Portal detail uses it for the description box. Script `?v=jd-format-1` in `index.html` and `portal.html`. `.jd-field` uses existing text color variables. Stored descriptions were not rewritten.

## Evidence

pass. Fixtures 0 → 3/3. Guardrail: held.

## Results (immutable)

2026-12-01T15:40-05:00 — `.venv/bin/python3 -m pytest dashboard/test_jd_format.py dashboard/test_portal_unified.py dashboard/test_http_caching.py -q`: 17 passed in 3.57s. `node --check` on `jd_format.js`, `app.js`, `portal.js` exit 0. `node dashboard/test_jd_prune_highlight.js` and `node dashboard/test_jd_tag_highlight.js` OK. Prune sentinels survive `formatJdHtml`.

NUCOT fixture emits `jd-field` Company / NUCOT, `jd-heading` for the underlined title, and `ul.jd-list` items Python Programming, Machine Learning, Generative AI, with `&amp;` for the ampersand. Unclean fixture emits headings About the Role, Requirements, and Benefits, plus list items design pipelines / write tests / review model quality. XSS fixture contains `&lt;script&gt;` and `&lt;img` and no raw `<script`, `<img`, or `<a `. Repeat call matches. No jobs.db read or write.

Pi backup `/home/yoges/backup-jd-format-153935/` (app.js, portal.js, index.html, portal.html, omnidex-shell.css). Rsynced those plus new `jd_format.js`. `systemctl --user restart jobhunter-prod.service` once → active. Loopback: `GET /` 200 `<title>OmniDex</title>` and `jd_format.js?v=jd-format-1`. `GET /portal` 200 `<title>OmniDex</title>`, `class="mark">OmniDex` count 2, `Job Hunter` count 0. `GET /jd_format.js?v=jd-format-1` 200 with `function formatJdHtml`.

## Addendum
