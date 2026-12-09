# tags-highlight-copy-2026-12-01-grok

- **owner** — cursor:portal-detail
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/portal.js, dashboard/static/portal.html, dashboard/static/portal.css, dashboard/static/jd_format.js, dashboard/portal_catalog.py, dashboard/test_portal_detail_parity.py
- **since** — 2026-12-01T16:25-05:00

## Intent

Show every user-safe case tag, highlight JD search terms and keyword hits, and add Copy JD plus Copy link on the portal detail pane.

## Hypothesis

If the detail pane renders catalog tags and `highlightJdPlain` runs on plain text before `formatJdHtml`, then detail markers move from 0/16 to 16/16 and a script tag stays escaped, without writing jobs.db.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — detail markers present in portal.js, plus highlight/XSS checks
- **baseline** — 0/16 markers; portal detail has skill chips only and no copy controls
- **target** — 16/16 markers; search needle and keyword each wrapped; `<script` absent from highlighted XSS sample
- **guardrail** — no jobs.db write path, `formatJdHtml` still escapes the XSS fixture, theme and profile popover strings stay in portal.html
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py dashboard/test_jd_format.py -q --tb=line`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Portal detail renders catalog badges, source chips, skill groups, Copy JD, Copy link, and same-company roles. `highlightJdPlain` marks search needles and keyword hits on plain text, then `formatJdHtml` escapes, then sentinels become marks. Catalog allowlist adds `multi_opening`.

## Evidence

pass. Detail markers 0/16 → 16/16 (target 16/16). Guardrail held: XSS fixture stays escaped, no jobs.db write path.

## Results (immutable)

`.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py dashboard/test_jd_format.py dashboard/test_portal_unified.py -q --tb=line` → 17 passed.

`highlightJdPlain("We need 5 years of Python. Remote role. Pay is $180k.", {needles:["python"], keywords:true})` contains `<mark class="search-hit">Python</mark>`, `<mark class="jd-prune-hit">Remote</mark>`, `<mark class="jd-prune-hit">5 years</mark>`, and `$180k`. XSS sample contains `&lt;script&gt;` and does not contain `<script`. `project_public_job` / `read_public_jobs_ro` keep `multi_opening: true` and omit `resume_path`.

Pi backup `/home/yoges/backup-portal-detail-20261201T213117Z`. One `systemctl --user restart jobhunter-prod.service` → `active`. Loopback `GET /portal` 200 with `profile-popover`, `portal-themes-1`, `portal-nostuck-1`. `GET /portal.js` contains `portal-copy-jd`, `jd-copy-btn`, `portal-copy-link`, `portal-open-apply`, `highlightJdPlain`, `source-chips`. `GET /jd_format.js` contains `highlightJdPlain`. `portal_catalog.py` on Pi contains `multi_opening` (2).

## Addendum
