# chip-gap-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-gap-2026-12-03-cursor-grok47
- **type** — change
- **files** — dashboard/static/index.html, dashboard/static/omnidex-shell.css, dashboard/static/portal.html, dashboard/test_skills_extract.js
- **since** — 2026-12-03T05:44-05:00

## Intent

Separate skill chips inside each category row by the same 4px gap OmniDex already uses on job-row tags.

## Hypothesis

If `.skill-cat .meta-line` becomes a wrapping flex row with `gap: 4px`, matching `.job-row .meta-line`, the inter-chip horizontal gap and the wrap row gap move from 0px to 4px without changing category colors or extract logic.

Belief this fork changes (forks only): n/a — the measure node named the missing flex gap as the single cause.

## Metric

- **name** — inter-chip gap on `.skill-cat .meta-line`
- **baseline** — 0px horizontal and no row-gap (measure-gap-2026-12-03-cursor-grok47)
- **target** — 4px horizontal and 4px wrap, in both OmniDex `index.html` and shared `omnidex-shell.css`
- **guardrail** — category color declarations unchanged; `skills_extract.js` unchanged; never submit, never CAPTCHA, never guess EEO, dummy autofill only
- **repeat** — `node dashboard/test_skills_extract.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`.skill-cat .meta-line` is a wrapping flex row with `gap: 4px` in `dashboard/static/index.html` and `dashboard/static/omnidex-shell.css`, the same gap as `.job-row .meta-line`. `dashboard/static/portal.html` adds `gap=skill-gap-1` on the shell stylesheet URL. `dashboard/test_skills_extract.js` asserts that 4px flex gap. Category color rules and `skills_extract.js` were not edited. `attempts/jd-highlight-tag-colors.md` owns `index.html` and `portal.html`; this edit is only the skill-chip row rule and that one query.

## Evidence

pass. Inter-chip gap 0px → 4px horizontal and 4px wrap (target 4px). Guardrail: held. Six category color lines still present. `node dashboard/test_skills_extract.js` OK.

## Results (immutable)

2026-12-03T05:47-05:00 local probe `http://127.0.0.1:8765/skill-chip-gap.html`, `getBoundingClientRect` border edge to border edge:

- before (old rule, chips joined with no gap): `display: block`, `gap: normal`, horizontal 0px, one row
- after (new rule): `display: flex`, `gap: 4px` / `row-gap: 4px` / `column-gap: 4px`, horizontal 4px
- wrapped row (`max-width: 110px`): 3 rows, horizontal 4px, wrap gap 4px

`node dashboard/test_skills_extract.js` → `OK test_skills_extract.js`.

2026-12-03T05:48-05:00 Pi `yoges@100.126.51.72` `/home/yoges/job-hunter-staging/dashboard/static`. Backup `/home/yoges/backup-skill-gap-20261203-104828` of `index.html`, `omnidex-shell.css`, `portal.html`. Replaced the one `.skill-cat .meta-line` block in each stylesheet and added `gap=skill-gap-1` on the portal shell link.

Loopback before restart: `GET /omnidex-shell.css?v=jd-format-2&gap=skill-gap-1` 200, rule contains `gap: 4px`. `GET /` 200, same rule. `GET /portal` 200, body contains `skill-gap-1`.

`systemctl --user restart jobhunter-prod.service` → `active` / `running`, `NRestarts=0`. After restart etag moved from `51f2148-1dd309dd-…` to `51f2148-7cb15f35-…`. Re-request of `/` with the old etag returned 200 and `gap: 4px`, not 304. Served CSS and index still have all six category color lines. Cache-Control `public, max-age=0, must-revalidate`.

## Addendum
