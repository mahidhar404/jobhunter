# website-structure-2026-12-01-grok

- **owner** — cursor:jd-structure
- **status** — closed
- **parent** — format-jd-2026-12-01-grok
- **type** — change
- **files** — dashboard/static/jd_format.js, dashboard/static/index.html, dashboard/static/portal.html, dashboard/static/omnidex-shell.css, dashboard/server.py, dashboard/test_jd_format.py
- **since** — 2026-12-01T16:39-05:00

## Intent

Make typical stored job descriptions render with section headings, paragraphs, lists, label lines, and simple tables.

## Hypothesis

If the escape-first formatter adds an expanded heading lexicon, title-case and colon headings, wrap-fragment joins, post-heading list runs, label lines, and pipe tables, and the display stripper turns block tags into newlines and list marks, then seven sampled full descriptions move from heading-sum 31 and li-sum 64 to at least 45 headings and 100 list items, the Booz Allen sample is no longer one paragraph, and the three existing fixtures still pass with the XSS sample escaped, without writing jobs.db.

Belief this fork changes (forks only): a twenty-phrase exact header list plus markdown is enough for ATS text that already lost its tags. It is not. Stored text is plain (no `description_html`). About 97% of sampled `jd_full.txt` files have no HTML tags, and single newlines were collapsed into one `<p>`.

## Metric

- **name** — structure on seven read-only full descriptions (heading sum, li sum, Booz one-paragraph) plus formatter fixtures
- **baseline** — heading sum 31, li sum 64, Booz one paragraph true, fixtures 3/3. Samples: assistrx h1/li0, podium h2/li0, booz h0/li0 one paragraph, npr h7/li0, sciemo h2/li20, bully h4/li22, scribd h15/li22. Scored with `formatJdHtml` before this change.
- **target** — heading sum ≥ 45, li sum ≥ 100, Booz one-paragraph false and ≥ 1 heading, fixtures still 3/3, XSS sample has no raw script/img/anchor
- **guardrail** — jobs.db not written; never submit; never CAPTCHA; never guess EEO; escape JD text before emitting tags; no applicant PII in this doc
- **repeat** — `node` score script on those seven `resumes/<id>/jd_full.txt` files (counts only) and `.venv/bin/python3 -m pytest dashboard/test_jd_format.py dashboard/test_portal_detail_parity.py -q --tb=line`

## Change

Header compare is case-insensitive and folds `&#39;`, `&apos;`, and curly apostrophes back to `'` after the escape step. Every own-line allow-listed header becomes a heading, not only the first line of a blank-line chunk. Own-line `1.` / `2.` sequences become `<ol class="jd-list jd-ol">`, including when prose sits between the numbers. Lexicon gained a few multi-word section titles. `The Role` was not used as a glued break because it clipped `About The Role`. No `description_html` field and no jobs.db write. Cache query `jd-format-2`.

## Evidence

Verdict: pass. Own-line prose header misses 151/539 → 0/544 (target under 30/539). Numbered `1.`/`2.` snippets with an ordered list 2/6 → 6/6. XSS bad tags 0. Guardrail: held.

Seven full-text samples (counts only): heading sum 31 → 39, li sum 64 → 64, Booz one-paragraph true → false (h 0 → 3). Unbulleted duty lines are still paragraphs.

## Results (immutable)

2026-12-01T16:50-05:00 — read-only `data/jobs.db` `status=discovered`, description length > 40, 5492 snippets. `formatJdHtml` from `dashboard/static/jd_format.js`. Prose own-line allow-list (original strong headers plus Preferred/Minimum): 544 snippets, 544 promoted, 0 missed. Snippets with both a `1.` line and a `2.` line: 6, all 6 emit `<ol` and at least 2 `<li>`. XSS scan (`<script`, `<img`, `<a `, `onerror=`) 0. No full JD text stored here.

`.venv/bin/python3 -m pytest dashboard/test_jd_format.py dashboard/test_portal_detail_parity.py -q --tb=line` → 8 passed. `node dashboard/test_jd_prune_highlight.js` and `node dashboard/test_jd_tag_highlight.js` OK. `node --check dashboard/static/jd_format.js` OK.

Pi backup `/home/yoges/backup-jd-structure-20261201T214842Z`. Rsynced `jd_format.js`, `index.html`, `portal.html`, `omnidex-shell.css`. One `systemctl --user restart jobhunter-prod.service` → `active`. Loopback `GET /` 200 and `GET /portal` 200, both reference `jd_format.js?v=jd-format-2`. `GET /jd_format.js` 200 and contains `function headerKey`. jobs.db not written.

Limit: scrape already stored plain text (`clean_html_content` uses `get_text`). About 97% of sampled `jd_full.txt` files have no tags, and there is no `description_html` column. Bullet-less duty lines and mid-word wraps cannot be restored at render time. HTML that remains is still escaped, not turned into live tags.

## Addendum
